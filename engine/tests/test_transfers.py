import time
import uuid

import pytest

from transferiq.database import apply_migrations, connect
from transferiq.connections import create_connection
from transferiq.filesystem import register_root
from transferiq.transfers import create_transfer, get_transfer, list_transfers, TransferNotFound


def setup_owner(tmp_path):
    path = tmp_path / "transferiq.sqlite3"
    apply_migrations(path)
    owner = str(uuid.uuid4())
    now = int(time.time())
    db = connect(path)
    try:
        db.execute(
            "INSERT INTO owners(owner_id,password_hash,created_at,updated_at) VALUES(?,?,?,?)",
            (owner, "test-hash", now, now),
        )
    finally:
        db.close()
    root_path = tmp_path / "approved-root"
    root_path.mkdir()
    root = register_root(
        owner, "Test files", root_path,
        {"list": True, "read": True, "create": True}, path=path,
    )["root_id"]
    profile = create_connection(
        owner,
        {"name": "Test server", "protocol": "sftp", "host": "files.example.test",
         "port": 22, "username": "test"},
        path=path,
    )
    return path, owner, root, profile["id"]


def payload(root, connection):
    return {
        "operation": "copy", "direction": "upload",
        "source": {"kind": "local", "root_id": root, "path": "reports/monthly.csv"},
        "destination": {"kind": "remote", "connection_id": connection, "path": "/incoming/monthly.csv"},
        "conflict_policy": "ask", "verification": {"mode": "size"},
    }


def test_transfer_is_durable_and_owner_scoped(tmp_path):
    path, owner, root, connection = setup_owner(tmp_path)
    job = create_transfer(owner, payload(root, connection), path=path)
    assert job["state"] == "QUEUED"
    assert job["direction"] == "upload"
    assert list_transfers(owner, path=path)[0]["id"] == job["id"]
    assert get_transfer(owner, job["id"], path=path)["id"] == job["id"]
    with pytest.raises(TransferNotFound):
        get_transfer("another-owner", job["id"], path=path)


def test_transfer_rejects_cross_owner_or_missing_endpoint(tmp_path):
    path, owner, root, connection = setup_owner(tmp_path)
    body = payload(root, connection)
    body["source"]["root_id"] = "not-owned"
    with pytest.raises(ValueError, match="not owned"):
        create_transfer(owner, body, path=path)


def test_transfer_rejects_path_traversal(tmp_path):
    path, owner, root, connection = setup_owner(tmp_path)
    body = payload(root, connection)
    body["source"]["path"] = "../secret"
    with pytest.raises(ValueError, match="traverse"):
        create_transfer(owner, body, path=path)


def test_transfer_rejects_root_without_engine_binding(tmp_path):
    path, owner, root, connection = setup_owner(tmp_path)
    db = connect(path)
    try:
        db.execute("DELETE FROM filesystem_root_bindings WHERE root_id=?", (root,))
    finally:
        db.close()
    with pytest.raises(ValueError, match="not owned"):
        create_transfer(owner, payload(root, connection), path=path)
