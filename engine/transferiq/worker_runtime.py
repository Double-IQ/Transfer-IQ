"""Singleton worker-process lease and liveness helpers."""
from __future__ import annotations

import hashlib
import secrets
import time

from .database import connect


class WorkerAlreadyRunning(RuntimeError):
    pass


class WorkerLeaseLost(RuntimeError):
    pass


def acquire_worker(worker_id: str, *, path=None, ttl_seconds: int = 30) -> str:
    if not isinstance(worker_id, str) or not worker_id.strip() or len(worker_id) > 160:
        raise ValueError("Worker ID must contain 1 to 160 characters")
    if not isinstance(ttl_seconds, int) or isinstance(ttl_seconds, bool) or not 10 <= ttl_seconds <= 300:
        raise ValueError("Worker lease duration must be between 10 and 300 seconds")
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = int(time.time())
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute("SELECT expires_at FROM worker_process_lease WHERE singleton_id=1").fetchone()
        if current and current["expires_at"] > now:
            db.rollback()
            raise WorkerAlreadyRunning("A transfer worker already holds the process lease")
        db.execute(
            """INSERT INTO worker_process_lease
               (singleton_id,worker_id,token_hash,acquired_at,heartbeat_at,expires_at)
               VALUES(1,?,?,?,?,?)
               ON CONFLICT(singleton_id) DO UPDATE SET worker_id=excluded.worker_id,
                 token_hash=excluded.token_hash,acquired_at=excluded.acquired_at,
                 heartbeat_at=excluded.heartbeat_at,expires_at=excluded.expires_at""",
            (worker_id.strip(), digest, now, now, now + ttl_seconds),
        )
        db.commit()
        return token
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()


def heartbeat_worker(token: str, *, path=None, ttl_seconds: int = 30) -> None:
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = int(time.time())
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        result = db.execute(
            "UPDATE worker_process_lease SET heartbeat_at=?,expires_at=? "
            "WHERE singleton_id=1 AND token_hash=? AND expires_at>?",
            (now, now + ttl_seconds, digest, now),
        )
        if result.rowcount != 1:
            db.rollback()
            raise WorkerLeaseLost("Worker process lease was lost")
        db.commit()
    finally:
        db.close()


def release_worker(token: str, *, path=None) -> bool:
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    db = connect(path)
    try:
        result = db.execute("DELETE FROM worker_process_lease WHERE singleton_id=1 AND token_hash=?", (digest,))
        return result.rowcount == 1
    finally:
        db.close()


def worker_status(*, path=None) -> dict:
    now = int(time.time())
    db = connect(path)
    try:
        row = db.execute("SELECT worker_id,heartbeat_at,expires_at FROM worker_process_lease WHERE singleton_id=1").fetchone()
        if row is None or row["expires_at"] <= now:
            return {"state": "offline", "worker_id": None, "heartbeat_at": None}
        return {"state": "online", "worker_id": row["worker_id"], "heartbeat_at": row["heartbeat_at"]}
    finally:
        db.close()
