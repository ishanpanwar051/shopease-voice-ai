"""Central configuration and artifact paths for ShopEase ML & MLOps."""

from __future__ import annotations

from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
ARTIFACTS_DIR = ROOT_DIR / "artifacts"
DATASETS_DIR = ARTIFACTS_DIR / "datasets"
MODELS_DIR = ARTIFACTS_DIR / "models"
MLFLOW_DIR = ARTIFACTS_DIR / "mlflow"
MLFLOW_DB_PATH = MLFLOW_DIR / "mlflow.db"
MLFLOW_ARTIFACTS_DIR = MLFLOW_DIR / "mlruns"

MLFLOW_TRACKING_URI = f"sqlite:///{MLFLOW_DB_PATH.as_posix()}"

# Sentiment multilingual compact Transformer (~540 MB weights, CPU-safe for 7.65 GB RAM)
DEFAULT_SENTIMENT_MODEL_ID = "lxyuan/distilbert-base-multilingual-cased-sentiments-student"

# Risk thresholds for Churn Prediction
CHURN_LOW_THRESHOLD = 0.35
CHURN_HIGH_THRESHOLD = 0.65

# Drift detection thresholds (PSI)
PSI_MODERATE_DRIFT = 0.10
PSI_HIGH_DRIFT = 0.25
KS_ALPHA = 0.05

# Ticket priority labels (extended from low|medium|high|urgent while keeping urgent compatible)
PRIORITY_CLASSES = ("low", "medium", "high", "critical")

RANDOM_SEED = 42


def ensure_ml_dirs() -> None:
    """Create local ML artifact, dataset, model, and MLflow directories safely."""
    for directory in (ARTIFACTS_DIR, DATASETS_DIR, MODELS_DIR, MLFLOW_DIR, MLFLOW_ARTIFACTS_DIR):
        directory.mkdir(parents=True, exist_ok=True)
