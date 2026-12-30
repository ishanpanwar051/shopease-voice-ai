"""Lazy-loaded Ticket Priority classification service with human-escalation guidance."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import MLModelRegistry, Notification, TicketPriorityPrediction
from app.ml.config import MODELS_DIR, ROOT_DIR
from app.ml.features.text_preprocess import detect_script_language, normalize_support_text
from app.ml.features.ticket_features import (
    normalize_order_status,
    normalize_refund_status,
)

logger = logging.getLogger("shopease.ml.priority")

_PRIORITY_CACHE: dict[str, object] = {"bundle": None, "path": "", "mtime": 0.0}


def _resolve_model_path(db_prod_path: str = "") -> Path | None:
    if db_prod_path:
        p = ROOT_DIR / db_prod_path
        if p.exists():
            return p
    fallback = MODELS_DIR / "ticket_priority" / "priority_candidate_latest.joblib"
    return fallback if fallback.exists() else None


def _load_bundle(path: Path) -> dict[str, object]:
    mtime = path.stat().st_mtime
    if (
        _PRIORITY_CACHE["bundle"] is not None
        and _PRIORITY_CACHE["path"] == str(path)
        and _PRIORITY_CACHE["mtime"] == mtime
    ):
        return _PRIORITY_CACHE["bundle"]  # type: ignore[return-value]
    bundle = joblib.load(path)
    _PRIORITY_CACHE.update({"bundle": bundle, "path": str(path), "mtime": mtime})
    return bundle


def predict_priority(
    *,
    message_text: str,
    sentiment_score: float = 0.0,
    order_status: str = "processing",
    refund_status: str = "none",
    delivery_delay_days: int = 0,
    previous_complaints: int = 0,
    order_value: float = 1500.0,
    customer_order_count: int = 1,
    language: str = "",
    model_path: Path | None = None,
) -> dict[str, object]:
    """Predict ticket priority (low|medium|high|critical) with per-class probabilities & explanation."""
    resolved = model_path or _resolve_model_path()
    if resolved is None:
        raise FileNotFoundError("No trained ticket priority model artifact found. Run Phase 4 training first.")

    bundle = _load_bundle(resolved)
    pipe = bundle["pipeline"]
    model_key = str(bundle.get("model_key", "unknown"))
    version = str(bundle.get("version", "v1"))
    classes = [str(c) for c in bundle.get("classes", pipe.classes_)]  # type: ignore[union-attr]

    clean_text = normalize_support_text(message_text, mask_pii=True, replace_order_ids=False)
    lang = language.strip() or detect_script_language(message_text)

    row_df = pd.DataFrame(
        [
            {
                "message_text": clean_text,
                "sentiment_score": float(max(-1.0, min(1.0, sentiment_score))),
                "order_status": normalize_order_status(order_status),
                "refund_status": normalize_refund_status(refund_status),
                "delivery_delay_days": max(0, int(delivery_delay_days)),
                "previous_complaints": max(0, int(previous_complaints)),
                "order_value": max(0.0, float(order_value)),
                "customer_order_count": max(0, int(customer_order_count)),
                "language": lang,
            }
        ]
    )

    proba = pipe.predict_proba(row_df)[0]  # type: ignore[union-attr]
    prob_map = {cls: round(float(proba[idx]), 4) for idx, cls in enumerate(classes)}
    pred_idx = int(np.argmax(proba))
    predicted = classes[pred_idx]
    confidence = round(float(proba[pred_idx]), 4)

    # Explain top active drivers using model coefficients when available, else rule cues
    top_features: list[dict[str, object]] = []
    try:
        pre = pipe.named_steps["prep"]  # type: ignore[union-attr]
        clf = pipe.named_steps["clf"]  # type: ignore[union-attr]
        if hasattr(clf, "coef_"):
            X_tx = pre.transform(row_df)
            names = list(pre.get_feature_names_out())
            vec = X_tx.toarray()[0] if hasattr(X_tx, "toarray") else np.asarray(X_tx)[0]
            contribs = vec * clf.coef_[pred_idx]
            idx_sorted = np.argsort(contribs)[::-1]
            for i in idx_sorted:
                if contribs[i] <= 0 or len(top_features) >= 4:
                    break
                top_features.append(
                    {"feature": str(names[i]).replace("__", ": "), "impact": round(float(contribs[i]), 4)}
                )
    except Exception:
        top_features = []

    if not top_features:
        if delivery_delay_days >= 3:
            top_features.append({"feature": "delivery_delay_days", "impact": round(min(1.0, delivery_delay_days / 7.0), 3)})
        if sentiment_score <= -0.4:
            top_features.append({"feature": "negative_sentiment", "impact": round(abs(sentiment_score), 3)})
        if refund_status in {"stuck", "pending_approval", "rejected"}:
            top_features.append({"feature": f"refund_status: {refund_status}", "impact": 0.75})
        if previous_complaints >= 2:
            top_features.append({"feature": "previous_complaints", "impact": round(min(1.0, previous_complaints / 5.0), 3)})

    escalate = predicted == "critical"
    return {
        "predicted_priority": predicted,
        "probabilities": prob_map,
        "confidence": confidence,
        "top_features": top_features,
        "escalate_recommended": escalate,
        "human_note": (
            "Immediate human escalation recommended. Final priority decision stays with support staff."
            if escalate
            else "Suggested priority generated to assist triage. Agents may override anytime."
        ),
        "model_name": model_key,
        "model_version": version,
        "dataset_source": str(bundle.get("dataset_source", "synthetic_experimental")),
        "is_experimental": bool(bundle.get("is_experimental", True)),
    }


async def predict_and_log_ticket_priority(
    db: AsyncSession,
    *,
    tenant_id: str,
    ticket_id: int | None,
    message_text: str,
    sentiment_score: float = 0.0,
    order_status: str = "processing",
    refund_status: str = "none",
    delivery_delay_days: int = 0,
    previous_complaints: int = 0,
    order_value: float = 1500.0,
    customer_order_count: int = 1,
    language: str = "",
) -> dict[str, object]:
    """Predict priority, persist log row, and emit human alert if Critical."""
    prod_row = await db.scalar(
        select(MLModelRegistry)
        .where(MLModelRegistry.task_name == "ticket_priority", MLModelRegistry.status == "production")
        .order_by(MLModelRegistry.approved_at.desc(), MLModelRegistry.id.desc())
    )
    resolved = _resolve_model_path(prod_row.artifact_path if prod_row else "")
    pred = predict_priority(
        message_text=message_text,
        sentiment_score=sentiment_score,
        order_status=order_status,
        refund_status=refund_status,
        delivery_delay_days=delivery_delay_days,
        previous_complaints=previous_complaints,
        order_value=order_value,
        customer_order_count=customer_order_count,
        language=language,
        model_path=resolved,
    )

    rec = TicketPriorityPrediction(
        tenant_id=tenant_id,
        ticket_id=ticket_id,
        predicted_priority=str(pred["predicted_priority"]),
        probabilities_json=json.dumps(pred["probabilities"]),
        top_features_json=json.dumps(pred["top_features"]),
        escalate_recommended=bool(pred["escalate_recommended"]),
        confidence=float(pred["confidence"]),  # type: ignore[arg-type]
        model_version=str(pred["model_version"]),
        dataset_source=str(pred["dataset_source"]),
    )
    db.add(rec)

    if pred["escalate_recommended"]:
        db.add(
            Notification(
                tenant_id=tenant_id,
                title="Critical Ticket Escalation Suggested",
                message=f"ML triage flagged a critical support issue (conf {int(float(pred['confidence']) * 100)}%). Review immediately.",  # type: ignore[arg-type]
            )
        )

    await db.commit()
    await db.refresh(rec)
    return {"prediction_id": rec.id, "ticket_id": ticket_id, **pred}
