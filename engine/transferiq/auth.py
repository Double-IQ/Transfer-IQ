"""Owner setup, password verification and opaque database-backed sessions."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from .database import connect

_password_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
_SETUP_TTL = 300
_IDLE_TTL = 1800
_ABSOLUTE_TTL = 43200


class SetupUnavailable(RuntimeError):
    pass


class AuthenticationFailed(RuntimeError):
    pass


class AuthenticationRateLimited(AuthenticationFailed):
    def __init__(self, retry_after: int):
        super().__init__("Too many login attempts; try again later")
        self.retry_after = max(1, int(retry_after))


class SessionInvalid(RuntimeError):
    pass


def _iso(timestamp: int) -> str:
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _proof_hash(proof: str) -> str:
    return hashlib.sha256(proof.encode("ascii")).hexdigest()


def issue_setup_proof(*, path=None, now: int | None = None) -> str:
    """Issue a one-time 256-bit proof for a trusted provisioning channel."""
    current = int(time.time()) if now is None else now
    proof = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii").rstrip("=")
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM owners LIMIT 1").fetchone():
            raise SetupUnavailable("Owner setup is permanently disabled")
        db.execute(
            "INSERT OR REPLACE INTO engine_metadata(key,value,updated_at) VALUES('setup_proof_hash',?,?)",
            (_proof_hash(proof), current),
        )
        db.execute(
            "INSERT OR REPLACE INTO engine_metadata(key,value,updated_at) VALUES('setup_proof_expires_at',?,?)",
            (str(current + _SETUP_TTL), current),
        )
        db.commit()
        return proof
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()


def _owner_summary(db, owner_id: str) -> dict[str, Any]:
    row = db.execute("SELECT version FROM owners WHERE owner_id=?", (owner_id,)).fetchone()
    setting = db.execute(
        "SELECT value_json FROM owner_settings WHERE owner_id=? AND setting_key='display_name'",
        (owner_id,),
    ).fetchone()
    display_name = json.loads(setting["value_json"]) if setting else "TransferIQ Owner"
    return {"display_name": display_name, "version": row["version"]}


def _new_session(db, owner_id: str, *, now: int) -> tuple[str, dict[str, Any]]:
    token = secrets.token_urlsafe(32)
    session_id = str(uuid.uuid4())
    idle_expiry = now + _IDLE_TTL
    absolute_expiry = now + _ABSOLUTE_TTL
    db.execute(
        """INSERT INTO sessions
        (session_id,owner_id,token_hash,created_at,last_seen_at,idle_expires_at,absolute_expires_at)
        VALUES(?,?,?,?,?,?,?)""",
        (session_id, owner_id, hashlib.sha256(token.encode("ascii")).hexdigest(),
         now, now, idle_expiry, absolute_expiry),
    )
    return token, {
        "created_at": _iso(now),
        "idle_expires_at": _iso(idle_expiry),
        "absolute_expires_at": _iso(absolute_expiry),
        "reauthentication_required": False,
    }


def _response(db, owner_id: str, session: dict[str, Any]) -> dict[str, Any]:
    return {"data": {"owner": _owner_summary(db, owner_id), "session": session},
            "meta": {"request_id": str(uuid.uuid4())}}


def setup_owner(setup_proof: str, password: str, display_name: str = "TransferIQ Owner",
                *, path=None, now: int | None = None) -> tuple[str, dict[str, Any]]:
    current = int(time.time()) if now is None else now
    if not isinstance(password, str) or not 12 <= len(password) <= 256:
        raise ValueError("Password must contain between 12 and 256 characters")
    if not isinstance(display_name, str) or len(display_name) > 80:
        raise ValueError("Invalid display name")
    try:
        supplied_hash = _proof_hash(setup_proof)
    except (AttributeError, UnicodeEncodeError) as exc:
        raise AuthenticationFailed("Invalid setup proof") from exc
    password_hash = _password_hasher.hash(password)
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM owners LIMIT 1").fetchone():
            raise SetupUnavailable("Owner setup is permanently disabled")
        stored = db.execute(
            "SELECT value FROM engine_metadata WHERE key='setup_proof_hash'"
        ).fetchone()
        expiry = db.execute(
            "SELECT value FROM engine_metadata WHERE key='setup_proof_expires_at'"
        ).fetchone()
        if not stored or not expiry or current > int(expiry["value"]):
            raise AuthenticationFailed("Setup proof is invalid or expired")
        if not hmac.compare_digest(stored["value"], supplied_hash):
            raise AuthenticationFailed("Setup proof is invalid or expired")
        owner_id = str(uuid.uuid4())
        db.execute(
            "INSERT INTO owners(owner_id,password_hash,created_at,updated_at) VALUES(?,?,?,?)",
            (owner_id, password_hash, current, current),
        )
        db.execute(
            "INSERT INTO owner_settings(owner_id,setting_key,value_json,updated_at) VALUES(?,?,?,?)",
            (owner_id, "display_name", json.dumps(display_name.strip() or "TransferIQ Owner"), current),
        )
        db.execute("DELETE FROM engine_metadata WHERE key IN ('setup_proof_hash','setup_proof_expires_at')")
        token, session = _new_session(db, owner_id, now=current)
        result = _response(db, owner_id, session)
        db.commit()
        return token, result
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()


def login(password: str, *, path=None, now: int | None = None,
         peer_id: str = "unknown") -> tuple[str, dict[str, Any]]:
    current = int(time.time()) if now is None else now
    if not isinstance(peer_id, str) or not peer_id or len(peer_id) > 128:
        peer_id = "unknown"
    peer_hash = hashlib.sha256(peer_id.encode("utf-8")).hexdigest()
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        owner = db.execute("SELECT owner_id,password_hash FROM owners LIMIT 1").fetchone()
        if owner is None:
            raise AuthenticationFailed("Invalid credentials")
        throttle = db.execute(
            "SELECT window_started_at,failure_count,blocked_until "
            "FROM auth_login_throttles WHERE peer_hash=?", (peer_hash,)
        ).fetchone()
        failures = 0
        window_started_at = current
        if throttle is not None:
            if throttle["blocked_until"] > current:
                db.commit()
                raise AuthenticationRateLimited(throttle["blocked_until"] - current)
            if current - throttle["window_started_at"] < 900 and not throttle["blocked_until"]:
                failures = throttle["failure_count"]
                window_started_at = throttle["window_started_at"]
        try:
            _password_hasher.verify(owner["password_hash"], password)
        except (VerifyMismatchError, VerificationError, InvalidHashError, TypeError):
            failures += 1
            blocked_until = current + 300 if failures >= 5 else 0
            db.execute(
                """INSERT INTO auth_login_throttles
                   (peer_hash,window_started_at,failure_count,blocked_until)
                   VALUES(?,?,?,?)
                   ON CONFLICT(peer_hash) DO UPDATE SET
                     window_started_at=excluded.window_started_at,
                     failure_count=excluded.failure_count,
                     blocked_until=excluded.blocked_until""",
                (peer_hash, window_started_at, failures, blocked_until),
            )
            db.commit()
            if blocked_until:
                raise AuthenticationRateLimited(blocked_until - current)
            raise AuthenticationFailed("Invalid credentials")
        db.execute("DELETE FROM auth_login_throttles WHERE peer_hash=?", (peer_hash,))
        if _password_hasher.check_needs_rehash(owner["password_hash"]):
            db.execute(
                "UPDATE owners SET password_hash=?,updated_at=?,version=version+1 WHERE owner_id=?",
                (_password_hasher.hash(password), current, owner["owner_id"]),
            )
        token, session = _new_session(db, owner["owner_id"], now=current)
        result = _response(db, owner["owner_id"], session)
        db.commit()
        return token, result
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()


def authenticate_session(token: str, *, path=None, now: int | None = None) -> dict[str, Any]:
    current = int(time.time()) if now is None else now
    if not isinstance(token, str) or not token:
        raise SessionInvalid("Session is not valid")
    token_hash = hashlib.sha256(token.encode("ascii", errors="ignore")).hexdigest()
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            """SELECT s.*,o.version AS owner_version FROM sessions s
            JOIN owners o ON o.owner_id=s.owner_id WHERE s.token_hash=?""",
            (token_hash,),
        ).fetchone()
        if row is None or row["revoked_at"] is not None or current > row["idle_expires_at"] or current > row["absolute_expires_at"]:
            if row is not None and row["revoked_at"] is None:
                db.execute("UPDATE sessions SET revoked_at=? WHERE session_id=?", (current, row["session_id"]))
            db.commit()
            raise SessionInvalid("Session is not valid")
        idle_expiry = min(current + _IDLE_TTL, row["absolute_expires_at"])
        db.execute(
            "UPDATE sessions SET last_seen_at=?,idle_expires_at=? WHERE session_id=?",
            (current, idle_expiry, row["session_id"]),
        )
        result = {
            "owner_id": row["owner_id"],
            "owner_version": row["owner_version"],
            "created_at": _iso(row["created_at"]),
            "idle_expires_at": _iso(idle_expiry),
            "absolute_expires_at": _iso(row["absolute_expires_at"]),
            "reauthentication_required": False,
        }
        db.commit()
        return result
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()


def logout(token: str, *, path=None, now: int | None = None) -> None:
    current = int(time.time()) if now is None else now
    if not isinstance(token, str) or not token:
        return
    token_hash = hashlib.sha256(token.encode("ascii", errors="ignore")).hexdigest()
    db = connect(path)
    try:
        db.execute(
            "UPDATE sessions SET revoked_at=? WHERE token_hash=? AND revoked_at IS NULL",
            (current, token_hash),
        )
    finally:
        db.close()
