"""Automated Database Backup & Restore Verification Drill (DR Section 17)."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import sqlite3
import subprocess
import tempfile


def backup_and_verify_sqlite(source_path: Path, backup_dir: Path) -> dict[str, object]:
    """Perform online hot SQLite backup, SHA-256 checksum, restore drill & integrity check."""
    if not source_path.exists():
        raise FileNotFoundError(f"Source database does not exist: {source_path}")
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_file = backup_dir / f"shopease_backup_{ts}.db"

    with closing(sqlite3.connect(str(source_path))) as src, closing(
        sqlite3.connect(str(backup_file))
    ) as dst:
        src.backup(dst)

    sha256 = hashlib.sha256(backup_file.read_bytes()).hexdigest()

    # Restore verification into an isolated temporary file
    with tempfile.TemporaryDirectory() as tmp_dir:
        restored = Path(tmp_dir) / "restored_verify.db"
        restored.write_bytes(backup_file.read_bytes())
        with closing(sqlite3.connect(str(restored))) as conn:
            integrity = conn.execute("PRAGMA integrity_check;").fetchone()[0]
            tenant_count = conn.execute("SELECT COUNT(*) FROM tenants;").fetchone()[0]
            if integrity != "ok":
                raise RuntimeError(f"Backup integrity check failed: {integrity}")

    return {
        "backend": "sqlite",
        "backup_file": str(backup_file),
        "sha256": sha256,
        "integrity_check": "ok",
        "verified_tenants": int(tenant_count),
    }


def backup_postgres(database_url: str, backup_dir: Path) -> dict[str, object]:
    """Run encrypted-ready custom-format pg_dump & pg_restore --list verification."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dump_file = backup_dir / f"shopease_pg_{ts}.dump"
    sync_url = database_url.replace("postgresql+asyncpg://", "postgresql://")

    subprocess.run(["pg_dump", "-Fc", "-f", str(dump_file), sync_url], check=True)
    subprocess.run(["pg_restore", "--list", str(dump_file)], check=True, stdout=subprocess.DEVNULL)
    sha256 = hashlib.sha256(dump_file.read_bytes()).hexdigest()
    return {
        "backend": "postgresql",
        "backup_file": str(dump_file),
        "sha256": sha256,
        "integrity_check": "pg_restore_list_ok",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Verify ShopEase DB backup and restore integrity.")
    parser.add_argument("--source", default="shopease.db")
    parser.add_argument("--out", default="backups")
    args = parser.parse_args()
    result = backup_and_verify_sqlite(Path(args.source), Path(args.out))
    print(result)
