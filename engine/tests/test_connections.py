import sqlite3

import pytest

from transferiq.connections import (
    ConnectionConflict, ConnectionNotFound, create_connection, delete_connection,
    get_connection, list_connections, update_connection,
)
from transferiq.database import apply_migrations, connect


def _owner(path, owner_id="owner-a"):
    apply_migrations(path)
    db = connect(path)
    try:
        db.execute(
            "INSERT INTO owners(owner_id,password_hash,created_at,updated_at) VALUES(?,?,1,1)",
            (owner_id, "test-hash"),
        )
    finally:
        db.close()


def _profile():
    return {
        "name": "NAS", "protocol": "sftp", "host": "nas.example.test",
        "port": 22, "username": "transfer",
        "trust": {"host_key_policy": "known_hosts"},
        "options": {"connect_timeout_ms": 5000},
    }


def test_create_list_and_get_profile_without_secrets(tmp_path):
    path = tmp_path / "db.sqlite3"
    _owner(path)
    profile = create_connection("owner-a", _profile(), path=path)
    assert profile["host"] == "nas.example.test"
    assert profile["secret_configured"] is False
    assert "password" not in profile
    assert list_connections("owner-a", path=path) == [profile]
    assert get_connection("owner-a", profile["id"], path=path) == profile


def test_profile_is_owner_scoped(tmp_path):
    path = tmp_path / "db.sqlite3"
    _owner(path)
    profile = create_connection("owner-a", _profile(), path=path)
    with pytest.raises(ConnectionNotFound):
        get_connection("owner-b", profile["id"], path=path)


def test_update_requires_current_version_and_increments_it(tmp_path):
    path = tmp_path / "db.sqlite3"
    _owner(path)
    profile = create_connection("owner-a", _profile(), path=path)
    updated = update_connection(
        "owner-a", profile["id"], profile["version"], {"name": "NAS backup"}, path=path
    )
    assert updated["name"] == "NAS backup"
    assert updated["version"] == profile["version"] + 1
    with pytest.raises(ConnectionConflict):
        update_connection("owner-a", profile["id"], profile["version"], {"name": "stale"}, path=path)


def test_delete_is_soft_and_owner_scoped(tmp_path):
    path = tmp_path / "db.sqlite3"
    _owner(path)
    profile = create_connection("owner-a", _profile(), path=path)
    delete_connection("owner-a", profile["id"], profile["version"], path=path)
    assert list_connections("owner-a", path=path) == []
    with pytest.raises(ConnectionNotFound):
        get_connection("owner-a", profile["id"], path=path)


def test_rejects_uri_like_host_and_invalid_protocol(tmp_path):
    path = tmp_path / "db.sqlite3"
    _owner(path)
    bad = _profile() | {"host": "ftp://example.test"}
    with pytest.raises(ValueError):
        create_connection("owner-a", bad, path=path)
    bad = _profile() | {"protocol": "http"}
    with pytest.raises(ValueError):
        create_connection("owner-a", bad, path=path)
