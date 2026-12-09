"""SQLite persistence primitives for the TransferIQ engine."""
from __future__ import annotations

import hashlib
import os
import sqlite3
import sys
import time
from pathlib import Path

# Keep migrations inside the engine deployment root. Enzonic deploys the engine/\n# directory as its project root, so repository-level files are not packaged.\nMIGRATIONS = Path(__file__).resolve().parents[1] / "database" / "migrations"
ENGINE_VERSION = "0.1.0"


def database_path() -> Path:
    configured = os.environ.get("TRANSFERIQ_DATA_DIR")
    base = Path(configured).expanduser() if configured else Path.home() / ".local" / "share" / "transferiq"
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = base / "transferiq.sqlite3"
    if not path.exists():
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return path


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    target = Path(path) if path is not None else database_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(target, timeout=10, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 10000")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


def apply_migrations(path: str | Path | None = None) -> list[int]:
    """Apply ordered SQL migrations once; reject changed historical migrations."""
    db = connect(path)
    applied: list[int] = []
    try:
        for migration in sorted(MIGRATIONS.glob("[0-9][0-9][0-9][0-9]_*.sql")):
            version = int(migration.name.split("_", 1)[0])
            source = migration.read_bytes()
            checksum = hashlib.sha256(source).hexdigest()
            has_migration_table = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
            ).fetchone()
            existing = db.execute(
                "SELECT name, checksum FROM schema_migrations WHERE version = ?", (version,)
            ).fetchone() if has_migration_table else None
            if existing:
                if existing["name"] != migration.name or existing["checksum"] != checksum:
                    raise RuntimeError(f"Applied migration {version} has changed; refusing startup")
                continue
            script = source.decode("utf-8")
            try:
                db.executescript("BEGIN IMMEDIATE;\n" + script)
                db.execute(
                    "INSERT INTO schema_migrations(version,name,checksum,applied_at,engine_version) VALUES(?,?,?,?,?)",
                    (version, migration.name, checksum, int(time.time()), ENGINE_VERSION),
                )
                db.commit()
                applied.append(version)
            except Exception:
                db.rollback()
                raise
        return applied
    finally:
        db.close()
