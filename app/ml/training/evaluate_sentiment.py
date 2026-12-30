"""Held-out bilingual evaluation of the multilingual sentiment, emotion & urgency engine."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score

ROOT_DIR = Path(__file__).resolve().parents[3]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.ml.config import DATASETS_DIR, MODELS_DIR, ensure_ml_dirs  # noqa: E402
from app.ml.features.text_preprocess import detect_language_bucket  # noqa: E402
from app.ml.inference.sentiment_service import analyze_sentiment  # noqa: E402
from app.ml.monitoring.mlflow_tracker import start_mlflow_run  # noqa: E402

SENT_LABELS = ["negative", "neutral", "positive"]


def evaluate_sentiment_benchmark(
    dataset_path: Path | None = None,
    force_fallback: bool = False,
    log_mlflow: bool = True,
    write_artifact: bool = True,
) -> dict[str, object]:
    """Evaluate SentimentService strictly on the held-out sentiment_eval_v1.csv benchmark."""
    ensure_ml_dirs()
    csv_path = dataset_path or (DATASETS_DIR / "sentiment_eval_v1.csv")
    df = pd.read_csv(csv_path)

    y_sent_true, y_sent_pred = [], []
    y_emo_true, y_emo_pred = [], []
    y_urg_true, y_urg_pred = [], []
    buckets: dict[str, dict[str, list[str]]] = {}
    engines_seen: set[str] = set()
    versions_seen: set[str] = set()
    errors: list[dict[str, str]] = []

    for row in df.to_dict(orient="records"):
        text = str(row["text"])
        pred = analyze_sentiment(text, force_fallback=force_fallback)
        engines_seen.add(str(pred["engine"]))
        versions_seen.add(str(pred["model_version"]))

        ts, ps = str(row["sentiment"]), str(pred["sentiment"])
        te, pe = str(row["emotion"]), str(pred["emotion"])
        tu, pu = str(row["urgency"]), str(pred["urgency"])
        y_sent_true.append(ts)
        y_sent_pred.append(ps)
        y_emo_true.append(te)
        y_emo_pred.append(pe)
        y_urg_true.append(tu)
        y_urg_pred.append(pu)

        b = detect_language_bucket(text)
        buckets.setdefault(b, {"true": [], "pred": []})
        buckets[b]["true"].append(ts)
        buckets[b]["pred"].append(ps)

        if ts != ps:
            errors.append({"text": text, "bucket": b, "expected": ts, "predicted": ps})

    per_lang = {
        b: {
            "count": len(vals["true"]),
            "accuracy": round(float(accuracy_score(vals["true"], vals["pred"])), 4),
            "macro_f1": round(float(f1_score(vals["true"], vals["pred"], average="macro", zero_division=0)), 4),
        }
        for b, vals in buckets.items()
    }

    report = {
        "task_name": "sentiment",
        "dataset_path": str(csv_path.relative_to(ROOT_DIR)).replace("\\", "/"),
        "dataset_source": "curated_eval_only",
        "num_samples": len(df),
        "engine": next(iter(engines_seen)) if len(engines_seen) == 1 else "mixed",
        "model_version": next(iter(versions_seen)) if len(versions_seen) == 1 else "mixed",
        "sentiment_accuracy": round(float(accuracy_score(y_sent_true, y_sent_pred)), 4),
        "sentiment_macro_f1": round(float(f1_score(y_sent_true, y_sent_pred, average="macro", zero_division=0)), 4),
        "emotion_macro_f1": round(float(f1_score(y_emo_true, y_emo_pred, average="macro", zero_division=0)), 4),
        "urgency_macro_f1": round(float(f1_score(y_urg_true, y_urg_pred, average="macro", zero_division=0)), 4),
        "confusion_matrix_labels": SENT_LABELS,
        "confusion_matrix": confusion_matrix(y_sent_true, y_sent_pred, labels=SENT_LABELS).tolist(),
        "per_language": per_lang,
        "misclassified_examples": errors[:10],
        "disclaimer": (
            "Evaluated on a 56-sample curated bilingual benchmark; treat as directional quality signal, not production SLA."
        ),
    }

    out_dir = MODELS_DIR / "sentiment"
    out_dir.mkdir(parents=True, exist_ok=True)
    ts_ver = datetime.now(timezone.utc).strftime("eval_%Y%m%d_%H%M%S")
    meta_path = out_dir / "sentiment_eval_latest.json"

    if log_mlflow:
        with start_mlflow_run(
            experiment_name="shopease_sentiment_eval",
            run_name=f"sentiment_{report['engine']}_{ts_ver}",
            params={"model_version": report["model_version"], "engine": report["engine"], "num_samples": len(df)},
            metrics={
                "sentiment_accuracy": float(report["sentiment_accuracy"]),
                "sentiment_macro_f1": float(report["sentiment_macro_f1"]),
                "emotion_macro_f1": float(report["emotion_macro_f1"]),
                "urgency_macro_f1": float(report["urgency_macro_f1"]),
            },
            tags={"dataset_source": "curated_eval_only", "is_experimental": "true"},
        ) as run_id:
            report["mlflow_run_id"] = run_id
    else:
        report["mlflow_run_id"] = ""

    if write_artifact:
        meta_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


if __name__ == "__main__":
    fallback_only = "--fallback" in sys.argv[1:]
    print(json.dumps(evaluate_sentiment_benchmark(force_fallback=fallback_only), indent=2, ensure_ascii=False))
