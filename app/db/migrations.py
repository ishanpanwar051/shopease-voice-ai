"""Zero-dependency idempotent SQL migration runner for SQLite and PostgreSQL."""

from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

logger = logging.getLogger("shopease.migrations")

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "infra" / "db" / "migrations"


async def _ensure_migrations_table(conn: AsyncConnection) -> None:
    await conn.execute(
        text(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version VARCHAR(120) PRIMARY KEY, "
            "applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
        )
    )


async def _add_column_if_missing(
    conn: AsyncConnection,
    is_sqlite: bool,
    table: str,
    column: str,
    col_def: str,
) -> None:
    if is_sqlite:
        cols = await conn.execute(text(f"PRAGMA table_info('{table}')"))
        existing = {row[1] for row in cols.fetchall()}
        if column not in existing:
            await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}"))
    else:
        await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {col_def}"))


async def apply_versioned_migrations(conn: AsyncConnection, is_sqlite: bool) -> list[str]:
    """Track and apply ordered versioned schema migrations cleanly across SQLite and PostgreSQL."""
    await _ensure_migrations_table(conn)
    rows = await conn.execute(text("SELECT version FROM schema_migrations"))
    applied = {str(r[0]) for r in rows.fetchall()}
    newly_applied: list[str] = []

    if "001_tenant_did_and_composite_indexes" not in applied:
        await _add_column_if_missing(
            conn,
            is_sqlite,
            "agent_configurations",
            "inbound_phone_number",
            "VARCHAR(32) DEFAULT ''",
        )
        await conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_calls_tenant_started "
                "ON calls (tenant_id, started_at)"
            )
        )
        await conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_calls_tenant_status "
                "ON calls (tenant_id, status)"
            )
        )
        await conn.execute(
            text(
                "INSERT INTO schema_migrations (version) VALUES (:v)"
            ),
            {"v": "001_tenant_did_and_composite_indexes"},
        )
        newly_applied.append("001_tenant_did_and_composite_indexes")

    if "002_phase4_ai_latency_cost_metering" not in applied:
        await _add_column_if_missing(conn, is_sqlite, "calls", "ai_turns", "INTEGER DEFAULT 0")
        await _add_column_if_missing(conn, is_sqlite, "calls", "avg_latency_ms", "FLOAT DEFAULT 0.0")
        await _add_column_if_missing(conn, is_sqlite, "calls", "estimated_cost_usd", "FLOAT DEFAULT 0.0")
        await _add_column_if_missing(conn, is_sqlite, "call_transcripts", "latency_ms", "FLOAT DEFAULT 0.0")
        await conn.execute(
            text("INSERT INTO schema_migrations (version) VALUES (:v)"),
            {"v": "002_phase4_ai_latency_cost_metering"},
        )
        newly_applied.append("002_phase4_ai_latency_cost_metering")

    if "003_customer_intelligence_ml_tables" not in applied:
        # Tables are created idempotently by Base.metadata.create_all; track migration version.
        await conn.execute(
            text("INSERT INTO schema_migrations (version) VALUES (:v)"),
            {"v": "003_customer_intelligence_ml_tables"},
        )
        newly_applied.append("003_customer_intelligence_ml_tables")

    if newly_applied:
        logger.info("Applied schema migrations: %s", ", ".join(newly_applied))
    return newly_applied
