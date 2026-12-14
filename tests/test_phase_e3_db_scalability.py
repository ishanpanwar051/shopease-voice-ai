"""Phase E3 Tests: Read Replica Routing, Slow-Query Detection, Composite Indexes & Backup/Restore Drill."""

from pathlib import Path
import sqlite3
import pytest
from sqlalchemy import text

from app.config import get_settings
from app.db.database import (
    Base,
    configure_database,
    get_db_diagnostics,
    get_engine,
    get_read_db,
    get_read_engine,
)
from scripts.backup_and_verify import backup_and_verify_sqlite


def test_e3_composite_indexes_and_pgbouncer_config_exist():
    """Verify high-volume tables declare tenant-aware composite indexes & PgBouncer/SQL DDL exist."""
    all_indexes = {
        idx.name
        for table in Base.metadata.tables.values()
        for idx in table.indexes
    }
    expected = {
        "ix_orders_tenant_status_created",
        "ix_calls_tenant_started",
        "ix_transcripts_tenant_call_created",
        "ix_tickets_tenant_status_priority",
        "ix_notifications_tenant_created",
        "ix_audit_logs_tenant_created",
        "ix_usage_tenant_period_metric",
    }
    assert expected.issubset(all_indexes)
    assert Path("infra/db/pgbouncer.ini").exists()
    assert Path("infra/db/postgres_partitioning.sql").exists()


@pytest.mark.asyncio
async def test_e3_read_replica_routing_slow_query_monitor_and_backup_drill(tmp_path):
    """Test separate read-replica engine routing, slow-query threshold tracking, and backup restore."""
    primary_file = tmp_path / "primary.db"
    replica_file = tmp_path / "replica.db"
    configure_database(f"sqlite+aiosqlite:///{primary_file}", f"sqlite+aiosqlite:///{replica_file}")

    assert get_engine() is not get_read_engine()
    async with get_engine().begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with get_read_engine().begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Seed tenant directly on primary
    c = sqlite3.connect(str(primary_file))
    try:
        c.execute(
            "INSERT INTO tenants (id, name, slug, plan, status, created_at) VALUES ('t1', 'Backup Corp', 'backup-corp', 'starter', 'active', '2026-12-14')"
        )
        c.commit()
    finally:
        c.close()

    # Run hot backup + isolated restore check
    res = backup_and_verify_sqlite(primary_file, tmp_path / "backups")
    assert res["integrity_check"] == "ok"
    assert res["verified_tenants"] == 1
    assert len(str(res["sha256"])) == 64

    # Test slow-query detector with 0ms threshold
    settings = get_settings()
    orig_thresh = settings.slow_query_threshold_ms
    settings.slow_query_threshold_ms = 0.0
    try:
        before = int(get_db_diagnostics()["slow_queries_observed"])
        async for sess in get_read_db():
            await sess.execute(text("SELECT 1"))
            break
        after = int(get_db_diagnostics()["slow_queries_observed"])
        assert after > before
    finally:
        settings.slow_query_threshold_ms = orig_thresh
