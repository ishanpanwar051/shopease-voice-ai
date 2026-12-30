"""Reproducible Customer Churn training pipeline: LR vs RF vs XGBoost vs LightGBM + SHAP."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import shap
from lightgbm import LGBMClassifier
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import RandomizedSearchCV, StratifiedKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

ROOT_DIR = Path(__file__).resolve().parents[3]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.ml.config import DATASETS_DIR, MODELS_DIR, RANDOM_SEED, ensure_ml_dirs  # noqa: E402
from app.ml.features.churn_features import CHURN_FEATURES  # noqa: E402
from app.ml.monitoring.mlflow_tracker import start_mlflow_run  # noqa: E402


def _eval_binary(y_true: np.ndarray, y_prob: np.ndarray, threshold: float = 0.5) -> dict[str, object]:
    y_pred = (y_prob >= threshold).astype(int)
    cm = confusion_matrix(y_true, y_pred, labels=[0, 1]).tolist()
    return {
        "roc_auc": round(float(roc_auc_score(y_true, y_prob)), 4),
        "pr_auc": round(float(average_precision_score(y_true, y_prob)), 4),
        "f1": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "brier_score": round(float(brier_score_loss(y_true, y_prob)), 4),
        "confusion_matrix": cm,
        "threshold": threshold,
    }


def _build_preprocessor(scale: bool) -> ColumnTransformer:
    steps = [("imputer", SimpleImputer(strategy="median"))]
    if scale:
        steps.append(("scaler", StandardScaler()))
    return ColumnTransformer(
        transformers=[("num", Pipeline(steps), CHURN_FEATURES)],
        remainder="drop",
    )


def _compute_global_shap_summary(best_pipeline: Pipeline, X_sample: pd.DataFrame, model_key: str) -> list[dict[str, object]]:
    """Compute mean absolute SHAP contribution per feature for global explainability."""
    pre: ColumnTransformer = best_pipeline.named_steps["prep"]
    clf = best_pipeline.named_steps["clf"]
    X_tx = pre.transform(X_sample)
    if model_key == "logistic_regression":
        explainer = shap.LinearExplainer(clf, X_tx)
        shap_vals = explainer.shap_values(X_tx)
    else:
        explainer = shap.TreeExplainer(clf)
        raw_vals = explainer.shap_values(X_tx)
        if isinstance(raw_vals, list):
            shap_vals = raw_vals[1]
        elif np.ndim(raw_vals) == 3:
            shap_vals = raw_vals[:, :, 1]
        else:
            shap_vals = raw_vals
    mean_abs = np.abs(shap_vals).mean(axis=0)
    ranked = sorted(
        [{"feature": CHURN_FEATURES[i], "mean_abs_shap": round(float(mean_abs[i]), 4)} for i in range(len(CHURN_FEATURES))],
        key=lambda x: x["mean_abs_shap"],
        reverse=True,
    )
    return ranked


def train_and_compare_churn_models(
    dataset_path: Path | None = None,
    version_tag: str | None = None,
    artifact_dir: Path | None = None,
    update_latest: bool = True,
    log_mlflow: bool = True,
) -> dict[str, object]:
    """Train LR, RF, XGBoost & LightGBM on train split, tune with 5-fold CV, evaluate val & holdout test."""
    ensure_ml_dirs()
    csv_path = dataset_path or (DATASETS_DIR / "churn_v1.csv")
    df = pd.read_csv(csv_path)

    train_df = df[df["split"] == "train"].reset_index(drop=True)
    val_df = df[df["split"] == "val"].reset_index(drop=True)
    test_df = df[df["split"] == "test"].reset_index(drop=True)

    X_train, y_train = train_df[CHURN_FEATURES], train_df["churned"].astype(int).to_numpy()
    X_val, y_val = val_df[CHURN_FEATURES], val_df["churned"].astype(int).to_numpy()
    X_test, y_test = test_df[CHURN_FEATURES], test_df["churned"].astype(int).to_numpy()

    neg_cnt = int((y_train == 0).sum())
    pos_cnt = max(1, int((y_train == 1).sum()))
    scale_pos = round(neg_cnt / pos_cnt, 3)

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=RANDOM_SEED)

    candidates = {
        "logistic_regression": (
            Pipeline(
                [
                    ("prep", _build_preprocessor(scale=True)),
                    (
                        "clf",
                        LogisticRegression(
                            class_weight="balanced",
                            max_iter=1000,
                            random_state=RANDOM_SEED,
                        ),
                    ),
                ]
            ),
            {"clf__alpha": [0.5, 1.0, 2.0, 10.0, 20.0]},
        ),
        "random_forest": (
            Pipeline(
                [
                    ("prep", _build_preprocessor(scale=False)),
                    (
                        "clf",
                        RandomForestClassifier(
                            class_weight="balanced_subsample",
                            random_state=RANDOM_SEED,
                            n_jobs=-1,
                        ),
                    ),
                ]
            ),
            {
                "clf__n_estimators": [120, 200],
                "clf__max_depth": [5, 8, 12],
                "clf__min_samples_leaf": [3, 6],
            },
        ),
        "xgboost": (
            Pipeline(
                [
                    ("prep", _build_preprocessor(scale=False)),
                    (
                        "clf",
                        XGBClassifier(
                            scale_pos_weight=scale_pos,
                            eval_metric="logloss",
                            random_state=RANDOM_SEED,
                            n_jobs=4,
                        ),
                    ),
                ]
            ),
            {
                "clf__n_estimators": [100, 180],
                "clf__max_depth": [3, 4, 5],
                "clf__learning_rate": [0.03, 0.06, 0.1],
                "clf__subsample": [0.8, 1.0],
            },
        ),
        "lightgbm": (
            Pipeline(
                [
                    ("prep", _build_preprocessor(scale=False)),
                    (
                        "clf",
                        LGBMClassifier(
                            class_weight="balanced",
                            random_state=RANDOM_SEED,
                            n_jobs=4,
                            verbose=-1,
                        ),
                    ),
                ]
            ),
            {
                "clf__n_estimators": [100, 180],
                "clf__num_leaves": [15, 31],
                "clf__learning_rate": [0.03, 0.06, 0.1],
                "clf__min_child_samples": [20, 35],
            },
        ),
    }

    comparison: dict[str, dict[str, object]] = {}
    fitted_models: dict[str, Pipeline] = {}

    for key, (pipe, grid) in candidates.items():
        search = RandomizedSearchCV(
            pipe,
            param_distributions=grid,
            n_iter=min(6, int(np.prod([len(v) for v in grid.values()]))),
            scoring="roc_auc",
            cv=cv,
            random_state=RANDOM_SEED,
            n_jobs=1,
            refit=True,
        )
        search.fit(X_train, y_train)
        best_pipe: Pipeline = search.best_estimator_
        val_prob = best_pipe.predict_proba(X_val)[:, 1]
        val_metrics = _eval_binary(y_val, val_prob, threshold=0.5)
        comparison[key] = {
            "cv_roc_auc": round(float(search.best_score_), 4),
            "best_params": search.best_params_,
            "val_metrics": val_metrics,
        }
        fitted_models[key] = best_pipe

    # Select winner strictly on validation ROC-AUC (never on holdout test!)
    winner_key = max(comparison, key=lambda k: float(comparison[k]["val_metrics"]["roc_auc"]))  # type: ignore[index]
    winner_pipe = fitted_models[winner_key]

    # Single untouched holdout test evaluation
    test_prob = winner_pipe.predict_proba(X_test)[:, 1]
    test_metrics = _eval_binary(y_test, test_prob, threshold=0.5)

    # Global SHAP summary on deterministic test slice (max 250 rows to stay fast on 7.65 GB RAM)
    shap_sample = X_test.iloc[: min(250, len(X_test))]
    global_shap = _compute_global_shap_summary(winner_pipe, shap_sample, winner_key)

    # Save reference sample distributions for PSI/KS drift monitoring
    ref_distributions: dict[str, list[float]] = {}
    for col in CHURN_FEATURES:
        vals = X_train[col].dropna().astype(float).to_numpy()
        if vals.size > 400:
            idx = np.linspace(0, vals.size - 1, 400, dtype=int)
            vals = vals[idx]
        ref_distributions[col] = [round(float(v), 4) for v in vals]

    ts_ver = version_tag or datetime.now(timezone.utc).strftime("v1_%Y%m%d_%H%M%S")
    out_dir = Path(artifact_dir) if artifact_dir is not None else (MODELS_DIR / "churn")
    out_dir.mkdir(parents=True, exist_ok=True)
    model_path = out_dir / f"churn_{winner_key}_{ts_ver}.joblib"
    meta_path = out_dir / f"churn_{winner_key}_{ts_ver}_meta.json"
    latest_path = out_dir / "churn_candidate_latest.joblib"
    latest_meta_path = out_dir / "churn_candidate_latest_meta.json"

    bundle = {
        "pipeline": winner_pipe,
        "model_key": winner_key,
        "version": ts_ver,
        "features": CHURN_FEATURES,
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
        "task_name": "churn",
        "winner_model": winner_key,
        "version": ts_ver,
        "dataset_path": rel_dataset,
        "dataset_source": "synthetic_experimental",
        "is_experimental": True,
        "split_sizes": {"train": len(train_df), "val": len(val_df), "test": len(test_df)},
        "positive_rate_train": round(float(y_train.mean()), 4),
        "comparison": comparison,
        "holdout_test_metrics": test_metrics,
        "global_shap_importance": global_shap,
        "reference_distributions": ref_distributions,
        "artifact_path": rel_artifact,
    }

    if log_mlflow:
        with start_mlflow_run(
            experiment_name="shopease_churn_prediction",
            run_name=f"churn_{winner_key}_{ts_ver}",
            params={
                "winner_model": winner_key,
                "train_rows": len(train_df),
                "val_rows": len(val_df),
                "test_rows": len(test_df),
                "scale_pos_weight": scale_pos,
                **{f"best_{k}": v for k, v in comparison[winner_key]["best_params"].items()},  # type: ignore[union-attr]
            },
            metrics={
                "val_roc_auc": float(comparison[winner_key]["val_metrics"]["roc_auc"]),  # type: ignore[index]
                "val_pr_auc": float(comparison[winner_key]["val_metrics"]["pr_auc"]),  # type: ignore[index]
                "test_roc_auc": float(test_metrics["roc_auc"]),
                "test_pr_auc": float(test_metrics["pr_auc"]),
                "test_f1": float(test_metrics["f1"]),
                "test_precision": float(test_metrics["precision"]),
                "test_recall": float(test_metrics["recall"]),
                "test_brier": float(test_metrics["brier_score"]),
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
    out = train_and_compare_churn_models()
    # Print concise report without dumping raw reference arrays
    summary = {k: v for k, v in out.items() if k != "reference_distributions"}
    print(json.dumps(summary, indent=2))
