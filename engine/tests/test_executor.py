import json
import time
import uuid

from transferiq.database import apply_migrations, connect
from transferiq.connections import create_connection
from transferiq.filesystem import register_root, discard_staging_file
from transferiq.transfers import create_transfer, get_transfer
from transferiq.worker import claim_next_job
from transferiq import executor


def setup_download(tmp_path, conflict_policy="ask", verification="size"):
    db_path = tmp_path / "executor.sqlite3"
    apply_migrations(db_path)
    owner = str(uuid.uuid4())
    now = int(time.time())
    db = connect(db_path)
    try:
        db.execute(
            "INSERT INTO owners(owner_id,password_hash,created_at,updated_at) VALUES(?,?,?,?)",
            (owner, "test-hash", now, now),
        )
    finally:
        db.close()
    root_path = tmp_path / "downloads"
    root_path.mkdir()
    root = register_root(
        owner, "Downloads", root_path,
        {"list": True, "read": True, "create": True, "rename": True},
        path=db_path,
    )["root_id"]
    profile = create_connection(
        owner,
        {"name": "Source server", "protocol": "sftp", "host": "files.example.test",
         "port": 22, "username": "test"},
        path=db_path,
    )
    db = connect(db_path)
    try:
        db.execute(
            "UPDATE connection_profiles SET credential_ref=? WHERE connection_id=? AND owner_id=?",
            ("vault-reference", profile["id"], owner),
        )
    finally:
        db.close()
    job = create_transfer(owner, {
        "operation": "copy", "direction": "download",
        "source": {"kind": "remote", "connection_id": profile["id"], "path": "/exports/report.txt"},
        "destination": {"kind": "local", "root_id": root, "path": "report.txt"},
        "conflict_policy": conflict_policy, "verification": {"mode": verification},
    }, path=db_path)
    claim = claim_next_job("download-worker", path=db_path)
    return db_path, owner, root, root_path, profile["id"], job["id"], claim


def fake_download(_profile, _credential, stream, _remote_path, direction, progress=None, **_kwargs):
    assert direction == "download"
    payload = b"remote report contents"
    stream.write(payload)
    if progress:
        progress(len(payload))
    return len(payload)


def test_executor_downloads_to_staging_and_atomically_completes(tmp_path, monkeypatch):
    db_path, owner, root, root_path, _connection, job_id, claim = setup_download(tmp_path)
    monkeypatch.setattr(executor.vault, "get_credential", lambda *_args: {"method": "password", "password": "secret"})
    monkeypatch.setattr(executor.transfer_protocols, "transfer_remote_file", fake_download)
    result = executor.execute_download(claim, path=db_path)
    assert result["state"] == "COMPLETED"
    assert result["bytes_transferred"] == len(b"remote report contents")
    public_job = get_transfer(owner, job_id, path=db_path)
    assert public_job["attempt_number"] == 1
    assert public_job["bytes_confirmed"] == len(b"remote report contents")
    assert public_job["state"] == "COMPLETED"
    assert (root_path / "report.txt").read_bytes() == b"remote report contents"
    db = connect(db_path)
    try:
        job = db.execute("SELECT state,completed_at FROM transfer_jobs WHERE job_id=?", (job_id,)).fetchone()
        attempt = db.execute("SELECT state,bytes_confirmed,staging_identity_json,finalisation_json FROM transfer_attempts WHERE attempt_id=?", (claim["attempt_id"],)).fetchone()
        lease = db.execute("SELECT released_at,release_reason FROM worker_leases WHERE lease_id=?", (claim["lease_id"],)).fetchone()
        assert job["state"] == "COMPLETED"
        assert job["completed_at"] is not None
        assert attempt["state"] == "COMPLETED"
        assert attempt["bytes_confirmed"] == len(b"remote report contents")
        assert json.loads(attempt["staging_identity_json"])["root_id"] == root
        assert json.loads(attempt["finalisation_json"])["destination_name"] == "report.txt"
        assert lease["released_at"] is not None
        assert lease["release_reason"] == "completed"
    finally:
        db.close()


def test_executor_preserves_staging_and_requests_resolution_on_conflict(tmp_path, monkeypatch):
    db_path, owner, root, root_path, _connection, job_id, claim = setup_download(tmp_path, conflict_policy="ask")
    (root_path / "report.txt").write_bytes(b"original")
    monkeypatch.setattr(executor.vault, "get_credential", lambda *_args: {"method": "password", "password": "secret"})
    monkeypatch.setattr(executor.transfer_protocols, "transfer_remote_file", fake_download)
    result = executor.execute_download(claim, path=db_path)
    assert result["state"] == "NEEDS_ATTENTION"
    assert result["staging_name"].startswith(".transferiq-")
    assert (root_path / "report.txt").read_bytes() == b"original"
    db = connect(db_path)
    try:
        job = db.execute("SELECT state FROM transfer_jobs WHERE job_id=?", (job_id,)).fetchone()
        attempt = db.execute("SELECT state,failure_code,staging_identity_json FROM transfer_attempts WHERE attempt_id=?", (claim["attempt_id"],)).fetchone()
        assert job["state"] == "NEEDS_ATTENTION"
        assert attempt["state"] == "NEEDS_ATTENTION"
        assert attempt["failure_code"] == "LOCAL_CONFLICT"
        assert json.loads(attempt["staging_identity_json"])["staging_name"] == result["staging_name"]
    finally:
        db.close()
    assert discard_staging_file(owner, root, "report.txt", result["staging_name"], path=db_path)


def test_executor_records_unsupported_checksum_without_opening_network(tmp_path, monkeypatch):
    db_path, _owner, _root, _root_path, _connection, job_id, claim = setup_download(
        tmp_path, verification="checksum",
    )
    monkeypatch.setattr(executor.vault, "get_credential", lambda *_args: {"method": "password", "password": "secret"})
    monkeypatch.setattr(executor.transfer_protocols, "transfer_remote_file", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("network must not start")))
    result = executor.execute_download(claim, path=db_path)
    assert result["state"] == "NEEDS_ATTENTION"
    assert "Checksum verification" in result["reason"]
    db = connect(db_path)
    try:
        assert db.execute("SELECT state FROM transfer_jobs WHERE job_id=?", (job_id,)).fetchone()["state"] == "NEEDS_ATTENTION"
    finally:
        db.close()


def setup_upload(tmp_path, conflict_policy="ask", verification="size", protocol="sftp"):
    db_path = tmp_path / "upload-executor.sqlite3"
    apply_migrations(db_path)
    owner = str(uuid.uuid4())
    now = int(time.time())
    db = connect(db_path)
    try:
        db.execute(
            "INSERT INTO owners(owner_id,password_hash,created_at,updated_at) VALUES(?,?,?,?)",
            (owner, "test-hash", now, now),
        )
    finally:
        db.close()
    root_path = tmp_path / "upload-source"
    root_path.mkdir()
    (root_path / "report.txt").write_bytes(b"local report contents")
    root = register_root(owner, "Upload source", root_path, {"list": True, "read": True}, path=db_path)["root_id"]
    profile = create_connection(
        owner,
        {"name": "Destination server", "protocol": protocol, "host": "files.example.test",
         "port": 22 if protocol == "sftp" else 21, "username": "test"},
        path=db_path,
    )
    db = connect(db_path)
    try:
        db.execute(
            "UPDATE connection_profiles SET credential_ref=? WHERE connection_id=? AND owner_id=?",
            ("vault-reference", profile["id"], owner),
        )
    finally:
        db.close()
    job = create_transfer(owner, {
        "operation": "copy", "direction": "upload",
        "source": {"kind": "local", "root_id": root, "path": "report.txt"},
        "destination": {"kind": "remote", "connection_id": profile["id"], "path": "/incoming/report.txt"},
        "conflict_policy": conflict_policy, "verification": {"mode": verification},
    }, path=db_path)
    claim = claim_next_job("upload-worker", direction="upload", path=db_path)
    return db_path, owner, root, root_path, profile["id"], job["id"], claim


def fake_staged_upload(_profile, _credential, stream, remote_path, direction,
                       progress=None, staging_callback=None, finalisation_callback=None, **_kwargs):
    assert direction == "upload"
    payload = stream.read()
    stage = "/incoming/.transferiq-test.part"
    if staging_callback:
        staging_callback(stage)
    if progress:
        progress(len(payload))
    if finalisation_callback:
        finalisation_callback({"action": "created", "destination_path": remote_path})
    return len(payload)


def test_executor_uploads_local_file_through_remote_stage(tmp_path, monkeypatch):
    db_path, owner, _root, _root_path, _connection, job_id, claim = setup_upload(tmp_path)
    monkeypatch.setattr(executor.vault, "get_credential", lambda *_args: {"method": "password", "password": "secret"})
    monkeypatch.setattr(executor.transfer_protocols, "transfer_remote_file", fake_staged_upload)
    result = executor.execute_upload(claim, path=db_path)
    assert result["state"] == "COMPLETED"
    assert result["bytes_transferred"] == len(b"local report contents")
    assert result["finalisation"]["action"] == "created"
    public_job = get_transfer(owner, job_id, path=db_path)
    assert public_job["state"] == "COMPLETED"
    assert public_job["bytes_confirmed"] == len(b"local report contents")
    db = connect(db_path)
    try:
        attempt = db.execute("SELECT staging_identity_json,finalisation_json FROM transfer_attempts WHERE attempt_id=?", (claim["attempt_id"],)).fetchone()
        identity = json.loads(attempt["staging_identity_json"])
        assert identity["kind"] == "remote_upload"
        assert identity["staging_path"] == "/incoming/.transferiq-test.part"
        assert json.loads(attempt["finalisation_json"])["action"] == "created"
    finally:
        db.close()


def test_executor_upload_refuses_unsafe_ftp_promotion(tmp_path, monkeypatch):
    db_path, _owner, _root, _root_path, _connection, job_id, claim = setup_upload(
        tmp_path, protocol="ftp",
    )
    monkeypatch.setattr(executor.vault, "get_credential", lambda *_args: {"method": "password", "password": "secret"})
    monkeypatch.setattr(executor.transfer_protocols, "transfer_remote_file",
                        lambda *_a, **_k: (_ for _ in ()).throw(
                            executor.transfer_protocols.RemoteAtomicityUnsupported("FTP promotion disabled")
                        ))
    result = executor.execute_upload(claim, path=db_path)
    assert result["state"] == "NEEDS_ATTENTION"
    assert "FTP promotion disabled" in result["reason"]
    assert get_transfer(_owner, job_id, path=db_path)["state"] == "NEEDS_ATTENTION"
