"""Async SQLAlchemy 2.0 database engines: Primary OLTP, Read Replica routing, PgBouncer & Slow-Query logs."""

import logging
import time
from collections.abc import AsyncGenerator
from pathlib import Path
import shutil
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool, StaticPool

from app.config import get_settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """Base declarative class for all ORM models."""


_engine: AsyncEngine | None = None
_read_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None
_read_session_factory: async_sessionmaker[AsyncSession] | None = None
_slow_query_count: int = 0


def _attach_slow_query_monitor(engine: AsyncEngine) -> None:
    """Record SQL timing on sync_engine and warn on slow queries exceeding threshold."""

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _before_cursor_execute(conn, _cursor, _statement, _parameters, _context, _executemany):
        conn.info.setdefault("_query_start", []).append(time.perf_counter())

    @event.listens_for(engine.sync_engine, "after_cursor_execute")
    def _after_cursor_execute(conn, _cursor, statement, _parameters, _context, _executemany):
        global _slow_query_count
        starts = conn.info.get("_query_start")
        if not starts:
            return
        elapsed_ms = (time.perf_counter() - starts.pop()) * 1000.0
        threshold = get_settings().slow_query_threshold_ms
        if elapsed_ms >= threshold:
            _slow_query_count += 1
            logger.warning(
                "Slow SQL query detected (%.1fms >= %.1fms): %.160s",
                elapsed_ms,
                threshold,
                " ".join(statement.split()),
            )


def _attach_sqlite_pragmas(engine: AsyncEngine) -> None:
    """Configure SQLite WAL mode and busy_timeout for safe concurrent async workloads."""

    @event.listens_for(engine.sync_engine, "connect")
    def _on_sqlite_connect(dbapi_conn, _connection_record):
        cursor = dbapi_conn.cursor()
        try:
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA busy_timeout=5000")
        finally:
            cursor.close()


def _build_engine(database_url: str) -> AsyncEngine:
    """Create an async engine tuned for PostgreSQL/PgBouncer or concurrent WAL SQLite."""
    settings = get_settings()
    if database_url.startswith("sqlite"):
        is_mem = ":memory:" in database_url
        engine = create_async_engine(
            database_url,
            echo=False,
            poolclass=StaticPool if is_mem else NullPool,
            connect_args={"check_same_thread": False, "timeout": 30},
        )
        _attach_sqlite_pragmas(engine)
    else:
        connect_args: dict[str, object] = {
            "server_settings": {"statement_timeout": str(settings.db_statement_timeout_ms)},
        }
        if settings.use_pgbouncer:
            # PgBouncer transaction-pooling compatibility disables client-side prepared stmt cache
            connect_args["statement_cache_size"] = 0
            connect_args["prepared_statement_cache_size"] = 0
        engine = create_async_engine(
            database_url,
            echo=False,
            pool_pre_ping=True,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_timeout=10,
            pool_recycle=1800,
            connect_args=connect_args,
        )
    _attach_slow_query_monitor(engine)
    return engine


def get_engine() -> AsyncEngine:
    """Return or initialize the primary OLTP database engine."""
    global _engine
    if _engine is None:
        _engine = _build_engine(get_settings().database_url)
    return _engine


def get_read_engine() -> AsyncEngine:
    """Return optional read-replica engine (falls back cleanly to primary when unset)."""
    global _read_engine
    if _read_engine is not None:
        return _read_engine
    settings = get_settings()
    read_url = settings.database_read_url.strip()
    if not read_url or read_url == settings.database_url:
        return get_engine()
    _read_engine = _build_engine(read_url)
    return _read_engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return or initialize primary write/transactional async session factory."""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _session_factory


def get_read_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return read-replica async session factory for analytics & reporting queries."""
    global _read_session_factory
    engine = get_read_engine()
    if engine is get_engine():
        return get_session_factory()
    if _read_session_factory is None:
        _read_session_factory = async_sessionmaker(
            bind=engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _read_session_factory


def configure_database(database_url: str, read_database_url: str = "") -> None:
    """Reconfigure engines & session factories (used by Pytest & read-replica routing)."""
    global _engine, _read_engine, _session_factory, _read_session_factory
    _engine = _build_engine(database_url)
    _session_factory = async_sessionmaker(
        bind=_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    if read_database_url and read_database_url != database_url:
        _read_engine = _build_engine(read_database_url)
        _read_session_factory = async_sessionmaker(
            bind=_read_engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
    else:
        _read_engine = None
        _read_session_factory = None


def get_db_diagnostics() -> dict[str, object]:
    """Expose pool configuration and slow-query metrics for observability."""
    cfg = get_settings()
    return {
        "read_replica_configured": bool(cfg.database_read_url.strip()),
        "use_pgbouncer": cfg.use_pgbouncer,
        "pool_size": cfg.db_pool_size,
        "statement_timeout_ms": cfg.db_statement_timeout_ms,
        "slow_query_threshold_ms": cfg.slow_query_threshold_ms,
        "slow_queries_observed": _slow_query_count,
    }


async def init_db() -> None:
    """Create database tables if missing (backing up legacy dev SQLite DBs safely)."""
    from app.db import models  # noqa: F401 - ensures models register on Base.metadata

    db_url = get_settings().database_url
    engine = get_engine()

    if db_url.startswith(("sqlite:///", "sqlite+aiosqlite:///")) and ":memory:" not in db_url:
        db_file = Path(db_url.replace("sqlite+aiosqlite:///", "").replace("sqlite:///", ""))
        if db_file.exists():
            is_legacy = False
            async with engine.begin() as conn:
                has_tenants = await conn.execute(
                    text("SELECT name FROM sqlite_master WHERE type='table' AND name='tenants'")
                )
                if has_tenants.first() is None:
                    is_legacy = True
                else:
                    has_products = await conn.execute(
                        text("SELECT name FROM sqlite_master WHERE type='table' AND name='products'")
                    )
                    if has_products.first() is not None:
                        cols = await conn.execute(text("PRAGMA table_info('products')"))
                        if "tenant_id" not in {row[1] for row in cols.fetchall()}:
                            is_legacy = True
                    has_users = await conn.execute(
                        text("SELECT name FROM sqlite_master WHERE type='table' AND name='users'")
                    )
                    if has_users.first() is not None:
                        u_cols = await conn.execute(text("PRAGMA table_info('users')"))
                        if "mfa_enabled" not in {row[1] for row in u_cols.fetchall()}:
                            is_legacy = True
            if is_legacy:
                await close_db()
                backup_path = db_file.with_suffix(".legacy.db.bak")
                if not backup_path.exists():
                    shutil.copy2(db_file, backup_path)
                db_file.unlink()
                logger.warning(
                    "Migrated legacy dev DB to current enterprise schema (backup: %s)",
                    backup_path.name,
                )
                engine = get_engine()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        from app.db.migrations import apply_versioned_migrations

        await apply_versioned_migrations(conn, db_url.startswith("sqlite"))
    logger.info("Database schema initialized (%s)", db_url.split("@")[-1])


async def close_db() -> None:
    """Dispose primary and read-replica engines cleanly on shutdown."""
    global _engine, _read_engine, _session_factory, _read_session_factory
    if _read_engine is not None:
        await _read_engine.dispose()
        _read_engine = None
        _read_session_factory = None
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _session_factory = None


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding a primary OLTP async DB session."""
    factory = get_session_factory()
    async with factory() as session:
        yield session


async def get_read_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding a read-replica DB session for analytics/reports."""
    factory = get_read_session_factory()
    async with factory() as session:
        yield session
