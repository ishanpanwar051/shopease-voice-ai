"""Lazy-loaded Customer Churn inference service with per-customer SHAP explanations."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import shap
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ChurnPrediction, MLModelRegistry
from app.ml.config import CHURN_HIGH_THRESHOLD, CHURN_LOW_THRESHOLD, MODELS_DIR, ROOT_DIR
from app.ml.features.churn_features import (
    CHURN_FEATURES,
    FEATURE_LABELS,
    extract_customer_churn_features,
)

logger = logging.getLogger("shopease.ml.churn")

_CHURN_CACHE: dict[str, object] = {"bundle": None, "path": "", "mtime": 0.0}


def _recommend_retention_action(risk: str, top_features: list[str], feats: dict[str, float | None]) -> str:
    if risk == "low":
        return "Maintain normal loyalty outreach; no urgent retention incentive needed."
    actions: list[str] = []
    if "delivery_delays" in top_features or (feats.get("delivery_delays") or 0) >= 2:
        actions.append("offer complimentary express shipping on next order")
    if "refund_count" in top_features or "order_cancellations" in top_features:
        actions.append("follow up with a personalized quality-check call")
    if "complaint_count" in top_features or "avg_sentiment_score" in top_features:
        actions.append("assign senior support specialist for proactive resolution")
    if "days_since_last_purchase" in top_features or (feats.get("days_since_last_purchase") or 0) >= 60:
        actions.append("send a time-limited win-back coupon (10-15%)")
    if not actions:
        actions.append("schedule a polite check-in callback and review recent orders")
    prefix = "High priority retention: " if risk == "high" else "Proactive check-in: "
    return prefix + "; ".join(actions[:2]).capitalize() + "."


def _human_reason(feat: str, val: float | None, shap_val: float) -> str:
    label = FEATURE_LABELS.get(feat, feat)
    direction = "increases churn risk" if shap_val > 0 else "reduces churn risk"
    if val is None:
        return f"{label} missing (median imputed) — {direction}"
    if feat == "days_since_last_purchase":
        return f"No purchase in {int(val)} days — {direction}"
    if feat == "total_spend":
        return f"Total spending Rs. {val:,.0f} — {direction}"
    if feat == "avg_sentiment_score":
        return f"Average call sentiment {val:+.2f} — {direction}"
    if feat == "engagement_score":
        return f"Engagement score {val:.0f}/100 — {direction}"
    return f"{label}: {val:.0f} — {direction}"


def _resolve_model_path(db_prod_path: str = "") -> Path | None:
    if db_prod_path:
        p = ROOT_DIR / db_prod_path
        if p.exists():
            return p
    fallback = MODELS_DIR / "churn" / "churn_candidate_latest.joblib"
    return fallback if fallback.exists() else None


def load_churn_bundle(model_path: Path) -> dict[str, object]:
    mtime = model_path.stat().st_mtime
    if (
        _CHURN_CACHE["bundle"] is not None
        and _CHURN_CACHE["path"] == str(model_path)
        and _CHURN_CACHE["mtime"] == mtime
    ):
        return _CHURN_CACHE["bundle"]  # type: ignore[return-value]
    bundle = joblib.load(model_path)
    _CHURN_CACHE.update({"bundle": bundle, "path": str(model_path), "mtime": mtime})
    return bundle


def score_feature_row(features: dict[str, float | None], model_path: Path | None = None) -> dict[str, object]:
    """Run churn prediction + per-row SHAP explanation from a single feature dictionary."""
    resolved = model_path or _resolve_model_path()
    if resolved is None:
        raise FileNotFoundError("No trained churn model artifact found. Run Phase 2 training first.")

    bundle = load_churn_bundle(resolved)
    pipe = bundle["pipeline"]
    model_key = str(bundle.get("model_key", "unknown"))
    version = str(bundle.get("version", "v1"))
    dataset_source = str(bundle.get("dataset_source", "synthetic_experimental"))

    row_df = pd.DataFrame([{col: (np.nan if features.get(col) is None else features[col]) for col in CHURN_FEATURES}])
    prob = float(pipe.predict_proba(row_df)[0, 1])  # type: ignore[union-attr]
    prob = round(max(0.0, min(1.0, prob)), 4)

    if prob >= CHURN_HIGH_THRESHOLD:
        risk = "high"
    elif prob >= CHURN_LOW_THRESHOLD:
        risk = "medium"
    else:
        risk = "low"

    # Compute local SHAP contributions
    reasons: list[dict[str, object]] = []
    try:
        pre = pipe.named_steps["prep"]  # type: ignore[union-attr]
        clf = pipe.named_steps["clf"]  # type: ignore[union-attr]
        X_tx = pre.transform(row_df)
        if model_key == "logistic_regression":
            # Exact log-odds contribution per standardized feature
            coefs = clf.coef_[0]
            contribs = X_tx[0] * coefs
        else:
            explainer = shap.TreeExplainer(clf)
            raw_vals = explainer.shap_values(X_tx)
            if isinstance(raw_vals, list):
                contribs = raw_vals[1][0]
            elif np.ndim(raw_vals) == 3:
                contribs = raw_vals[0, :, 1]
            else:
                contribs = raw_vals[0]

        pairs = [
            (CHURN_FEATURES[i], float(contribs[i]))
            for i in range(len(CHURN_FEATURES))
        ]
        # Prioritize positive risk drivers for medium/high risk, else largest magnitude
        if risk in {"medium", "high"}:
            pairs.sort(key=lambda x: (-x[1], -abs(x[1])))
        else:
            pairs.sort(key=lambda x: -abs(x[1]))

        for feat, sv in pairs[:3]:
            reasons.append(
                {
                    "feature": feat,
                    "label": FEATURE_LABELS.get(feat, feat),
                    "value": features.get(feat),
                    "shap_impact": round(sv, 4),
                    "reason": _human_reason(feat, features.get(feat), sv),
                }
            )
    except Exception as exc:
        logger.warning("SHAP local explanation failed (%s); returning feature summary.", exc)

    top_feat_names = [str(r["feature"]) for r in reasons]
    action = _recommend_retention_action(risk, top_feat_names, features)
    return {
        "churn_probability": prob,
        "risk_category": risk,
        "reasons": reasons,
        "recommended_action": action,
        "model_name": model_key,
        "model_version": version,
        "dataset_source": dataset_source,
        "is_experimental": bool(bundle.get("is_experimental", True)),
    }


async def predict_and_log_customer_churn(
    db: AsyncSession,
    tenant_id: str,
    customer_id: int,
) -> dict[str, object]:
    """Extract live DB features for a tenant customer, run ML+SHAP, and persist prediction."""
    features, sufficiency = await extract_customer_churn_features(db, tenant_id, customer_id)

    prod_row = await db.scalar(
        select(MLModelRegistry)
        .where(MLModelRegistry.task_name == "churn", MLModelRegistry.status == "production")
        .order_by(MLModelRegistry.approved_at.desc(), MLModelRegistry.id.desc())
    )
    resolved = _resolve_model_path(prod_row.artifact_path if prod_row else "")
    pred = score_feature_row(features, model_path=resolved)
    serving_status = "production" if (prod_row is not None and resolved is not None) else "candidate_experimental"

    record = ChurnPrediction(
        tenant_id=tenant_id,
        customer_id=customer_id,
        model_version=str(pred["model_version"]),
        dataset_source=str(pred["dataset_source"]),
        churn_probability=float(pred["churn_probability"]),  # type: ignore[arg-type]
        risk_category=str(pred["risk_category"]),
        top_reasons_json=json.dumps(pred["reasons"]),
        recommended_action=str(pred["recommended_action"]),
        feature_snapshot_json=json.dumps(features),
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)

    return {
        "prediction_id": record.id,
        "customer_id": customer_id,
        "serving_status": serving_status,
        "features": features,
        "data_sufficiency": sufficiency,
        "predicted_at": record.predicted_at.isoformat() if record.predicted_at else None,
        **pred,
    }
