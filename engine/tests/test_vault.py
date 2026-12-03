import json

import pytest

from transferiq import vault


class SecureBackend:
    priority = 1


def test_credentials_round_trip_through_os_keyring_only(monkeypatch):
    records = {}
    monkeypatch.setattr(vault.keyring, "get_keyring", lambda: SecureBackend())
    monkeypatch.setattr(vault.keyring, "set_password", lambda service, account, value: records.__setitem__((service, account), value))
    monkeypatch.setattr(vault.keyring, "get_password", lambda service, account: records.get((service, account)))
    monkeypatch.setattr(vault.keyring, "delete_password", lambda service, account: records.pop((service, account), None))

    ref = vault.store_credential("owner-a", "connection-a", {"method": "password", "password": "secret-value"})
    stored = next(iter(records.values()))
    assert "secret-value" in stored
    assert vault.get_credential("owner-a", "connection-a", ref)["password"] == "secret-value"
    with pytest.raises(vault.CredentialNotFound):
        vault.get_credential("owner-b", "connection-a", ref)
    vault.delete_credential("owner-a", "connection-a", ref)
    assert records == {}


def test_vault_fails_closed_without_secure_os_backend(monkeypatch):
    class NoBackend:
        priority = 0
    monkeypatch.setattr(vault.keyring, "get_keyring", lambda: NoBackend())
    monkeypatch.setattr(vault.keyring, "set_password", lambda *args: pytest.fail("must not write"))
    with pytest.raises(vault.CredentialStoreUnavailable, match="No secure"):
        vault.store_credential("owner-a", "connection-a", {"method": "password", "password": "secret"})


def test_vault_rejects_invalid_credential_payloads():
    with pytest.raises(ValueError):
        vault._validate_credential({"method": "password", "password": ""})
    with pytest.raises(ValueError):
        vault._validate_credential({"method": "password", "password": "secret", "extra": "field"})
    with pytest.raises(ValueError):
        vault._validate_credential({"method": "private_key", "private_key_pem": "too short"})
