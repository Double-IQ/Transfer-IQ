import time
import uuid

import pytest

from transferiq.database import apply_migrations, connect
from transferiq.connections import create_connection
from transferiq.transfers import create_transfer
from transferiq.worker import claim_next_job, heartbeat, revoke_expired_leases, LeaseError
from transferiq.filesystem import register_root


def setup_job(tmp_path):
    path = tmp_path / "worker.sqlite3"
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
    root = register_root(owner, "Test files", root_path, {"list": True, "read": True, "create": True}, path=path)["root_id"]
    profile = create_connection(owner, {
        "name": "Test server", "protocol": "sftp", "host": "files.example.test",
        "port": 22, "username": "test",
    }, path=path)
    job = create_transfer(owner, {
        "operation": "copy", "direction": "upload",
        "source": {"kind": "local", "root_id": root, "path": "reports/monthly.csv"},
        "destination": {"kind": "remote", "connection_id": profile["id"], "path": "/incoming/monthly.csv"},
        "conflict_policy": "ask", "verification": {"mode": "size"},
    }, path=path)
    return path, job["id"]


def test_claim_is_atomic_and_returns_one_time_lease_token(tmp_path):
    path, job_id = setup_job(tmp_path)
    now = int(time.time())
    claim = claim_next_job("worker-a", path=path, now=now)
    assert claim["job_id"] == job_id
    assert claim["attempt_number"] == 1
    assert claim["lease_token"]
    assert claim_next_job("worker-b", path=path, now=now) is None
    db = connect(path)
    try:
        lease = db.execute("SELECT token_hash FROM worker_leases WHERE lease_id=?", (claim["lease_id"],)).fetchone()
        assert lease["token_hash"] != claim["lease_token"]
        assert db.execute("SELECT state FROM transfer_jobs WHERE job_id=?", (job_id,)).fetchone()["state"] == "VALIDATING"
    finally:
        db.close()


def test_heartbeat_requires_live_fencing_token(tmp_path):
    path, _ = setup_job(tmp_path)
    now = int(time.time())
    claim = claim_next_job("worker-a", path=path, now=now)
    assert heartbeat(claim["lease_id"], claim["lease_token"], path=path, now=now + 10) == now + 70
    with pytest.raises(LeaseError):
        heartbeat(claim["lease_id"], "wrong-token", path=path, now=now + 11)
    with pytest.raises(LeaseError):
        heartbeat(claim["lease_id"], claim["lease_token"], path=path, now=now + 70)


def test_expired_lease_is_revoked_and_job_requires_reconciliation(tmp_path):
    path, job_id = setup_job(tmp_path)
    now = int(time.time())
    claim = claim_next_job("worker-a", lease_seconds=15, path=path, now=now)
    assert revoke_expired_leases(path=path, now=now + 15) == 1
    with pytest.raises(LeaseError):
        heartbeat(claim["lease_id"], claim["lease_token"], path=path, now=now + 16)
    db = connect(path)
    try:
        job = db.execute("SELECT state,state_reason FROM transfer_jobs WHERE job_id=?", (job_id,)).fetchone()
        attempt = db.execute("SELECT state,failure_code FROM transfer_attempts WHERE attempt_id=?", (claim["attempt_id"],)).fetchone()
        lease = db.execute("SELECT revoked_at FROM worker_leases WHERE lease_id=?", (claim["lease_id"],)).fetchone()
        assert job["state"] == "NEEDS_ATTENTION"
        assert "reconcile" in job["state_reason"]
        assert attempt["state"] == "NEEDS_ATTENTION"
        assert attempt["failure_code"] == "WORKER_LEASE_EXPIRED"
        assert lease["revoked_at"] == now + 15
    finally:
        db.close()


def test_claim_rejects_invalid_worker_and_lease_duration(tmp_path):
    path, _ = setup_job(tmp_path)
    with pytest.raises(ValueError):
        claim_next_job("../worker", path=path)
    with pytest.raises(ValueError):
        claim_next_job("worker", lease_seconds=5, path=path)


def test_worker_can_filter_claims_to_supported_direction(tmp_path):
    path, job_id = setup_job(tmp_path)
    now = int(time.time())
    assert claim_next_job("download-worker", direction="download", path=path, now=now) is None
    claim = claim_next_job("upload-worker", direction="upload", path=path, now=now)
    assert claim["job_id"] == job_id
    with pytest.raises(ValueError, match="direction"):
        claim_next_job("bad-worker", direction="sync", path=path, now=now)
