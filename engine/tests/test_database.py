from pathlib import Path
import sqlite3
import time

import pytest

from transferiq.database import apply_migrations, connect


def test_initial_schema_migration_is_applied_once(tmp_path):
    path = tmp_path / "transferiq.sqlite3"
    assert apply_migrations(path) == [1, 2, 3, 4, 5]
    assert apply_migrations(path) == []
    db = connect(path)
    try:
        names = {row["name"] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        assert {"owners", "sessions", "connection_profiles", "transfer_jobs", "filesystem_root_bindings", "auth_login_throttles", "filesystem_root_selections"} <= names
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        db.close()


def test_owner_scoping_is_enforced_by_foreign_keys(tmp_path):
    path = tmp_path / "transferiq.sqlite3"
    apply_migrations(path)
    db = connect(path)
    try:
        db.execute(
            "INSERT INTO owners(owner_id,password_hash,created_at,updated_at) VALUES('owner-a','hash',1,1)"
        )
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                """INSERT INTO connection_profiles
                (connection_id,owner_id,name,protocol,host,port,username,authentication_method,created_at,updated_at)
                VALUES('connection-a','missing-owner','test','ftp','example.test',21,'user','password',1,1)"""
            )
    finally:
        db.close()


def test_modified_applied_migration_is_rejected(tmp_path, monkeypatch):
    path = tmp_path / "transferiq.sqlite3"
    apply_migrations(path)
    from transferiq import database
    original = database.MIGRATIONS
    altered = tmp_path / "migrations"
    altered.mkdir()
    (altered / "0001_initial_schema.sql").write_text("CREATE TABLE changed(id INTEGER);")
    monkeypatch.setattr(database, "MIGRATIONS", altered)
    with pytest.raises(RuntimeError, match="has changed"):
        apply_migrations(path)
    monkeypatch.setattr(database, "MIGRATIONS", original)



def test_engine_startup_initializes_private_database(tmp_path, monkeypatch):
    monkeypatch.setenv("TRANSFERIQ_DATA_DIR", str(tmp_path / "private-data"))
    from fastapi.testclient import TestClient
    from transferiq.app import app

    from transferiq.worker_runtime import worker_status
    with TestClient(app) as client:
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline and worker_status()["state"] != "online":
            time.sleep(0.01)
        response = client.get("/api/health")
        assert response.status_code == 200
        assert response.json()["persistence"] == "ready"
        assert response.json()["worker"]["state"] == "online"
    assert worker_status()["state"] == "offline"
    db_path = tmp_path / "private-data" / "transferiq.sqlite3"
    assert db_path.is_file()
    assert db_path.stat().st_mode & 0o777 == 0o600
