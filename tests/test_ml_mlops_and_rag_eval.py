"""Phase 5 & 6 tests: Approval-gated registry, PSI/KS drift detection & multi-config RAG eval."""

import numpy as np
import pytest

from app.ml.evaluation.rag_evaluator import (
    compute_context_precision,
    compute_faithfulness_and_hallucination,
    compute_ndcg_at_k,
    run_rag_evaluation_suite,
)
from app.ml.monitoring.drift_monitor import compute_psi, detect_tabular_drift
from app.ml.monitoring.mlflow_tracker import promote_model_with_approval, register_candidate_model


def test_drift_psi_and_ks_detection():
    rng = np.random.default_rng(7)
    ref = rng.normal(30.0, 8.0, 300)
    stable = rng.normal(30.5, 8.1, 300)
    shifted = rng.normal(68.0, 12.0, 300)

    assert compute_psi(ref, stable) < 0.10
    assert compute_psi(ref, shifted) > 0.25

    res_stable = detect_tabular_drift({"days": ref.tolist()}, {"days": stable.tolist()})
    assert res_stable["overall_drift_detected"] is False

    res_shift = detect_tabular_drift({"days": ref.tolist()}, {"days": shifted.tolist()})
    assert res_shift["overall_drift_detected"] is True
    assert res_shift["feature_drifts"]["days"]["severity"] == "high"


def test_rag_math_metrics_hand_verified():
    assert compute_ndcg_at_k(["A", "B", "C"], {"A"}, 3) == 1.0
    assert compute_ndcg_at_k(["B", "A", "C"], {"A"}, 3) == round(1.0 / np.log2(3), 4)
    assert compute_ndcg_at_k(["B", "C", "D"], {"A"}, 3) == 0.0
    assert compute_context_precision(["A", "B"], {"A"}, 2) == 1.0

    faith_hi, risk_lo = compute_faithfulness_and_hallucination(
        "5 business days refund", "Refunds are processed within 5 business days to UPI."
    )
    faith_lo, risk_hi = compute_faithfulness_and_hallucination(
        "99 days instant cash", "Refunds are processed within 5 business days to UPI."
    )
    assert faith_hi > faith_lo
    assert risk_lo < risk_hi


@pytest.mark.asyncio
async def test_registry_never_auto_promotes_and_rag_eval_suite(client):
    from app.db.database import get_session_factory

    factory = get_session_factory()
    async with factory() as db:
        m1 = await register_candidate_model(
            db,
            task_name="churn",
            model_name="xgboost",
            version="v_test_1",
            mlflow_run_id="run1",
            artifact_path="artifacts/models/churn/test1.joblib",
            dataset_version_id=None,
            dataset_source="synthetic_experimental",
            metrics_json="{}",
            params_json="{}",
        )
        assert m1.status == "candidate"

        ok1, _, p1 = await promote_model_with_approval(db, model_id=m1.id, approved_by="testadmin")
        assert ok1 and p1.status == "production"

        m2 = await register_candidate_model(
            db,
            task_name="churn",
            model_name="lightgbm",
            version="v_test_2",
            mlflow_run_id="run2",
            artifact_path="artifacts/models/churn/test2.joblib",
            dataset_version_id=None,
            dataset_source="synthetic_experimental",
            metrics_json="{}",
            params_json="{}",
        )
        assert m2.status == "candidate"  # did NOT auto-replace production!

        ok2, _, p2 = await promote_model_with_approval(db, model_id=m2.id, approved_by="testadmin")
        assert ok2 and p2.status == "production"
        await db.refresh(m1)
        assert m1.status == "archived"

        rag_runs = await run_rag_evaluation_suite(persist_db=db, log_mlflow=False)
        assert len(rag_runs) == 4
        hybrid = next(r for r in rag_runs if r["config_name"] == "hybrid_rrf_rerank")
        assert hybrid["num_cases"] == 28
        assert hybrid["recall_at_k"] >= 0.85
