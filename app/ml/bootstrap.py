"""One-shot reproducible bootstrap running Phases 1-6 against local artifacts & DB.

Generates datasets (if missing), trains Churn & Ticket Priority *candidate* models,
evaluates Sentiment (Transformer or fallback), runs 4-config RAG evaluation, registers
versions in MLDatasetVersion + MLModelRegistry (never auto-promoting to production),
and logs an initial baseline drift check.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.db.database import close_db, get_session_factory, init_db  # noqa: E402
from app.db.models import MLDriftReport  # noqa: E402
from app.ml.config import DATASETS_DIR, MODELS_DIR  # noqa: E402
from app.ml.datasets.generate_datasets import generate_all_datasets  # noqa: E402
from app.ml.evaluation.rag_evaluator import run_rag_evaluation_suite  # noqa: E402
from app.ml.monitoring.drift_monitor import detect_tabular_drift  # noqa: E402
from app.ml.monitoring.mlflow_tracker import register_candidate_model, upsert_dataset_version  # noqa: E402
from app.ml.training.evaluate_sentiment import evaluate_sentiment_benchmark  # noqa: E402
from app.ml.training.train_churn import train_and_compare_churn_models  # noqa: E402
from app.ml.training.train_ticket_priority import train_and_compare_priority_models  # noqa: E402


async def bootstrap_intelligence_platform(download_transformer: bool = False) -> dict[str, object]:
    manifest_path = DATASETS_DIR / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        manifest = generate_all_datasets()

    await init_db()
    factory = get_session_factory()
    summary: dict[str, object] = {}

    async with factory() as db:
        ds_ids: dict[str, int] = {}
        for key, meta in manifest.items():
            row = await upsert_dataset_version(
                db,
                name=str(meta["name"]),
                version=str(meta["version"]),
                source_type=str(meta["source_type"]),
                row_count=int(meta["row_count"]),
                sha256_hash=str(meta["sha256_hash"]),
                file_path=str(meta["file_path"]),
                schema_json=json.dumps(meta.get("schema", {})),
                notes=str(meta.get("notes", "")),
            )
            ds_ids[key] = row.id

        # 1. Churn training + candidate registration
        churn_report = await asyncio.to_thread(train_and_compare_churn_models)
        churn_reg = await register_candidate_model(
            db,
            task_name="churn",
            model_name=str(churn_report["winner_model"]),
            version=str(churn_report["version"]),
            mlflow_run_id=str(churn_report.get("mlflow_run_id", "")),
            artifact_path=str(churn_report["artifact_path"]),
            dataset_version_id=ds_ids.get("churn_v1"),
            dataset_source="synthetic_experimental",
            metrics_json=json.dumps(churn_report["holdout_test_metrics"]),
            params_json=json.dumps(churn_report.get("split_sizes", {})),
            is_experimental=True,
        )
        summary["churn"] = {
            "registry_id": churn_reg.id,
            "status": churn_reg.status,
            "winner": churn_report["winner_model"],
            "test_metrics": churn_report["holdout_test_metrics"],
        }

        # 2. Ticket Priority training + candidate registration
        prio_report = await asyncio.to_thread(train_and_compare_priority_models)
        prio_reg = await register_candidate_model(
            db,
            task_name="ticket_priority",
            model_name=str(prio_report["winner_model"]),
            version=str(prio_report["version"]),
            mlflow_run_id=str(prio_report.get("mlflow_run_id", "")),
            artifact_path=str(prio_report["artifact_path"]),
            dataset_version_id=ds_ids.get("ticket_priority_v1"),
            dataset_source="synthetic_experimental",
            metrics_json=json.dumps(prio_report["holdout_test_metrics"]),
            params_json=json.dumps(prio_report.get("split_sizes", {})),
            is_experimental=True,
        )
        summary["ticket_priority"] = {
            "registry_id": prio_reg.id,
            "status": prio_reg.status,
            "winner": prio_report["winner_model"],
            "test_macro_f1": prio_report["holdout_test_metrics"]["macro_f1"],
        }

        # 3. Sentiment evaluation (uses Transformer if enabled/available, else transparent lexical fallback)
        sent_report = await asyncio.to_thread(
            evaluate_sentiment_benchmark, None, (not download_transformer)
        )
        summary["sentiment"] = {
            "engine": sent_report["engine"],
            "accuracy": sent_report["sentiment_accuracy"],
            "macro_f1": sent_report["sentiment_macro_f1"],
            "num_samples": sent_report["num_samples"],
        }

        # 4. Advanced 4-config RAG evaluation
        rag_runs = await run_rag_evaluation_suite(persist_db=db)
        summary["rag_eval"] = [
            {
                "config": r["config_name"],
                "P@3": r["precision_at_k"],
                "R@3": r["recall_at_k"],
                "MRR": r["mrr"],
                "NDCG@3": r["ndcg_at_k"],
                "Faithfulness": r["faithfulness"],
                "Relevancy": r["answer_relevancy"],
            }
            for r in rag_runs
        ]

        # 5. Baseline churn drift check (reference vs reference validation split)
        ref_dist = churn_report.get("reference_distributions", {})
        if ref_dist:
            drift = detect_tabular_drift(ref_dist, ref_dist)  # type: ignore[arg-type]
            db.add(
                MLDriftReport(
                    task_name="churn",
                    reference_dataset_version=str(churn_report["version"]),
                    sample_count=int(drift["sample_count"]),  # type: ignore[arg-type]
                    overall_drift_detected=bool(drift["overall_drift_detected"]),
                    drift_share=float(drift["drift_share"]),  # type: ignore[arg-type]
                    feature_drifts_json=json.dumps(drift["feature_drifts"]),
                    report_engine="psi_ks_scipy_baseline",
                )
            )
            await db.commit()
            summary["baseline_drift"] = {
                "overall_drift_detected": drift["overall_drift_detected"],
                "drift_share": drift["drift_share"],
            }

    await close_db()
    return summary


if __name__ == "__main__":
    use_hf = "--transformer" in sys.argv[1:]
    print(json.dumps(asyncio.run(bootstrap_intelligence_platform(download_transformer=use_hf)), indent=2))
