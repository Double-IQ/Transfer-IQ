import sqlite3
import time

import pytest

from transferiq.database import apply_migrations, connect
from transferiq import worker_runtime


def test_singleton_worker_lease_blocks_second_process_and_reports_liveness(tmp_path):
    db_path = tmp_path / "transferiq.sqlite3"
    apply_migrations(db_path)
    token = worker_runtime.acquire_worker("worker-a", path=db_path)
    assert worker_runtime.worker_status(path=db_path)["state"] == "online"
    with pytest.raises(worker_runtime.WorkerAlreadyRunning):
        worker_runtime.acquire_worker("worker-b", path=db_path)
    worker_runtime.heartbeat_worker(token, path=db_path)
    assert worker_runtime.release_worker(token, path=db_path) is True
    assert worker_runtime.worker_status(path=db_path)["state"] == "offline"


def test_worker_lease_rejects_wrong_token_and_can_replace_expired_lease(tmp_path):
    db_path = tmp_path / "transferiq.sqlite3"
    apply_migrations(db_path)
    token = worker_runtime.acquire_worker("worker-a", path=db_path)
    assert worker_runtime.release_worker("not-the-token", path=db_path) is False
    db = connect(db_path)
    try:
        db.execute("UPDATE worker_process_lease SET acquired_at=?,heartbeat_at=?,expires_at=? WHERE singleton_id=1", (int(time.time()) - 3, int(time.time()) - 2, int(time.time()) - 1))
    finally:
        db.close()
    replacement = worker_runtime.acquire_worker("worker-b", path=db_path)
    assert replacement != token
    assert worker_runtime.worker_status(path=db_path)["worker_id"] == "worker-b"
    assert worker_runtime.release_worker(replacement, path=db_path) is True


def test_worker_lease_rejects_invalid_configuration(tmp_path):
    db_path = tmp_path / "transferiq.sqlite3"
    apply_migrations(db_path)
    with pytest.raises(ValueError):
        worker_runtime.acquire_worker("", path=db_path)
    with pytest.raises(ValueError):
        worker_runtime.acquire_worker("worker-a", path=db_path, ttl_seconds=2)


def test_worker_supervisor_starts_and_stops_embedded_worker(tmp_path):
    from transferiq.worker_supervisor import WorkerSupervisor

    db_path = tmp_path / "supervised.sqlite3"
    apply_migrations(db_path)
    supervisor = WorkerSupervisor(worker_id="supervisor-test", path=db_path, poll_interval=0.25)
    supervisor.start()
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline and worker_runtime.worker_status(path=db_path)["state"] != "online":
        time.sleep(0.01)
    assert worker_runtime.worker_status(path=db_path)["worker_id"] == "supervisor-test"
    assert supervisor.running is True
    assert supervisor.stop(timeout=3) is True
    assert worker_runtime.worker_status(path=db_path)["state"] == "offline"
