"""MLflow experiment tracking wrapper & approval-gated model registry helper."""

from __future__ import annotations

import importlib.util
import logging
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import MLDatasetVersion, MLModelRegistry
from app.ml.config import MLFLOW_ARTIFACTS_DIR, MLFLOW_DB_PATH, ensure_ml_dirs

logger = logging.getLogger("shopease.ml.mlflow")


def get_tracking_uri() -> str:
    """Return SQLite MLflow tracking URI when alembic is installed, else opt-in file store."""
    ensure_ml_dirs()
    if importlib.util.find_spec("alembic") is not None:
        return f"sqlite:///{MLFLOW_DB_PATH.as_posix()}"
    os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE", "true")
    return MLFLOW_ARTIFACTS_DIR.as_uri()


def is_mlflow_available() -> bool:
    try:
        import mlflow  # noqa: F401

        return True
    except Exception:
        return False


@contextmanager
def start_mlflow_run(
    experiment_name: str,
    run_name: str,
    params: dict[str, object] | None = None,
    metrics: dict[str, float] | None = None,
    tags: dict[str, str] | None = None,
    artifact_paths: list[Path] | None = None,
) -> Iterator[str]:
    """
    Context manager logging params, metrics, tags & artifacts to local MLflow.
    Yields run_id (empty string if MLflow is unavailable in a slim deployment).
    """
    if not is_mlflow_available():
        logger.warning("MLflow not installed; skipping remote/local run logging for %s.", run_name)
        yield ""
        return

    import mlflow

    tracking_uri = get_tracking_uri()
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment(experiment_name)
    with mlflow.start_run(run_name=run_name) as active:
        if tags:
            mlflow.set_tags({str(k): str(v) for k, v in tags.items()})
        if params:
            safe_params = {str(k): str(v)[:250] for k, v in params.items()}
            mlflow.log_params(safe_params)
        if metrics:
            safe_metrics = {
                str(k): float(v)
                for k, v in metrics.items()
                if isinstance(v, (int, float))
            }
            mlflow.log_metrics(safe_metrics)
        if artifact_paths:
            for p in artifact_paths:
                if p.exists():
                    mlflow.log_artifact(str(p))
        yield str(active.info.run_id)


async def upsert_dataset_version(
    db: AsyncSession,
    *,
    name: str,
    version: str,
    source_type: str,
    row_count: int,
    sha256_hash: str,
    file_path: str,
    schema_json: str,
    notes: str = "",
) -> MLDatasetVersion:
    """Register or return an existing dataset version record."""
    existing = await db.scalar(
        select(MLDatasetVersion).where(
            MLDatasetVersion.name == name,
            MLDatasetVersion.version == version,
        )
    )
    if existing is not None:
        return existing
    rec = MLDatasetVersion(
        name=name,
        version=version,
        source_type=source_type,
        row_count=row_count,
        sha256_hash=sha256_hash,
        file_path=file_path,
        schema_json=schema_json,
        notes=notes,
    )
    db.add(rec)
    await db.commit()
    await db.refresh(rec)
    return rec


async def register_candidate_model(
    db: AsyncSession,
    *,
    task_name: str,
    model_name: str,
    version: str,
    mlflow_run_id: str,
    artifact_path: str,
    dataset_version_id: int | None,
    dataset_source: str,
    metrics_json: str,
    params_json: str,
    feature_schema_json: str = "{}",
    is_experimental: bool = True,
) -> MLModelRegistry:
    """
    Register a newly trained model strictly as `status="candidate"`.
    Candidate models NEVER replace a production model automatically.
    """
    rec = MLModelRegistry(
        task_name=task_name,
        model_name=model_name,
        version=version,
        mlflow_run_id=mlflow_run_id,
        artifact_path=artifact_path,
        status="candidate",
        dataset_version_id=dataset_version_id,
        dataset_source=dataset_source,
        metrics_json=metrics_json,
        params_json=params_json,
        feature_schema_json=feature_schema_json,
        is_experimental=is_experimental,
    )
    db.add(rec)
    await db.commit()
    await db.refresh(rec)
    return rec


async def promote_model_with_approval(
    db: AsyncSession,
    *,
    model_id: int,
    approved_by: str,
    approval_note: str = "",
) -> tuple[bool, str, MLModelRegistry | None]:
    """
    Explicitly approve and promote a candidate/approved model to production,
    archiving any prior production model for the same task.
    """
    target = await db.scalar(select(MLModelRegistry).where(MLModelRegistry.id == model_id))
    if target is None:
        return False, "Model registry entry not found.", None
    if target.status == "rejected":
        return False, "Rejected models cannot be promoted without retraining.", None
    if not approved_by.strip():
        return False, "An approver identity is required to promote a model.", None

    prior_prod = (
        await db.execute(
            select(MLModelRegistry).where(
                MLModelRegistry.task_name == target.task_name,
                MLModelRegistry.status == "production",
                MLModelRegistry.id != target.id,
            )
        )
    ).scalars().all()
    for prev in prior_prod:
        prev.status = "archived"

    target.status = "production"
    target.approved_by = approved_by.strip()[:120]
    target.approval_note = approval_note.strip()[:255] or "Validated and approved for serving."
    target.approved_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(target)
    return True, f"Promoted {target.model_name} ({target.version}) to production.", target
