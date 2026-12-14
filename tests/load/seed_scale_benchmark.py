"""Seed 10,000 synthetic benchmark users/customers across tenants on an isolated SQLite DB.

Important:
- Never touches production/dev `shopease.db` unless explicitly passed via `--db-path`.
- Uses one precomputed Argon2id password hash (`BenchPass123!`) across synthetic
  rows so 10,000 accounts seed in seconds on an 8GB RAM laptop without 200+ seconds
  of sequential Argon2 hashing.
"""

from __future__ import annotations

import argparse
import contextlib
import sqlite3
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import create_engine  # noqa: E402
from app.db.models import Base  # noqa: E402
from app.services.auth_service import hash_password  # noqa: E402


def _init_schema_sync(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    engine = create_engine(f"sqlite:///{db_path.as_posix()}", future=True)
    try:
        Base.metadata.create_all(engine)
    finally:
        engine.dispose()


def seed_benchmark_db(db_path: Path, num_tenants: int = 100, num_users: int = 10000) -> dict:
    """Create schema cleanly and bulk-insert synthetic benchmark tenants, users, customers & orders."""
    t0 = time.perf_counter()
    _init_schema_sync(db_path)

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    prehashed = hash_password("BenchPass123!")

    tenant_rows = []
    tenant_ids: list[str] = []
    for t_idx in range(num_tenants):
        tid = f"bench-tenant-{t_idx:04d}"
        tenant_ids.append(tid)
        tenant_rows.append((tid, f"Benchmark Store {t_idx}", f"bench-store-{t_idx}", "enterprise", "active", now_iso))

    user_rows = []
    member_rows = []
    customer_rows = []
    order_rows = []

    for i in range(num_users):
        tid = tenant_ids[i % num_tenants]
        uid = str(uuid.uuid4())
        row_id = i + 1
        role = "business_owner" if i < num_tenants else "support_agent"

        user_rows.append(
            (
                uid,
                f"bench_user_{i:05d}",
                f"bench{i:05d}@example.test",
                f"Benchmark User {i}",
                prehashed,
                role,
                1,
                1,
                0,
                "",
                0,
                None,
                "local",
                "",
                now_iso,
            )
        )
        member_rows.append((row_id, tid, uid, role, 1, now_iso))
        customer_rows.append(
            (
                row_id,
                tid,
                f"EXT-{i:05d}",
                f"Customer {i}",
                f"+919900{i:06d}",
                f"cust{i:05d}@example.test",
                "en",
                0,
                "",
                now_iso,
            )
        )
        order_rows.append(
            (
                row_id,
                tid,
                f"ORD-B-{100000 + i}",
                row_id,
                "in_transit",
                "paid",
                1499.0 + (i % 500),
                "Benchmark Electronics Item x1",
                "2026-12-20",
                "10:00-14:00",
                "Sector 62 Noida",
                None,
                now_iso,
            )
        )

    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.executemany(
            "INSERT INTO tenants (id, name, slug, plan, status, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            tenant_rows,
        )
        conn.executemany(
            """INSERT INTO users (
                id, username, email, full_name, hashed_password, role, is_active,
                email_verified, mfa_enabled, mfa_secret, failed_login_attempts,
                locked_until, oauth_provider, oauth_subject, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            user_rows,
        )
        conn.executemany(
            "INSERT INTO tenant_members (id, tenant_id, user_id, role, is_available, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            member_rows,
        )
        conn.executemany(
            """INSERT INTO customers (
                id, tenant_id, external_customer_id, name, phone, email,
                preferred_language, marketing_opt_out, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            customer_rows,
        )
        conn.executemany(
            """INSERT INTO orders (
                id, tenant_id, order_number, customer_id, status, payment_status,
                total_amount, items_summary, delivery_date, delivery_slot,
                shipping_address, delivered_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            order_rows,
        )
        conn.commit()

    elapsed_s = round(time.perf_counter() - t0, 3)
    return {
        "db_path": str(db_path),
        "tenants_seeded": len(tenant_rows),
        "users_seeded": len(user_rows),
        "customers_seeded": len(customer_rows),
        "orders_seeded": len(order_rows),
        "elapsed_seconds": elapsed_s,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed 10k synthetic benchmark records cleanly.")
    parser.add_argument("--db-path", default=str(ROOT / ".tmp" / "benchmark_scale.db"))
    parser.add_argument("--tenants", type=int, default=100)
    parser.add_argument("--users", type=int, default=10000)
    args = parser.parse_args()
    summary = seed_benchmark_db(Path(args.db_path), num_tenants=args.tenants, num_users=args.users)
    print(summary)


if __name__ == "__main__":
    main()
