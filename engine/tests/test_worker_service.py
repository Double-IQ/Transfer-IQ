import threading

from transferiq import worker_service


def test_run_once_claims_oldest_transfer_and_dispatches_download(monkeypatch):
    claim = {"job_id": "job-1", "direction": "download"}
    calls = []
    monkeypatch.setattr(worker_service, "revoke_expired_leases", lambda **_kwargs: 2)
    def fake_claim(worker_id, **kwargs):
        calls.append((worker_id, kwargs))
        return claim
    monkeypatch.setattr(worker_service, "claim_next_job", fake_claim)
    monkeypatch.setattr(worker_service.executor, "execute_download",
                        lambda received, **kwargs: {"job_id": received["job_id"], "state": "COMPLETED"})
    result = worker_service.run_once("worker-test", path="db.sqlite", allow_private=True)
    assert calls == [("worker-test", {"path": "db.sqlite"})]
    assert result == {"job_id": "job-1", "state": "COMPLETED", "expired_leases_reconciled": 2}


def test_run_once_dispatches_upload_claim(monkeypatch):
    monkeypatch.setattr(worker_service, "revoke_expired_leases", lambda **_kwargs: 0)
    monkeypatch.setattr(worker_service, "claim_next_job",
                        lambda *_args, **_kwargs: {"job_id": "upload-1", "direction": "upload"})
    monkeypatch.setattr(worker_service.executor, "execute_upload",
                        lambda received, **_kwargs: {"job_id": received["job_id"], "state": "COMPLETED"})
    result = worker_service.run_once("worker-test")
    assert result["job_id"] == "upload-1"


def test_run_once_returns_idle_without_executing(monkeypatch):
    monkeypatch.setattr(worker_service, "revoke_expired_leases", lambda **_kwargs: 0)
    monkeypatch.setattr(worker_service, "claim_next_job", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(worker_service.executor, "execute_download",
                        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("must not execute")))
    monkeypatch.setattr(worker_service.executor, "execute_upload",
                        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("must not execute")))
    assert worker_service.run_once("worker-test") == {
        "state": "IDLE", "expired_leases_reconciled": 0
    }


def test_worker_loop_validates_poll_interval_and_honours_stop(monkeypatch):
    stop = threading.Event()
    stop.set()
    with __import__("pytest").raises(ValueError):
        worker_service.run_forever("worker-test", poll_interval=0.1, stop_event=stop)
    monkeypatch.setattr(worker_service, "run_once",
                        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("must not run")))
    worker_service.run_forever("worker-test", stop_event=stop)


def test_worker_service_holds_and_releases_process_lease(tmp_path):
    from transferiq.database import apply_migrations
    from transferiq.worker_runtime import worker_status

    db_path = tmp_path / "worker.sqlite3"
    apply_migrations(db_path)
    stop = threading.Event()
    stop.set()
    worker_service.run_with_process_lease("worker-service-test", stop_event=stop, path=db_path)
    assert worker_status(path=db_path)["state"] == "offline"
