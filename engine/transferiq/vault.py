"""Fail-closed operating-system credential vault.

Secrets are stored only through an available OS keyring backend. There is no
SQLite, file, environment-variable or plaintext fallback.
"""
from __future__ import annotations

import json
import uuid
from typing import Any

import keyring


class CredentialStoreUnavailable(RuntimeError):
    pass


class CredentialNotFound(LookupError):
    pass


_SERVICE = "TransferIQ"


def _account(owner_id: str, connection_id: str, credential_ref: str) -> str:
    return f"{owner_id}:{connection_id}:{credential_ref}"


def _require_secure_backend() -> None:
    try:
        backend = keyring.get_keyring()
        if getattr(backend, "priority", 0) <= 0:
            raise CredentialStoreUnavailable(
                "No secure operating-system credential store is available"
            )
    except CredentialStoreUnavailable:
        raise
    except Exception as exc:
        raise CredentialStoreUnavailable(
            "The operating-system credential store is unavailable"
        ) from exc


def _validate_credential(credential: dict[str, Any]) -> dict[str, str | None]:
    if not isinstance(credential, dict):
        raise ValueError("Invalid credential")
    method = credential.get("method")
    if method == "password":
        if set(credential) != {"method", "password"}:
            raise ValueError("Invalid password credential fields")
        password = credential.get("password")
        if not isinstance(password, str) or not password or len(password) > 4096:
            raise ValueError("Invalid password credential")
        return {"method": "password", "password": password}
    if method == "private_key":
        if set(credential) - {"method", "private_key_pem", "passphrase"}:
            raise ValueError("Invalid private-key credential fields")
        pem = credential.get("private_key_pem")
        passphrase = credential.get("passphrase")
        if not isinstance(pem, str) or not 64 <= len(pem) <= 65536:
            raise ValueError("Invalid private-key material")
        if passphrase is not None and (not isinstance(passphrase, str) or len(passphrase) > 4096):
            raise ValueError("Invalid private-key passphrase")
        return {"method": "private_key", "private_key_pem": pem, "passphrase": passphrase}
    raise ValueError("Unsupported credential method")


def store_credential(
    owner_id: str, connection_id: str, credential: dict[str, Any]
) -> str:
    _require_secure_backend()
    safe = _validate_credential(credential)
    ref = str(uuid.uuid4())
    try:
        keyring.set_password(
            _SERVICE, _account(owner_id, connection_id, ref),
            json.dumps(safe, separators=(",", ":")),
        )
    except Exception as exc:
        raise CredentialStoreUnavailable(
            "The operating-system credential store rejected the credential"
        ) from exc
    return ref


def get_credential(owner_id: str, connection_id: str, credential_ref: str) -> dict[str, str | None]:
    _require_secure_backend()
    try:
        value = keyring.get_password(_SERVICE, _account(owner_id, connection_id, credential_ref))
    except Exception as exc:
        raise CredentialStoreUnavailable(
            "The operating-system credential store could not retrieve the credential"
        ) from exc
    if value is None:
        raise CredentialNotFound("Credential is not available in the operating-system vault")
    try:
        return _validate_credential(json.loads(value))
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise CredentialStoreUnavailable("Stored credential data is invalid") from exc


def delete_credential(owner_id: str, connection_id: str, credential_ref: str) -> None:
    _require_secure_backend()
    try:
        keyring.delete_password(_SERVICE, _account(owner_id, connection_id, credential_ref))
    except keyring.errors.PasswordDeleteError:
        return
    except Exception as exc:
        raise CredentialStoreUnavailable(
            "The operating-system credential store could not delete the credential"
        ) from exc
