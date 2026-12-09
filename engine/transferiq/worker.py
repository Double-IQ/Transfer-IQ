"""Durable, fenced worker leases for queued transfer jobs.

This module only claims and records work. It deliberately does not perform I/O;
filesystem-root resolution and the execution/recovery policy remain separate.
"""
from __future__ import annotations

import hashlib
import re
import secrets
import time
import uuid

from .database import connect


class LeaseError(RuntimeError):
    pass


def _worker_id(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", value):
        raise ValueError("Invalid worker identity")
    return value


def claim_next_job(worker_id: str, *, lease_seconds: int = 60, direction: str | None = None,
                   path=None, now: int | None = None) -> dict | None:
    """Atomically claim the oldest queued/retryable job and create its attempt.

    The plaintext lease token is returned once to the worker. Only its SHA-256
    digest is persisted; every subsequent mutation must present the token.
    """
    worker_id = _worker_id(worker_id)
    if not isinstance(lease_seconds, int) or isinstance(lease_seconds, bool) or not 15 <= lease_seconds <= 300:
        raise ValueError("Lease duration must be between 15 and 300 seconds")
    if direction not in {None, "upload", "download"}:
        raise ValueError("Worker direction must be upload or download")
    current = int(time.time()) if now is None else now
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            """SELECT j.* FROM transfer_jobs j
               WHERE j.deleted_at IS NULL AND j.state IN ('QUEUED','RETRY_WAIT')
                 AND (? IS NULL OR j.direction=?)
                 AND NOT EXISTS (
                   SELECT 1 FROM worker_leases l
                   WHERE l.job_id=j.job_id AND l.released_at IS NULL AND l.revoked_at IS NULL
                 )
               ORDER BY j.created_at, j.job_id LIMIT 1""",
            (direction, direction),
        ).fetchone()
        if row is None:
            db.commit()
            return None
        previous = db.execute(
            "SELECT COALESCE(MAX(attempt_number),0) AS n FROM transfer_attempts WHERE job_id=?",
            (row["job_id"],),
        ).fetchone()["n"]
        attempt_number = previous + 1
        attempt_id = str(uuid.uuid4())
        lease_id = str(uuid.uuid4())
        token = secrets.token_urlsafe(32)
        generation = db.execute(
            "SELECT COALESCE(MAX(generation),0)+1 AS n FROM worker_leases WHERE job_id=?",
            (row["job_id"],),
        ).fetchone()["n"]
        db.execute(
            """INSERT INTO transfer_attempts
               (attempt_id,job_id,attempt_number,state,started_at,created_at)
               VALUES(?,?,?,'VALIDATING',?,?)""",
            (attempt_id, row["job_id"], attempt_number, current, current),
        )
        db.execute(
            """INSERT INTO worker_leases
               (lease_id,job_id,attempt_id,worker_id,generation,token_hash,issued_at,
                expires_at,last_heartbeat_at)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (lease_id, row["job_id"], attempt_id, worker_id, generation,
             hashlib.sha256(token.encode("ascii")).hexdigest(), current,
             current + lease_seconds, current),
        )
        db.execute(
            """UPDATE transfer_jobs SET state='VALIDATING',state_reason=NULL,
               state_version=state_version+1,current_attempt_id=?,updated_at=?
               WHERE job_id=? AND state IN ('QUEUED','RETRY_WAIT')""",
            (attempt_id, current, row["job_id"]),
        )
        claimed = db.execute("SELECT * FROM transfer_jobs WHERE job_id=?", (row["job_id"],)).fetchone()
        db.commit()
        return {
            "job_id": claimed["job_id"], "owner_id": claimed["owner_id"],
            "direction": claimed["direction"], "operation": claimed["operation"],
            "conflict_policy": claimed["conflict_policy"],
            "verification_mode": claimed["verification_policy"],
            "started_at": current,
            "source_kind": claimed["source_kind"], "source_root_id": claimed["source_root_id"],
            "source_connection_id": claimed["source_connection_id"],
            "source_path": claimed["source_relative_path"],
            "destination_kind": claimed["destination_kind"],
            "destination_root_id": claimed["destination_root_id"],
            "destination_connection_id": claimed["destination_connection_id"],
            "destination_path": claimed["destination_relative_path"],
            "attempt_id": attempt_id, "attempt_number": attempt_number,
            "lease_id": lease_id, "lease_generation": generation,
            "lease_token": token, "lease_expires_at": current + lease_seconds,
            "state_version": claimed["state_version"],
        }
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()


def heartbeat(lease_id: str, lease_token: str, *, lease_seconds: int = 60,
              path=None, now: int | None = None) -> int:
    """Extend a live lease; stale or expired workers are fenced out."""
    if not isinstance(lease_id, str) or not isinstance(lease_token, str) or not lease_token:
        raise ValueError("Invalid lease credentials")
    if not isinstance(lease_seconds, int) or isinstance(lease_seconds, bool) or not 15 <= lease_seconds <= 300:
        raise ValueError("Lease duration must be between 15 and 300 seconds")
    current = int(time.time()) if now is None else now
    token_hash = hashlib.sha256(lease_token.encode("ascii", errors="ignore")).hexdigest()
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            """SELECT * FROM worker_leases WHERE lease_id=? AND token_hash=?
               AND released_at IS NULL AND revoked_at IS NULL""",
            (lease_id, token_hash),
        ).fetchone()
        if row is None or row["expires_at"] <= current:
            raise LeaseError("Worker lease is no longer valid")
        job = db.execute(
            "SELECT state,current_attempt_id FROM transfer_jobs WHERE job_id=?", (row["job_id"],)
        ).fetchone()
        if (job is None or job["current_attempt_id"] != row["attempt_id"]
                or job["state"] not in {"VALIDATING", "CONNECTING", "TRANSFERRING", "VERIFYING", "FINALISING"}):
            raise LeaseError("Worker lease has been superseded or stopped")
        expiry = current + lease_seconds
        db.execute(
            "UPDATE worker_leases SET expires_at=?,last_heartbeat_at=? WHERE lease_id=?",
            (expiry, current, lease_id),
        )
        db.commit()
        return expiry
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()


def revoke_expired_leases(*, path=None, now: int | None = None) -> int:
    """Fence expired workers and park their jobs for explicit reconciliation.

    A process restart must not assume remote or local I/O stopped at a safe
    boundary. Such jobs become NEEDS_ATTENTION rather than being replayed.
    """
    current = int(time.time()) if now is None else now
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        expired = db.execute(
            """SELECT l.lease_id,l.job_id,l.attempt_id FROM worker_leases l
               WHERE l.released_at IS NULL AND l.revoked_at IS NULL AND l.expires_at<=?""",
            (current,),
        ).fetchall()
        for lease in expired:
            db.execute(
                """UPDATE worker_leases SET revoked_at=?,release_reason='lease_expired'
                   WHERE lease_id=? AND revoked_at IS NULL AND released_at IS NULL""",
                (current, lease["lease_id"]),
            )
            db.execute(
                """UPDATE transfer_attempts SET state='NEEDS_ATTENTION',ended_at=?,
                   failure_code='WORKER_LEASE_EXPIRED'
                   WHERE attempt_id=? AND ended_at IS NULL""",
                (current, lease["attempt_id"]),
            )
            db.execute(
                """UPDATE transfer_jobs SET state='NEEDS_ATTENTION',
                   state_reason='Worker lease expired; reconcile partial I/O before retry',
                   state_version=state_version+1,updated_at=?
                   WHERE job_id=? AND current_attempt_id=? AND state NOT IN
                   ('COMPLETED','CANCELLED','FAILED','NEEDS_ATTENTION')""",
                (current, lease["job_id"], lease["attempt_id"]),
            )
        db.commit()
        return len(expired)
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()
