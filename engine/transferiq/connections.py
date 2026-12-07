"""Owner-scoped connection profile persistence (secret-free)."""
from __future__ import annotations

import ipaddress
import json
from datetime import datetime, timezone
import time
import uuid
from typing import Any

from .database import connect

PROTOCOLS = {"ftp", "ftps_explicit", "sftp"}
_ALLOWED_PATCH = {"name", "host", "port", "username", "options"}


class ConnectionNotFound(LookupError):
    pass


class ConnectionConflict(RuntimeError):
    pass


def _validate(data: dict[str, Any], *, partial: bool = False) -> dict[str, Any]:
    allowed = {"name", "protocol", "host", "port", "username", "trust", "options"}
    if set(data) - allowed:
        raise ValueError("Unknown connection profile field")
    result = dict(data)
    required = set() if partial else {"name", "protocol", "host", "port", "username"}
    if required - set(data):
        raise ValueError("Missing required connection profile fields")
    if "name" in result and (not isinstance(result["name"], str) or not result["name"].strip() or len(result["name"]) > 120):
        raise ValueError("Invalid connection name")
    if "protocol" in result and result["protocol"] not in PROTOCOLS:
        raise ValueError("Unsupported connection protocol")
    if "host" in result:
        host = result["host"].strip().rstrip(".")
        if not host or len(host) > 253 or any(c.isspace() for c in host) or any(c in host for c in "/@?#"):
            raise ValueError("Invalid server hostname")
        try:
            host = str(ipaddress.ip_address(host.strip("[]")))
        except ValueError:
            try:
                host = host.encode("idna").decode("ascii").lower()
            except UnicodeError as exc:
                raise ValueError("Invalid server hostname") from exc
        result["host"] = host
    if "port" in result and (not isinstance(result["port"], int) or isinstance(result["port"], bool) or not 1 <= result["port"] <= 65535):
        raise ValueError("Invalid server port")
    if "username" in result and (not isinstance(result["username"], str) or not result["username"] or len(result["username"]) > 256 or any(ord(c) < 32 for c in result["username"])):
        raise ValueError("Invalid username")
    if "trust" in result:
        trust = result["trust"] or {}
        if not isinstance(trust, dict) or set(trust) - {"host_key_policy"}:
            raise ValueError("Invalid host trust settings")
        if trust.get("host_key_policy", "known_hosts") != "known_hosts":
            raise ValueError("Only strict known-hosts SSH trust is supported")
        result["trust"] = trust
    if "options" in result:
        options = result["options"] or {}
        if not isinstance(options, dict) or set(options) - {"connect_timeout_ms"}:
            raise ValueError("Unsupported connection option")
        timeout = options.get("connect_timeout_ms", 15000)
        if not isinstance(timeout, int) or isinstance(timeout, bool) or not 1000 <= timeout <= 120000:
            raise ValueError("Invalid connection timeout")
        result["options"] = {"connect_timeout_ms": timeout}
    return result


def _public(row) -> dict[str, Any]:
    settings = json.loads(row["settings_json"])
    trust = {"trusted_fingerprints": []}
    if row["protocol"] == "sftp":
        trust["host_key_policy"] = "known_hosts"
    trust["certificate_validation"] = "system_trust_required" if row["protocol"] == "ftps_explicit" else "not_applicable"
    def iso_timestamp(value: int) -> str:
        return datetime.fromtimestamp(value, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    return {
        "id": row["connection_id"], "name": row["name"], "protocol": row["protocol"],
        "host": row["host"], "port": row["port"], "username": row["username"],
        "authentication_method": row["authentication_method"],
        "secret_configured": bool(row["credential_ref"]),
        "trust": trust, "options": settings,
        "created_at": iso_timestamp(row["created_at"]),
        "updated_at": iso_timestamp(row["updated_at"]), "version": row["version"],
    }


def create_connection(owner_id: str, payload: dict[str, Any], *, path=None) -> dict[str, Any]:
    data = _validate(payload)
    now = int(time.time())
    connection_id = str(uuid.uuid4())
    settings = dict(data.get("options", {}))
    db = connect(path)
    try:
        db.execute(
            """INSERT INTO connection_profiles
            (connection_id,owner_id,name,protocol,host,port,username,authentication_method,
             settings_json,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (connection_id, owner_id, data["name"].strip(), data["protocol"], data["host"],
             data["port"], data["username"], "password", json.dumps(settings, separators=(",", ":")), now, now),
        )
        row = db.execute("SELECT * FROM connection_profiles WHERE connection_id=?", (connection_id,)).fetchone()
        return _public(row)
    finally:
        db.close()


def list_connections(owner_id: str, *, path=None) -> list[dict[str, Any]]:
    db = connect(path)
    try:
        rows = db.execute(
            """SELECT * FROM connection_profiles
            WHERE owner_id=? AND deleted_at IS NULL ORDER BY updated_at DESC, connection_id""",
            (owner_id,),
        ).fetchall()
        return [_public(row) for row in rows]
    finally:
        db.close()


def get_connection(owner_id: str, connection_id: str, *, path=None) -> dict[str, Any]:
    db = connect(path)
    try:
        row = db.execute(
            "SELECT * FROM connection_profiles WHERE owner_id=? AND connection_id=? AND deleted_at IS NULL",
            (owner_id, connection_id),
        ).fetchone()
        if row is None:
            raise ConnectionNotFound(connection_id)
        return _public(row)
    finally:
        db.close()


def update_connection(owner_id: str, connection_id: str, expected_version: int,
                      payload: dict[str, Any], *, path=None) -> dict[str, Any]:
    if not payload or set(payload) - _ALLOWED_PATCH:
        raise ValueError("Invalid connection profile update")
    data = _validate(payload, partial=True)
    db = connect(path)
    try:
        row = db.execute(
            "SELECT * FROM connection_profiles WHERE owner_id=? AND connection_id=? AND deleted_at IS NULL",
            (owner_id, connection_id),
        ).fetchone()
        if row is None:
            raise ConnectionNotFound(connection_id)
        if row["version"] != expected_version:
            raise ConnectionConflict("Connection profile has changed")
        current_settings = json.loads(row["settings_json"])
        if "options" in data:
            current_settings.update(data["options"])
        assignments = []
        values: list[Any] = []
        for field in ("name", "host", "port", "username"):
            if field in data:
                assignments.append(f"{field}=?")
                values.append(data[field].strip() if field == "name" else data[field])
        if "options" in data:
            assignments.append("settings_json=?")
            values.append(json.dumps(current_settings, separators=(",", ":")))
        now = max(int(time.time()), row["updated_at"])
        assignments.extend(["updated_at=?", "version=version+1"])
        values.extend([now, owner_id, connection_id, expected_version])
        db.execute(
            f"UPDATE connection_profiles SET {', '.join(assignments)} WHERE owner_id=? AND connection_id=? AND version=?",
            values,
        )
        updated = db.execute(
            "SELECT * FROM connection_profiles WHERE owner_id=? AND connection_id=?",
            (owner_id, connection_id),
        ).fetchone()
        return _public(updated)
    finally:
        db.close()


def delete_connection(owner_id: str, connection_id: str, expected_version: int, *, path=None) -> None:
    from .vault import delete_credential

    credential_ref = None
    db = connect(path)
    try:
        now = int(time.time())
        row = db.execute(
            "SELECT credential_ref FROM connection_profiles WHERE owner_id=? AND connection_id=? AND deleted_at IS NULL",
            (owner_id, connection_id),
        ).fetchone()
        if row is None:
            raise ConnectionNotFound(connection_id)
        credential_ref = row["credential_ref"]
        cursor = db.execute(
            """UPDATE connection_profiles SET deleted_at=?, updated_at=MAX(updated_at,?), version=version+1
            WHERE owner_id=? AND connection_id=? AND version=? AND deleted_at IS NULL""",
            (now, now, owner_id, connection_id, expected_version),
        )
        if cursor.rowcount == 0:
            raise ConnectionConflict("Connection profile has changed")
    finally:
        db.close()
    if credential_ref:
        try:
            delete_credential(owner_id, connection_id, credential_ref)
        except Exception:
            # The deleted profile no longer references this secret; stale vault cleanup is non-blocking.
            pass


def replace_connection_credential(owner_id: str, connection_id: str, credential: dict[str, Any], *, path=None) -> dict[str, Any]:
    """Store the new secret in the OS vault, switch its DB reference, then retire the old one."""
    from .vault import delete_credential, store_credential

    db = connect(path)
    new_ref = None
    old_ref = None
    try:
        row = db.execute(
            "SELECT * FROM connection_profiles WHERE owner_id=? AND connection_id=? AND deleted_at IS NULL",
            (owner_id, connection_id),
        ).fetchone()
        if row is None:
            raise ConnectionNotFound(connection_id)
        method = credential.get("method") if isinstance(credential, dict) else None
        if row["protocol"] in {"ftp", "ftps_explicit"} and method != "password":
            raise ValueError("FTP and FTPS profiles require password authentication")
        if row["protocol"] == "sftp" and method not in {"password", "private_key"}:
            raise ValueError("SFTP requires password or private-key authentication")
        new_ref = store_credential(owner_id, connection_id, credential)
        old_ref = row["credential_ref"]
        now = max(int(time.time()), row["updated_at"])
        db.execute("BEGIN IMMEDIATE")
        cursor = db.execute(
            """UPDATE connection_profiles
            SET credential_ref=?, authentication_method=?, updated_at=?, version=version+1
            WHERE owner_id=? AND connection_id=? AND version=? AND deleted_at IS NULL""",
            (new_ref, method, now, owner_id, connection_id, row["version"]),
        )
        if cursor.rowcount != 1:
            raise ConnectionConflict("Connection profile changed during credential replacement")
        updated = db.execute(
            "SELECT * FROM connection_profiles WHERE owner_id=? AND connection_id=?",
            (owner_id, connection_id),
        ).fetchone()
        db.commit()
        result = _public(updated)
    except Exception:
        if db.in_transaction:
            db.rollback()
        if new_ref is not None:
            try:
                delete_credential(owner_id, connection_id, new_ref)
            except Exception:
                pass
        raise
    finally:
        db.close()
    if old_ref:
        try:
            delete_credential(owner_id, connection_id, old_ref)
        except Exception:
            pass
    return result


def delete_connection_credential(owner_id: str, connection_id: str, *, path=None) -> dict[str, Any]:
    """Detach a profile credential transactionally, then retire its vault entry."""
    from .vault import delete_credential
    db = connect(path)
    old_ref = None
    try:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT * FROM connection_profiles WHERE owner_id=? AND connection_id=? AND deleted_at IS NULL",
            (owner_id, connection_id),
        ).fetchone()
        if row is None:
            raise ConnectionNotFound(connection_id)
        old_ref = row["credential_ref"]
        now = max(int(time.time()), row["updated_at"])
        db.execute(
            "UPDATE connection_profiles SET credential_ref=NULL, authentication_method='password', updated_at=?, version=version+1 WHERE owner_id=? AND connection_id=?",
            (now, owner_id, connection_id),
        )
        db.commit()
        result = _public(db.execute("SELECT * FROM connection_profiles WHERE owner_id=? AND connection_id=?", (owner_id, connection_id)).fetchone())
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()
    if old_ref:
        try:
            delete_credential(owner_id, connection_id, old_ref)
        except Exception:
            # Profile no longer references the secret; cleanup can be retried safely.
            pass
    return result
