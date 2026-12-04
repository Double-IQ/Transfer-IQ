"""Standalone transfer worker loop for the TransferIQ engine.

Run with `python -m transferiq.worker_service` from the engine environment.
The loop claims and executes both downloads and uploads. FTP/FTPS uploads
remain safely staged but require a supported atomic promotion adapter.
"""
from __future__ import annotations

import argparse
import logging
import os
import signal
import threading
import time

from . import executor
from .database import apply_migrations
from .worker import claim_next_job, revoke_expired_leases

log = logging.getLogger("transferiq.worker")


def run_once(worker_id: str, *, path=None, allow_private: bool = False) -> dict | None:
    """Reconcile expired leases, then execute at most one supported transfer."""
    revoked = revoke_expired_leases(path=path)
    # Claim the oldest job across both directions so a steady stream of
    # downloads cannot starve uploads (or vice versa).
    claim = claim_next_job(worker_id, path=path)
    if claim is None:
        return {"state": "IDLE", "expired_leases_reconciled": revoked}
    execute = {
        "download": executor.execute_download,
        "upload": executor.execute_upload,
    }.get(claim.get("direction"))
    if execute is None:
        return {"job_id": claim.get("job_id"), "state": "NEEDS_ATTENTION",
                "reason": "Unsupported transfer direction",
                "expired_leases_reconciled": revoked}
    result = execute(claim, path=path, allow_private=allow_private)
    result["expired_leases_reconciled"] = revoked
    return result


def run_forever(worker_id: str, *, stop_event: threading.Event | None = None,
                poll_interval: float = 2.0, path=None,
                allow_private: bool = False) -> None:
    """Poll the durable queue until stopped; work itself is lease-fenced."""
    if not isinstance(poll_interval, (int, float)) or isinstance(poll_interval, bool) or not 0.25 <= poll_interval <= 60:
        raise ValueError("Worker poll interval must be between 0.25 and 60 seconds")
    stop = stop_event or threading.Event()
    while not stop.is_set():
        try:
            result = run_once(worker_id, path=path, allow_private=allow_private)
            if result and result.get("state") != "IDLE":
                log.info("Transfer worker result: %s", result.get("state", "UNKNOWN"))
            if result and result.get("state") == "IDLE":
                stop.wait(poll_interval)
        except Exception:
            # Never emit exception strings from protocol/vault layers into logs.
            log.error("Transfer worker cycle failed; will retry after the poll interval")
            stop.wait(poll_interval)


def main() -> None:
    parser = argparse.ArgumentParser(description="TransferIQ upload/download queue worker")
    parser.add_argument("--worker-id", default=f"transfer-worker-{os.getpid()}")
    parser.add_argument("--poll-interval", type=float, default=2.0)
    args = parser.parse_args()
    apply_migrations()
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda _signum, _frame: stop.set())
    run_forever(args.worker_id, stop_event=stop, poll_interval=args.poll_interval)


if __name__ == "__main__":
    main()
