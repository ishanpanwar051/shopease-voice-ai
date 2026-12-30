"""Reproducible bilingual 4-class Ticket Priority training pipeline (TF-IDF + structured features)."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

ROOT_DIR = Path(__file__).resolve().parents[3]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.ml.config import DATASETS_DIR, MODELS_DIR, PRIORITY_CLASSES, RANDOM_SEED, ensure_ml_dirs  # noqa: E402
from app.ml.features.ticket_features import TICKET_CAT_COLS, TICKET_NUM_COLS, TICKET_TEXT_COL  # noqa: E402
from app.ml.monitoring.mlflow_tracker import start_mlflow_run  # noqa: E402

LABEL_LIST = list(PRIORITY_CLASSES)


def _build_preprocessor(scale_numeric: bool) -> ColumnTransformer:
    num_steps = [("imputer", SimpleImputer(strategy="median"))]
    if scale_numeric:
        num_steps.append(("scaler", StandardScaler()))
    return ColumnTransformer(
        transformers=[
            (
                "text",
                TfidfVectorizer(
                    ngram_range=(1, 2),
                    min_df=2,
                    max_features=1200,
                    sublinear_tf=True,
                    token_pattern=r"(?u)\b[\w\u0900-\u097f]{2,}\b",
                ),
                TICKET_TEXT_COL,
            ),
            ("num", Pipeline(num_steps), TICKET_NUM_COLS),
            ("cat", OneHotEncoder(handle_unknown="ignore"), TICKET_CAT_COLS),
        ],
        remainder="drop",
    )


def _eval_multiclass(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, object]:
    cm = confusion_matrix(y_true, y_pred, labels=LABEL_LIST).tolist()
    per_class = classification_report(
        y_true,
        y_pred,
        labels=LABEL_LIST,
        output_dict=True,
        zero_division=0,
    )
    return {
        "macro_f1": round(float(f1_score(y_true, y_pred, average="macro", zero_division=0)), 4),
        "weighted_f1": round(float(f1_score(y_true, y_pred, average="weighted", zero_division=0)), 4),
        "macro_precision": round(float(precision_score(y_true, y_pred, average="macro", zero_division=0)), 4),
        "macro_recall": round(float(recall_score(y_true, y_pred, average="macro", zero_division=0)), 4),
        "critical_recall": round(float(per_class.get("critical", {}).get("recall", 0.0)), 4),
        "confusion_matrix_labels": LABEL_LIST,
        "confusion_matrix": cm,
        "per_class": {
            lbl: {
                "precision": round(float(per_class[lbl]["precision"]), 4),
                "recall": round(float(per_class[lbl]["recall"]), 4),
                "f1": round(float(per_class[lbl]["f1-score"]), 4),
                "support": int(per_class[lbl]["support"]),
            }
            for lbl in LABEL_LIST
        },
    }


def _extract_top_features(pipe: Pipeline, top_n: int = 12) -> list[dict[str, object]]:
    pre: ColumnTransformer = pipe.named_steps["prep"]
    clf = pipe.named_steps["clf"]
    try:
        names = list(pre.get_feature_names_out())
    except Exception:
        return []
    if hasattr(clf, "feature_importances_"):
        weights = np.asarray(clf.feature_importances_, dtype=float)
    elif hasattr(clf, "coef_"):
        weights = np.abs(np.asarray(clf.coef_, dtype=float)).mean(axis=0)
    else:
        return []
    top_idx = np.argsort(weights)[::-1][:top_n]
    return [
        {"feature": str(names[i]).replace("__", ": "), "importance": round(float(weights[i]), 4)}
        for i in top_idx
    ]


def train_and_compare_priority_models(
    dataset_path: Path | None = None,
    version_tag: str | None = None,
    artifact_dir: Path | None = None,
    update_latest: bool = True,
    log_mlflow: bool = True,
) -> dict[str, object]:
    """Train & compare LR, RF, and LightGBM on bilingual ticket priority classification."""
    ensure_ml_dirs()
    csv_path = dataset_path or (DATASETS_DIR / "ticket_priority_v1.csv")
    df = pd.read_csv(csv_path)

    feature_cols = [TICKET_TEXT_COL] + TICKET_NUM_COLS + TICKET_CAT_COLS
    train_df = df[df["split"] == "train"].reset_index(drop=True)
    val_df = df[df["split"] == "val"].reset_index(drop=True)
    test_df = df[df["split"] == "test"].reset_index(drop=True)

    X_train, y_train = train_df[feature_cols], train_df["priority"].astype(str).to_numpy()
    X_val, y_val = val_df[feature_cols], val_df["priority"].astype(str).to_numpy()
    X_test, y_test = test_df[feature_cols], test_df["priority"].astype(str).to_numpy()

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=RANDOM_SEED)

    candidates = {
        "logistic_regression": Pipeline(
            [
                ("prep", _build_preprocessor(scale_numeric=True)),
                (
                    "clf",
                    LogisticRegression(
                        class_weight="balanced",
                        alpha=round(1.0 / 1.5, 4),
                        max_iter=1200,
                        random_state=RANDOM_SEED,
                    ),
                ),
            ]
        ),
        "random_forest": Pipeline(
            [
                ("prep", _build_preprocessor(scale_numeric=False)),
                (
                    "clf",
                    RandomForestClassifier(
                        n_estimators=180,
                        max_depth=14,
                        class_weight="balanced_subsample",
                        random_state=RANDOM_SEED,
                        n_jobs=-1,
                    ),
                ),
            ]
        ),
        "lightgbm": Pipeline(
            [
                ("prep", _build_preprocessor(scale_numeric=False)),
                (
                    "clf",
                    LGBMClassifier(
                        n_estimators=140,
                        learning_rate=0.06,
                        num_leaves=24,
                        class_weight="balanced",
                        random_state=RANDOM_SEED,
                        n_jobs=4,
                        verbose=-1,
                    ),
                ),
            ]
        ),
    }

    comparison: dict[str, dict[str, object]] = {}
    fitted: dict[str, Pipeline] = {}
    for key, pipe in candidates.items():
        cv_scores = cross_val_score(pipe, X_train, y_train, cv=cv, scoring="f1_macro", n_jobs=1)
        pipe.fit(X_train, y_train)
        val_pred = pipe.predict(X_val)
        comparison[key] = {
            "cv_macro_f1": round(float(cv_scores.mean()), 4),
            "cv_std": round(float(cv_scores.std()), 4),
            "val_metrics": _eval_multiclass(y_val, val_pred),
        }
        fitted[key] = pipe

    # Prioritize validation macro F1
    winner_key = max(comparison, key=lambda k: float(comparison[k]["val_metrics"]["macro_f1"]))  # type: ignore[index]
    winner_pipe = fitted[winner_key]
    test_pred = winner_pipe.predict(X_test)
    test_metrics = _eval_multiclass(y_test, test_pred)
    top_features = _extract_top_features(winner_pipe)

    ts_ver = version_tag or datetime.now(timezone.utc).strftime("v1_%Y%m%d_%H%M%S")
    out_dir = Path(artifact_dir) if artifact_dir is not None else (MODELS_DIR / "ticket_priority")
    out_dir.mkdir(parents=True, exist_ok=True)
    model_path = out_dir / f"priority_{winner_key}_{ts_ver}.joblib"
    meta_path = out_dir / f"priority_{winner_key}_{ts_ver}_meta.json"
    latest_path = out_dir / "priority_candidate_latest.joblib"
    latest_meta_path = out_dir / "priority_candidate_latest_meta.json"

    bundle = {
        "pipeline": winner_pipe,
        "model_key": winner_key,
        "version": ts_ver,
        "classes": list(winner_pipe.classes_),
        "feature_cols": feature_cols,
        "dataset_source": "synthetic_experimental",
        "is_experimental": True,
    }
    joblib.dump(bundle, model_path)
    if update_latest:
        joblib.dump(bundle, latest_path)

    try:
        rel_dataset = str(csv_path.resolve().relative_to(ROOT_DIR)).replace("\\", "/")
    except ValueError:
        rel_dataset = str(csv_path).replace("\\", "/")
    try:
        rel_artifact = str(model_path.resolve().relative_to(ROOT_DIR)).replace("\\", "/")
    except ValueError:
        rel_artifact = str(model_path).replace("\\", "/")

    report = {
        "task_name": "ticket_priority",
        "winner_model": winner_key,
        "version": ts_ver,
        "dataset_path": rel_dataset,
        "dataset_source": "synthetic_experimental",
        "is_experimental": True,
        "split_sizes": {"train": len(train_df), "val": len(val_df), "test": len(test_df)},
        "comparison": comparison,
        "holdout_test_metrics": test_metrics,
        "top_features": top_features,
        "artifact_path": rel_artifact,
    }

    if log_mlflow:
        with start_mlflow_run(
            experiment_name="shopease_ticket_priority",
            run_name=f"priority_{winner_key}_{ts_ver}",
            params={
                "winner_model": winner_key,
                "train_rows": len(train_df),
                "val_rows": len(val_df),
                "test_rows": len(test_df),
            },
            metrics={
                "val_macro_f1": float(comparison[winner_key]["val_metrics"]["macro_f1"]),  # type: ignore[index]
                "test_macro_f1": float(test_metrics["macro_f1"]),
                "test_weighted_f1": float(test_metrics["weighted_f1"]),
                "test_critical_recall": float(test_metrics["critical_recall"]),
            },
            tags={
                "dataset_source": "synthetic_experimental",
                "is_experimental": "true",
                "model_status": "candidate",
            },
            artifact_paths=[model_path],
        ) as run_id:
            report["mlflow_run_id"] = run_id
    else:
        report["mlflow_run_id"] = ""

    meta_text = json.dumps(report, indent=2)
    meta_path.write_text(meta_text, encoding="utf-8")
    if update_latest:
        latest_meta_path.write_text(meta_text, encoding="utf-8")
    return report


if __name__ == "__main__":
    print(json.dumps(train_and_compare_priority_models(), indent=2))
