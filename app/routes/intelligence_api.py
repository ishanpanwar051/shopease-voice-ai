"""Tenant-isolated AI Customer Intelligence, Churn, Sentiment, Priority, MLOps & RAG Eval APIs."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db, get_read_db
from app.db.models import (
    ChurnPrediction,
    Customer,
    MLDatasetVersion,
    MLDriftReport,
    MLModelRegistry,
    Order,
    RAGEvalRun,
    SentimentPrediction,
    Shipment,
    SupportTicket,
    TicketPriorityPrediction,
)
from app.ml.config import DATASETS_DIR, MODELS_DIR
from app.ml.evaluation.rag_evaluator import run_rag_evaluation_suite
from app.ml.features.churn_features import CHURN_FEATURES
from app.ml.inference.churn_service import predict_and_log_customer_churn
from app.ml.inference.priority_service import predict_and_log_ticket_priority
from app.ml.inference.sentiment_service import analyze_and_log_sentiment
from app.ml.monitoring.drift_monitor import detect_tabular_drift
from app.ml.monitoring.mlflow_tracker import (
    promote_model_with_approval,
    register_candidate_model,
    upsert_dataset_version,
)
from app.services import business_service
from app.services.auth_service import (
    TenantContext,
    get_current_tenant_context,
    get_read_tenant_context,
    require_permissions,
)

router = APIRouter(prefix="/intelligence", tags=["Customer Intelligence & MLOps"])


class SentimentAnalyzeRequest(BaseModel):
    text: str = Field(..., min_length=2, max_length=2000)
    source_type: str = Field(default="manual", max_length=32)
    source_id: str = Field(default="", max_length=64)


class TicketPriorityPredictRequest(BaseModel):
    ticket_id: int | None = Field(default=None, ge=1)
    message_text: str = Field(..., min_length=2, max_length=2500)
    sentiment_score: float | None = Field(default=None, ge=-1.0, le=1.0)
    order_status: str = Field(default="processing", max_length=40)
    refund_status: str = Field(default="none", max_length=40)
    delivery_delay_days: int = Field(default=0, ge=0, le=120)
    previous_complaints: int = Field(default=0, ge=0, le=200)
    order_value: float = Field(default=1500.0, ge=0.0, le=1000000.0)
    customer_order_count: int = Field(default=1, ge=0, le=1000)
    language: str = Field(default="", max_length=16)


class ModelPromoteRequest(BaseModel):
    approval_note: str = Field(default="Validated metrics and approved for production serving.", max_length=255)


class DriftCheckRequest(BaseModel):
    simulate_shift: bool = Field(default=False)


def _safe_json_loads(raw: str | None, default):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default


def _load_meta_file(path: Path) -> dict[str, object] | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


@router.get("/overview")
async def get_intelligence_overview(
    ctx: TenantContext = Depends(get_read_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> dict[str, object]:
    """Unified KPI overview across Churn, Sentiment, Ticket Priority, Drift & RAG Eval."""
    tid = ctx.tenant_id
    total_customers = int(
        (await db.scalar(select(func.count(Customer.id)).where(Customer.tenant_id == tid))) or 0
    )
    high_risk_cnt = int(
        (
            await db.scalar(
                select(func.count(func.distinct(ChurnPrediction.customer_id))).where(
                    ChurnPrediction.tenant_id == tid,
                    ChurnPrediction.risk_category == "high",
                )
            )
        )
        or 0
    )
    critical_tickets = int(
        (
            await db.scalar(
                select(func.count(SupportTicket.id)).where(
                    SupportTicket.tenant_id == tid,
                    SupportTicket.priority.in_(["critical", "urgent"]),
                )
            )
        )
        or 0
    )
    sent_rows = (
        await db.execute(
            select(SentimentPrediction.sentiment, func.count(SentimentPrediction.id))
            .where(SentimentPrediction.tenant_id == tid)
            .group_by(SentimentPrediction.sentiment)
        )
    ).all()
    sentiment_dist = {str(k): int(v) for k, v in sent_rows}

    churn_rows = (
        await db.execute(
            select(ChurnPrediction.risk_category, func.count(ChurnPrediction.id))
            .where(ChurnPrediction.tenant_id == tid)
            .group_by(ChurnPrediction.risk_category)
        )
    ).all()
    churn_dist = {str(k): int(v) for k, v in churn_rows}

    prio_rows = (
        await db.execute(
            select(TicketPriorityPrediction.predicted_priority, func.count(TicketPriorityPrediction.id))
            .where(TicketPriorityPrediction.tenant_id == tid)
            .group_by(TicketPriorityPrediction.predicted_priority)
        )
    ).all()
    priority_dist = {str(k): int(v) for k, v in prio_rows}

    latest_drift = await db.scalar(
        select(MLDriftReport).order_by(MLDriftReport.created_at.desc(), MLDriftReport.id.desc())
    )
    latest_rag = await db.scalar(
        select(RAGEvalRun)
        .where(RAGEvalRun.config_name == "hybrid_rrf_rerank")
        .order_by(RAGEvalRun.created_at.desc(), RAGEvalRun.id.desc())
    )
    churn_meta = _load_meta_file(MODELS_DIR / "churn" / "churn_candidate_latest_meta.json")
    prio_meta = _load_meta_file(MODELS_DIR / "ticket_priority" / "priority_candidate_latest_meta.json")

    return {
        "tenant_name": ctx.tenant.name,
        "is_platform_admin": "platform:superadmin" in ctx.permissions,
        "dataset_notice": (
            "Churn and Ticket Priority models are currently trained on reproducible synthetic experimental datasets "
            "(labelled synthetic_experimental) because live workspace history has limited rows."
        ),
        "total_customers": total_customers,
        "high_risk_customers": high_risk_cnt,
        "critical_tickets": critical_tickets,
        "sentiment_distribution": sentiment_dist,
        "churn_risk_distribution": churn_dist,
        "priority_distribution": priority_dist,
        "active_drift_alert": bool(latest_drift.overall_drift_detected) if latest_drift else False,
        "latest_drift": (
            {
                "task_name": latest_drift.task_name,
                "drift_share": latest_drift.drift_share,
                "overall_drift_detected": latest_drift.overall_drift_detected,
                "created_at": latest_drift.created_at.isoformat() if latest_drift.created_at else None,
            }
            if latest_drift
            else None
        ),
        "latest_rag_eval": (
            {
                "config_name": latest_rag.config_name,
                "recall_at_k": latest_rag.recall_at_k,
                "mrr": latest_rag.mrr,
                "ndcg_at_k": latest_rag.ndcg_at_k,
                "faithfulness": latest_rag.faithfulness,
                "num_cases": latest_rag.num_cases,
            }
            if latest_rag
            else None
        ),
        "model_snapshots": {
            "churn": (
                {
                    "winner": churn_meta.get("winner_model"),
                    "version": churn_meta.get("version"),
                    "test_roc_auc": churn_meta.get("holdout_test_metrics", {}).get("roc_auc"),  # type: ignore[union-attr]
                    "is_experimental": churn_meta.get("is_experimental", True),
                }
                if churn_meta
                else None
            ),
            "ticket_priority": (
                {
                    "winner": prio_meta.get("winner_model"),
                    "version": prio_meta.get("version"),
                    "test_macro_f1": prio_meta.get("holdout_test_metrics", {}).get("macro_f1"),  # type: ignore[union-attr]
                    "is_experimental": prio_meta.get("is_experimental", True),
                }
                if prio_meta
                else None
            ),
        },
    }


@router.get("/churn/customers")
async def list_customer_churn_scores(
    ctx: TenantContext = Depends(get_read_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> dict[str, object]:
    """List tenant customers with their latest stored churn probability, risk, and SHAP reasons."""
    customers = (
        await db.execute(select(Customer).where(Customer.tenant_id == ctx.tenant_id).order_by(Customer.id.asc()))
    ).scalars().all()
    preds = (
        await db.execute(
            select(ChurnPrediction)
            .where(ChurnPrediction.tenant_id == ctx.tenant_id)
            .order_by(ChurnPrediction.predicted_at.desc(), ChurnPrediction.id.desc())
        )
    ).scalars().all()

    latest_by_cust: dict[int, ChurnPrediction] = {}
    probs: list[float] = []
    for p in preds:
        if p.customer_id not in latest_by_cust:
            latest_by_cust[p.customer_id] = p
            probs.append(float(p.churn_probability))

    bins = [
        {"bucket": "0-25%", "count": sum(1 for x in probs if x < 0.25)},
        {"bucket": "25-50%", "count": sum(1 for x in probs if 0.25 <= x < 0.50)},
        {"bucket": "50-75%", "count": sum(1 for x in probs if 0.50 <= x < 0.75)},
        {"bucket": "75-100%", "count": sum(1 for x in probs if x >= 0.75)},
    ]

    items = []
    for c in customers:
        pred = latest_by_cust.get(c.id)
        items.append(
            {
                "customer_id": c.id,
                "name": c.name,
                "phone": c.phone,
                "email": c.email,
                "churn_probability": pred.churn_probability if pred else None,
                "risk_category": pred.risk_category if pred else "unscored",
                "reasons": _safe_json_loads(pred.top_reasons_json, []) if pred else [],
                "recommended_action": pred.recommended_action if pred else "",
                "model_version": pred.model_version if pred else "",
                "dataset_source": pred.dataset_source if pred else "",
                "predicted_at": pred.predicted_at.isoformat() if pred and pred.predicted_at else None,
            }
        )
    return {"customers": items, "distribution": bins}


@router.post("/churn/predict/{customer_id}")
async def score_single_customer_churn(
    customer_id: int,
    ctx: TenantContext = Depends(require_permissions("analytics:read")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Compute live DB features and run SHAP-explained churn prediction for one tenant customer."""
    try:
        return await predict_and_log_customer_churn(db, ctx.tenant_id, customer_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/churn/score-all")
async def score_all_customers_churn(
    ctx: TenantContext = Depends(require_permissions("analytics:read")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Run churn scoring across all customers inside the authenticated tenant."""
    cust_ids = (
        await db.execute(select(Customer.id).where(Customer.tenant_id == ctx.tenant_id).order_by(Customer.id.asc()))
    ).scalars().all()
    results = []
    try:
        for cid in cust_ids:
            results.append(await predict_and_log_customer_churn(db, ctx.tenant_id, int(cid)))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"scored_count": len(results), "results": results}


@router.post("/sentiment/analyze")
async def analyze_sentiment_endpoint(
    payload: SentimentAnalyzeRequest,
    ctx: TenantContext = Depends(get_current_tenant_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Analyze sentiment, emotion & urgency (EN/Hinglish/HI) and persist masked prediction log."""
    return await analyze_and_log_sentiment(
        db,
        tenant_id=ctx.tenant_id,
        text=payload.text,
        source_type=payload.source_type,
        source_id=payload.source_id,
    )


@router.get("/sentiment/history")
async def list_sentiment_history(
    limit: int = Query(default=40, ge=1, le=200),
    ctx: TenantContext = Depends(get_read_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> dict[str, object]:
    """Return tenant-scoped sentiment, emotion & urgency history and chart breakdowns."""
    rows = (
        await db.execute(
            select(SentimentPrediction)
            .where(SentimentPrediction.tenant_id == ctx.tenant_id)
            .order_by(SentimentPrediction.created_at.desc(), SentimentPrediction.id.desc())
            .limit(limit)
        )
    ).scalars().all()

    sent_counts: dict[str, int] = {}
    emo_counts: dict[str, int] = {}
    urg_counts: dict[str, int] = {}
    for r in rows:
        sent_counts[r.sentiment] = sent_counts.get(r.sentiment, 0) + 1
        emo_counts[r.emotion] = emo_counts.get(r.emotion, 0) + 1
        urg_counts[r.urgency] = urg_counts.get(r.urgency, 0) + 1

    return {
        "sentiment_breakdown": [{"name": k, "value": v} for k, v in sent_counts.items()],
        "emotion_breakdown": [{"name": k, "value": v} for k, v in emo_counts.items()],
        "urgency_breakdown": [{"name": k, "value": v} for k, v in urg_counts.items()],
        "recent": [
            {
                "id": r.id,
                "source_type": r.source_type,
                "text_preview": r.text_preview,
                "language": r.language,
                "sentiment": r.sentiment,
                "emotion": r.emotion,
                "urgency": r.urgency,
                "confidence": r.confidence,
                "model_version": r.model_version,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }


@router.post("/tickets/predict-priority")
async def predict_ticket_priority_endpoint(
    payload: TicketPriorityPredictRequest,
    ctx: TenantContext = Depends(get_current_tenant_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Predict ticket priority (low|medium|high|critical) with feature drivers & escalation recommendation."""
    if payload.ticket_id is not None:
        exists = await db.scalar(
            select(SupportTicket.id).where(
                SupportTicket.id == payload.ticket_id,
                SupportTicket.tenant_id == ctx.tenant_id,
            )
        )
        if exists is None:
            raise HTTPException(status_code=404, detail="Ticket not found in this workspace.")

    sentiment_score = payload.sentiment_score
    sent_detail = None
    if sentiment_score is None:
        sent_detail = await analyze_and_log_sentiment(
            db,
            tenant_id=ctx.tenant_id,
            text=payload.message_text,
            source_type="ticket_triage",
            source_id=str(payload.ticket_id or ""),
        )
        sentiment_score = float(sent_detail["sentiment_score"])  # type: ignore[arg-type]

    try:
        res = await predict_and_log_ticket_priority(
            db,
            tenant_id=ctx.tenant_id,
            ticket_id=payload.ticket_id,
            message_text=payload.message_text,
            sentiment_score=sentiment_score,
            order_status=payload.order_status,
            refund_status=payload.refund_status,
            delivery_delay_days=payload.delivery_delay_days,
            previous_complaints=payload.previous_complaints,
            order_value=payload.order_value,
            customer_order_count=payload.customer_order_count,
            language=payload.language,
        )
        if sent_detail is not None:
            res["detected_sentiment"] = {
                "sentiment": sent_detail["sentiment"],
                "emotion": sent_detail["emotion"],
                "urgency": sent_detail["urgency"],
                "confidence": sent_detail["confidence"],
            }
        return res
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/tickets/predictions")
async def list_ticket_priority_predictions(
    limit: int = Query(default=40, ge=1, le=200),
    ctx: TenantContext = Depends(get_read_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> dict[str, object]:
    """List tenant ticket priority predictions and distribution."""
    rows = (
        await db.execute(
            select(TicketPriorityPrediction)
            .where(TicketPriorityPrediction.tenant_id == ctx.tenant_id)
            .order_by(TicketPriorityPrediction.created_at.desc(), TicketPriorityPrediction.id.desc())
            .limit(limit)
        )
    ).scalars().all()
    counts: dict[str, int] = {}
    for r in rows:
        counts[r.predicted_priority] = counts.get(r.predicted_priority, 0) + 1
    return {
        "distribution": [{"name": k, "value": v} for k, v in counts.items()],
        "recent": [
            {
                "id": r.id,
                "ticket_id": r.ticket_id,
                "predicted_priority": r.predicted_priority,
                "probabilities": _safe_json_loads(r.probabilities_json, {}),
                "top_features": _safe_json_loads(r.top_features_json, []),
                "escalate_recommended": r.escalate_recommended,
                "confidence": r.confidence,
                "model_version": r.model_version,
                "dataset_source": r.dataset_source,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }


@router.get("/models/performance")
async def get_model_performance_reports(
    ctx: TenantContext = Depends(get_read_tenant_context),
) -> dict[str, object]:
    """Return latest measured CV & holdout test metrics across Churn, Priority & Sentiment."""
    churn_meta = _load_meta_file(MODELS_DIR / "churn" / "churn_candidate_latest_meta.json")
    if churn_meta is not None:
        churn_meta = {k: v for k, v in churn_meta.items() if k != "reference_distributions"}
    prio_meta = _load_meta_file(MODELS_DIR / "ticket_priority" / "priority_candidate_latest_meta.json")
    sent_meta = _load_meta_file(MODELS_DIR / "sentiment" / "sentiment_eval_latest.json")
    manifest = _load_meta_file(DATASETS_DIR / "manifest.json")
    return {
        "churn": churn_meta,
        "ticket_priority": prio_meta,
        "sentiment": sent_meta,
        "datasets": manifest,
    }


@router.get("/models/registry")
async def list_model_registry(
    ctx: TenantContext = Depends(get_read_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> dict[str, object]:
    """List model versions, approval status, and tracked datasets."""
    models = (
        await db.execute(select(MLModelRegistry).order_by(MLModelRegistry.created_at.desc(), MLModelRegistry.id.desc()))
    ).scalars().all()
    datasets = (
        await db.execute(select(MLDatasetVersion).order_by(MLDatasetVersion.created_at.desc()))
    ).scalars().all()
    return {
        "is_platform_admin": "platform:superadmin" in ctx.permissions,
        "models": [
            {
                "id": m.id,
                "task_name": m.task_name,
                "model_name": m.model_name,
                "version": m.version,
                "mlflow_run_id": m.mlflow_run_id,
                "status": m.status,
                "dataset_source": m.dataset_source,
                "is_experimental": m.is_experimental,
                "metrics": _safe_json_loads(m.metrics_json, {}),
                "params": _safe_json_loads(m.params_json, {}),
                "approved_by": m.approved_by,
                "approval_note": m.approval_note,
                "approved_at": m.approved_at.isoformat() if m.approved_at else None,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in models
        ],
        "datasets": [
            {
                "id": d.id,
                "name": d.name,
                "version": d.version,
                "source_type": d.source_type,
                "row_count": d.row_count,
                "sha256_hash": d.sha256_hash[:16] + "...",
                "notes": d.notes,
            }
            for d in datasets
        ],
    }


@router.post("/models/{model_id}/promote")
async def promote_model_endpoint(
    model_id: int,
    payload: ModelPromoteRequest,
    ctx: TenantContext = Depends(require_permissions("platform:superadmin")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Explicit admin approval gate promoting a candidate model to production."""
    ok, msg, model = await promote_model_with_approval(
        db,
        model_id=model_id,
        approved_by=ctx.user.username,
        approval_note=payload.approval_note,
    )
    if not ok or model is None:
        raise HTTPException(status_code=400, detail=msg)
    await business_service.record_audit_log(
        db,
        tenant_id=ctx.tenant_id,
        actor_user_id=ctx.user.id,
        actor_name=ctx.user.username,
        action="ml_model.promoted",
        resource_type="ml_model",
        resource_id=f"{model.task_name}:{model.version}",
    )
    await db.commit()
    return {"message": msg, "model_id": model.id, "status": model.status}


@router.post("/models/{model_id}/archive")
async def archive_model_endpoint(
    model_id: int,
    ctx: TenantContext = Depends(require_permissions("platform:superadmin")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Archive a model version without promoting any replacement."""
    model = await db.scalar(select(MLModelRegistry).where(MLModelRegistry.id == model_id))
    if model is None:
        raise HTTPException(status_code=404, detail="Model registry entry not found.")
    model.status = "archived"
    await db.commit()
    return {"message": f"Archived {model.model_name} ({model.version}).", "model_id": model.id, "status": model.status}


@router.post("/retrain/{task_name}")
async def trigger_candidate_retraining(
    task_name: str,
    ctx: TenantContext = Depends(require_permissions("platform:superadmin")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Train a fresh candidate model ONLY (never auto-promotes to production)."""
    if task_name not in {"churn", "ticket_priority"}:
        raise HTTPException(status_code=400, detail="Supported retraining tasks: churn, ticket_priority.")

    manifest = _load_meta_file(DATASETS_DIR / "manifest.json") or {}
    ds_key = "churn_v1" if task_name == "churn" else "ticket_priority_v1"
    ds_meta = manifest.get(ds_key)
    ds_row = None
    if isinstance(ds_meta, dict):
        ds_row = await upsert_dataset_version(
            db,
            name=str(ds_meta["name"]),
            version=str(ds_meta["version"]),
            source_type=str(ds_meta["source_type"]),
            row_count=int(ds_meta["row_count"]),
            sha256_hash=str(ds_meta["sha256_hash"]),
            file_path=str(ds_meta["file_path"]),
            schema_json=json.dumps(ds_meta.get("schema", {})),
            notes=str(ds_meta.get("notes", "")),
        )

    if task_name == "churn":
        from app.ml.training.train_churn import train_and_compare_churn_models

        report = await asyncio.to_thread(train_and_compare_churn_models)
    else:
        from app.ml.training.train_ticket_priority import train_and_compare_priority_models

        report = await asyncio.to_thread(train_and_compare_priority_models)

    reg = await register_candidate_model(
        db,
        task_name=task_name,
        model_name=str(report["winner_model"]),
        version=str(report["version"]),
        mlflow_run_id=str(report.get("mlflow_run_id", "")),
        artifact_path=str(report["artifact_path"]),
        dataset_version_id=ds_row.id if ds_row else None,
        dataset_source=str(report["dataset_source"]),
        metrics_json=json.dumps(report["holdout_test_metrics"]),
        params_json=json.dumps(report.get("split_sizes", {})),
        is_experimental=True,
    )
    return {
        "message": f"Trained candidate {reg.model_name} ({reg.version}). Awaiting manual approval before promotion.",
        "model_id": reg.id,
        "status": reg.status,
        "winner_model": report["winner_model"],
        "holdout_test_metrics": report["holdout_test_metrics"],
    }


@router.get("/drift/reports")
async def list_drift_reports(
    ctx: TenantContext = Depends(get_read_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> list[dict[str, object]]:
    """List historical data drift monitoring reports."""
    rows = (
        await db.execute(
            select(MLDriftReport).order_by(MLDriftReport.created_at.desc(), MLDriftReport.id.desc()).limit(20)
        )
    ).scalars().all()
    return [
        {
            "id": r.id,
            "task_name": r.task_name,
            "reference_dataset_version": r.reference_dataset_version,
            "sample_count": r.sample_count,
            "overall_drift_detected": r.overall_drift_detected,
            "drift_share": r.drift_share,
            "feature_drifts": _safe_json_loads(r.feature_drifts_json, {}),
            "report_engine": r.report_engine,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.post("/drift/check")
async def run_drift_check_endpoint(
    payload: DriftCheckRequest,
    ctx: TenantContext = Depends(require_permissions("platform:superadmin")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Run PSI + KS-test drift detection comparing churn reference stats vs live prediction snapshots."""
    meta = _load_meta_file(MODELS_DIR / "churn" / "churn_candidate_latest_meta.json")
    if not meta or "reference_distributions" not in meta:
        raise HTTPException(status_code=503, detail="Churn reference distributions unavailable. Run Phase 2 training first.")

    ref_dist: dict[str, list[float]] = meta["reference_distributions"]  # type: ignore[assignment]
    if payload.simulate_shift:
        rng = np.random.default_rng(123)
        current = {}
        for col, vals in ref_dist.items():
            arr = np.asarray(vals, dtype=float)
            if col in {"days_since_last_purchase", "delivery_delays"}:
                current[col] = (arr * 1.9 + rng.normal(8.0, 2.0, arr.size)).tolist()
            elif col in {"engagement_score", "avg_sentiment_score"}:
                current[col] = (arr - 0.5 * np.std(arr) - 10.0 * (col == "engagement_score")).tolist()
            else:
                current[col] = arr.tolist()
        engine_tag = "psi_ks_scipy_simulated_shift"
    else:
        rows = (
            await db.execute(
                select(ChurnPrediction.feature_snapshot_json)
                .order_by(ChurnPrediction.predicted_at.desc())
                .limit(500)
            )
        ).scalars().all()
        current = {f: [] for f in CHURN_FEATURES}
        for raw in rows:
            snap = _safe_json_loads(raw, {})
            for f in CHURN_FEATURES:
                if snap.get(f) is not None:
                    current[f].append(float(snap[f]))
        engine_tag = "psi_ks_scipy"

    result = detect_tabular_drift(ref_dist, current)
    rep = MLDriftReport(
        task_name="churn",
        reference_dataset_version=str(meta.get("version", "v1")),
        sample_count=int(result["sample_count"]),  # type: ignore[arg-type]
        overall_drift_detected=bool(result["overall_drift_detected"]),
        drift_share=float(result["drift_share"]),  # type: ignore[arg-type]
        feature_drifts_json=json.dumps(result["feature_drifts"]),
        report_engine=engine_tag,
    )
    db.add(rep)
    await db.commit()
    await db.refresh(rep)
    return {"id": rep.id, "task_name": "churn", "report_engine": engine_tag, **result}


@router.get("/rag/evaluations")
async def list_rag_evaluations(
    ctx: TenantContext = Depends(get_read_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> list[dict[str, object]]:
    """Return historical RAG evaluation runs comparing retrieval configurations."""
    rows = (
        await db.execute(select(RAGEvalRun).order_by(RAGEvalRun.created_at.desc(), RAGEvalRun.id.desc()).limit(40))
    ).scalars().all()
    return [
        {
            "id": r.id,
            "run_name": r.run_name,
            "config_name": r.config_name,
            "dataset_version": r.dataset_version,
            "num_cases": r.num_cases,
            "precision_at_k": r.precision_at_k,
            "recall_at_k": r.recall_at_k,
            "mrr": r.mrr,
            "ndcg_at_k": r.ndcg_at_k,
            "context_precision": r.context_precision,
            "context_recall": r.context_recall,
            "faithfulness": r.faithfulness,
            "answer_relevancy": r.answer_relevancy,
            "hallucination_risk_rate": r.hallucination_risk_rate,
            "failures": _safe_json_loads(r.failures_json, []),
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.post("/rag/evaluate")
async def trigger_rag_evaluation(
    ctx: TenantContext = Depends(require_permissions("kb:write")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Run controlled 4-config bilingual RAG ablation suite and persist results."""
    runs = await run_rag_evaluation_suite(persist_db=db)
    compact = [{k: v for k, v in r.items() if k != "per_case"} for r in runs]
    return {"runs_recorded": len(compact), "results": compact}


@router.get("/customers/{customer_id}/insights")
async def get_unified_customer_insights(
    customer_id: int,
    ctx: TenantContext = Depends(get_read_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> dict[str, object]:
    """Unified customer intelligence snapshot combining orders, delays, churn, tickets & sentiment."""
    customer = await db.scalar(
        select(Customer).where(Customer.id == customer_id, Customer.tenant_id == ctx.tenant_id)
    )
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found in this workspace.")

    orders = (
        await db.execute(
            select(Order)
            .where(Order.tenant_id == ctx.tenant_id, Order.customer_id == customer.id)
            .order_by(Order.created_at.desc())
        )
    ).scalars().all()
    order_ids = [o.id for o in orders]
    delayed_shipments = (
        int(
            (
                await db.scalar(
                    select(func.count(Shipment.id)).where(
                        Shipment.tenant_id == ctx.tenant_id,
                        Shipment.order_id.in_(order_ids),
                        Shipment.is_delayed.is_(True),
                    )
                )
            )
            or 0
        )
        if order_ids
        else 0
    )
    latest_churn = await db.scalar(
        select(ChurnPrediction)
        .where(ChurnPrediction.tenant_id == ctx.tenant_id, ChurnPrediction.customer_id == customer.id)
        .order_by(ChurnPrediction.predicted_at.desc(), ChurnPrediction.id.desc())
    )
    tickets = (
        await db.execute(
            select(SupportTicket)
            .where(SupportTicket.tenant_id == ctx.tenant_id, SupportTicket.customer_id == customer.id)
            .order_by(SupportTicket.created_at.desc())
            .limit(10)
        )
    ).scalars().all()
    return {
        "customer": {
            "id": customer.id,
            "name": customer.name,
            "phone": customer.phone,
            "email": customer.email,
            "preferred_language": customer.preferred_language,
        },
        "order_summary": {
            "total_orders": len(orders),
            "total_spend": round(sum(float(o.total_amount or 0.0) for o in orders if o.status != "cancelled"), 2),
            "delayed_shipments": delayed_shipments,
            "cancelled_orders": sum(1 for o in orders if o.status in {"cancelled", "canceled"}),
        },
        "latest_churn": (
            {
                "churn_probability": latest_churn.churn_probability,
                "risk_category": latest_churn.risk_category,
                "reasons": _safe_json_loads(latest_churn.top_reasons_json, []),
                "recommended_action": latest_churn.recommended_action,
                "dataset_source": latest_churn.dataset_source,
            }
            if latest_churn
            else None
        ),
        "tickets": [
            {
                "id": t.id,
                "ticket_number": t.ticket_number,
                "subject": t.subject,
                "priority": t.priority,
                "status": t.status,
            }
            for t in tickets
        ],
    }
