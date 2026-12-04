"""Fenced upload/download execution using local and remote staging.

SFTP uploads and local downloads have guarded finalisation paths. FTP/FTPS
uploads remain staged and fail closed until a server-specific atomic promotion
capability can be verified. Unresolved staging identities are retained for
owner inspection; they are never automatically promoted or deleted.
"""
from __future__ import annotations

import hashlib
import json
import time

from . import connections, filesystem, transfer_protocols, vault
from .database import connect
from .worker import LeaseError, heartbeat


class ExecutionError(RuntimeError):
    pass


def _token_hash(claim: dict) -> str:
    token = claim.get("lease_token")
    if not isinstance(token, str) or not token:
        raise LeaseError("Worker lease credentials are missing")
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def _fenced_row(db, claim: dict, now: int):
    lease = db.execute(
        """SELECT * FROM worker_leases WHERE lease_id=? AND token_hash=?
           AND released_at IS NULL AND revoked_at IS NULL AND expires_at>?""",
        (claim.get("lease_id"), _token_hash(claim), now),
    ).fetchone()
    if lease is None or lease["attempt_id"] != claim.get("attempt_id"):
        raise LeaseError("Worker lease is no longer valid")
    job = db.execute(
        "SELECT * FROM transfer_jobs WHERE job_id=? AND owner_id=?",
        (claim.get("job_id"), claim.get("owner_id")),
    ).fetchone()
    if job is None or job["current_attempt_id"] != claim.get("attempt_id"):
        raise LeaseError("Worker attempt has been superseded")
    return lease, job


def _phase(claim: dict, state: str, *, path=None) -> None:
    now = int(time.time())
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        _lease, job = _fenced_row(db, claim, now)
        if job["state"] not in {"VALIDATING", "CONNECTING", "TRANSFERRING", "VERIFYING", "FINALISING"}:
            raise LeaseError("Transfer job is no longer active")
        db.execute(
            """UPDATE transfer_jobs SET state=?,state_version=state_version+1,
               updated_at=MAX(updated_at,?) WHERE job_id=? AND current_attempt_id=?""",
            (state, now, claim["job_id"], claim["attempt_id"]),
        )
        db.execute(
            "UPDATE transfer_attempts SET state=? WHERE attempt_id=? AND ended_at IS NULL",
            (state, claim["attempt_id"]),
        )
        db.commit()
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()


def _save_stage_identity(claim: dict, staging_name: str, *, path=None) -> None:
    now = int(time.time())
    identity = {
        "root_id": claim["destination_root_id"],
        "destination_path": claim["destination_path"],
        "staging_name": staging_name,
    }
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        _fenced_row(db, claim, now)
        db.execute(
            "UPDATE transfer_attempts SET staging_identity_json=? WHERE attempt_id=? AND ended_at IS NULL",
            (json.dumps(identity, separators=(",", ":"), sort_keys=True), claim["attempt_id"]),
        )
        db.commit()
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()


def _progress(claim: dict, count: int, *, path=None) -> None:
    now = int(time.time())
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        _fenced_row(db, claim, now)
        db.execute(
            """UPDATE transfer_attempts SET bytes_read=MAX(bytes_read,?),
               bytes_written=MAX(bytes_written,?),bytes_confirmed=MAX(bytes_confirmed,?)
               WHERE attempt_id=? AND ended_at IS NULL""",
            (count, count, count, claim["attempt_id"]),
        )
        db.commit()
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()


def _finish(claim: dict, state: str, *, reason: str | None = None,
            failure_code: str | None = None, bytes_count: int = 0,
            finalisation: dict | None = None, path=None) -> None:
    now = int(time.time())
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        lease, job = _fenced_row(db, claim, now)
        if state not in {"COMPLETED", "NEEDS_ATTENTION"}:
            raise ValueError("Invalid terminal state")
        db.execute(
            """UPDATE transfer_attempts SET state=?,ended_at=?,bytes_confirmed=?,
               bytes_read=MAX(bytes_read,?),bytes_written=MAX(bytes_written,?),
               failure_code=?,failure_detail_redacted=?,finalisation_json=?
               WHERE attempt_id=? AND ended_at IS NULL""",
            (state, max(now, claim.get("started_at", now)), bytes_count, bytes_count,
             bytes_count, failure_code, reason,
             json.dumps(finalisation, separators=(",", ":"), sort_keys=True) if finalisation else None,
             claim["attempt_id"]),
        )
        db.execute(
            """UPDATE transfer_jobs SET state=?,state_reason=?,completed_at=?,
               state_version=state_version+1,updated_at=MAX(updated_at,?)
               WHERE job_id=? AND current_attempt_id=?""",
            (state, reason, now if state == "COMPLETED" else None, now,
             claim["job_id"], claim["attempt_id"]),
        )
        db.execute(
            """UPDATE worker_leases SET released_at=?,release_reason=?
               WHERE lease_id=? AND released_at IS NULL AND revoked_at IS NULL""",
            (now, "completed" if state == "COMPLETED" else "needs_attention", lease["lease_id"]),
        )
        db.commit()
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()


def execute_download(claim: dict, *, path=None, allow_private: bool = False) -> dict:
    """Execute one remote-to-local download under a live worker lease.

    Partial data remains in an engine-named staging file and is recorded on the
    attempt for later reconciliation. It is never exposed as the final file.
    """
    if claim.get("direction") != "download" or claim.get("source_kind") != "remote" or claim.get("destination_kind") != "local":
        raise ValueError("This executor currently supports downloads only")
    staging_name = None
    stream = None
    try:
        if claim.get("verification_mode", "size") == "checksum":
            raise ExecutionError("Checksum verification is not yet supported by the remote protocol adapters")
        heartbeat(claim["lease_id"], claim["lease_token"], path=path)
        db = connect(path)
        try:
            row = db.execute(
                """SELECT credential_ref FROM connection_profiles
                   WHERE owner_id=? AND connection_id=? AND deleted_at IS NULL""",
                (claim["owner_id"], claim["source_connection_id"]),
            ).fetchone()
        finally:
            db.close()
        if row is None or not row["credential_ref"]:
            raise ExecutionError("Connection credential is unavailable")
        profile = connections.get_connection(
            claim["owner_id"], claim["source_connection_id"], path=path
        )
        credential = vault.get_credential(
            claim["owner_id"], claim["source_connection_id"], row["credential_ref"]
        )
        _phase(claim, "CONNECTING", path=path)
        staging_name, stream = filesystem.create_staging_file(
            claim["owner_id"], claim["destination_root_id"],
            claim["destination_path"], path=path,
        )
        _save_stage_identity(claim, staging_name, path=path)
        _phase(claim, "TRANSFERRING", path=path)
        last_heartbeat = time.monotonic()

        def on_progress(count: int):
            nonlocal last_heartbeat
            _progress(claim, count, path=path)
            if time.monotonic() - last_heartbeat >= 15:
                heartbeat(claim["lease_id"], claim["lease_token"], path=path)
                last_heartbeat = time.monotonic()

        transferred = transfer_protocols.transfer_remote_file(
            profile, credential, stream, claim["source_path"], "download",
            progress=on_progress, allow_private=allow_private,
        )
        stream.flush()
        import os
        os.fsync(stream.fileno())
        staged_size = os.fstat(stream.fileno()).st_size
        stream.close()
        stream = None
        if claim.get("verification_mode", "size") == "size" and transferred != staged_size:
            raise ExecutionError("Downloaded byte count did not match staged file size")
        _phase(claim, "VERIFYING", path=path)
        _phase(claim, "FINALISING", path=path)
        finalised = filesystem.finalise_staging_file(
            claim["owner_id"], claim["destination_root_id"],
            claim["destination_path"], staging_name,
            claim["conflict_policy"], path=path,
        )
        _finish(
            claim, "COMPLETED", bytes_count=transferred,
            finalisation=finalised, path=path,
        )
        return {"job_id": claim["job_id"], "state": "COMPLETED",
                "bytes_transferred": transferred, "finalisation": finalised}
    except Exception as exc:
        if stream is not None:
            try:
                stream.flush()
                stream.close()
            except Exception:
                pass
        reason = str(exc) if isinstance(exc, (ExecutionError, filesystem.LocalConflictError)) else "Transfer failed; partial staging data was retained for reconciliation"
        code = "LOCAL_CONFLICT" if isinstance(exc, filesystem.LocalConflictError) else (
            "EXECUTION_FAILED" if isinstance(exc, ExecutionError) else "REMOTE_OR_LOCAL_IO_FAILED"
        )
        try:
            _finish(claim, "NEEDS_ATTENTION", reason=reason, failure_code=code, path=path)
        except Exception:
            pass
        return {"job_id": claim.get("job_id"), "state": "NEEDS_ATTENTION",
                "reason": reason, "staging_name": staging_name}


def _save_remote_stage_identity(claim: dict, staging_path: str, *, path=None) -> None:
    now = int(time.time())
    identity = {
        "kind": "remote_upload",
        "connection_id": claim["destination_connection_id"],
        "destination_path": claim["destination_path"],
        "staging_path": staging_path,
    }
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        _fenced_row(db, claim, now)
        db.execute(
            "UPDATE transfer_attempts SET staging_identity_json=? WHERE attempt_id=? AND ended_at IS NULL",
            (json.dumps(identity, separators=(",", ":"), sort_keys=True), claim["attempt_id"]),
        )
        db.commit()
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()


def execute_upload(claim: dict, *, path=None, allow_private: bool = False) -> dict:
    """Execute a local-to-remote upload through a unique remote staging file.

    SFTP supports safe conflict-aware promotion where server capabilities allow.
    FTP/FTPS currently stage bytes but fail closed before destination promotion;
    the staging identity is retained for manual or future automated recovery.
    """
    if claim.get("direction") != "upload" or claim.get("source_kind") != "local" or claim.get("destination_kind") != "remote":
        raise ValueError("This executor currently supports uploads only")
    stream = None
    transferred = 0
    finalisation = None
    try:
        if claim.get("verification_mode", "size") == "checksum":
            raise ExecutionError("Checksum verification is not yet supported by the remote protocol adapters")
        heartbeat(claim["lease_id"], claim["lease_token"], path=path)
        db = connect(path)
        try:
            row = db.execute(
                """SELECT credential_ref FROM connection_profiles
                   WHERE owner_id=? AND connection_id=? AND deleted_at IS NULL""",
                (claim["owner_id"], claim["destination_connection_id"]),
            ).fetchone()
        finally:
            db.close()
        if row is None or not row["credential_ref"]:
            raise ExecutionError("Connection credential is unavailable")
        profile = connections.get_connection(
            claim["owner_id"], claim["destination_connection_id"], path=path
        )
        credential = vault.get_credential(
            claim["owner_id"], claim["destination_connection_id"], row["credential_ref"]
        )
        _phase(claim, "CONNECTING", path=path)
        stream = filesystem.open_local_file(
            claim["owner_id"], claim["source_root_id"], claim["source_path"],
            access="read", path=path,
        )
        import os
        before = os.fstat(stream.fileno())
        _phase(claim, "TRANSFERRING", path=path)
        last_heartbeat = time.monotonic()

        def on_progress(count: int):
            nonlocal last_heartbeat, transferred
            transferred = count
            _progress(claim, count, path=path)
            if time.monotonic() - last_heartbeat >= 15:
                heartbeat(claim["lease_id"], claim["lease_token"], path=path)
                last_heartbeat = time.monotonic()

        def on_stage(staging_path: str):
            _save_remote_stage_identity(claim, staging_path, path=path)

        def on_finalisation(result: dict):
            nonlocal finalisation
            finalisation = result

        transferred = transfer_protocols.transfer_remote_file(
            profile, credential, stream, claim["destination_path"], "upload",
            progress=on_progress, allow_private=allow_private,
            conflict_policy=claim["conflict_policy"],
            staging_callback=on_stage,
            finalisation_callback=on_finalisation,
        )
        after = os.fstat(stream.fileno())
        stream.close()
        stream = None
        if (before.st_size, before.st_mtime_ns, before.st_ino) != (
            after.st_size, after.st_mtime_ns, after.st_ino
        ):
            raise ExecutionError("Local source changed during upload; remote staging was retained")
        if transferred != before.st_size:
            raise ExecutionError("Uploaded byte count did not match local source size")
        _phase(claim, "VERIFYING", path=path)
        _phase(claim, "FINALISING", path=path)
        _finish(
            claim, "COMPLETED", bytes_count=transferred,
            finalisation=finalisation, path=path,
        )
        return {"job_id": claim["job_id"], "state": "COMPLETED",
                "bytes_transferred": transferred, "finalisation": finalisation}
    except Exception as exc:
        if stream is not None:
            try:
                stream.close()
            except Exception:
                pass
        reason = str(exc) if isinstance(exc, (ExecutionError, transfer_protocols.RemoteConflictError,
                                               transfer_protocols.RemoteAtomicityUnsupported)) else (
            "Upload failed; remote staging data was retained for reconciliation"
        )
        code = "REMOTE_CONFLICT" if isinstance(exc, transfer_protocols.RemoteConflictError) else (
            "REMOTE_ATOMICITY_UNSUPPORTED" if isinstance(exc, transfer_protocols.RemoteAtomicityUnsupported) else (
                "EXECUTION_FAILED" if isinstance(exc, ExecutionError) else "REMOTE_OR_LOCAL_IO_FAILED"
            )
        )
        try:
            _finish(claim, "NEEDS_ATTENTION", reason=reason, failure_code=code,
                    bytes_count=transferred, path=path)
        except Exception:
            pass
        return {"job_id": claim.get("job_id"), "state": "NEEDS_ATTENTION",
                "reason": reason}
