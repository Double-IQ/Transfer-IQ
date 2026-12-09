"""In-process lifecycle supervisor for the durable queue worker."""
from __future__ import annotations

import logging
import threading

from . import worker_runtime, worker_service

log = logging.getLogger("transferiq.worker.supervisor")


class WorkerSupervisor:
    def __init__(self, *, worker_id: str = "transferiq-api-worker", path=None,
                 poll_interval: float = 2.0, allow_private: bool = False):
        self.worker_id = worker_id
        self.path = path
        self.poll_interval = poll_interval
        self.allow_private = allow_private
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return

        def run():
            try:
                worker_service.run_with_process_lease(
                    self.worker_id, stop_event=self._stop,
                    poll_interval=self.poll_interval, path=self.path,
                    allow_private=self.allow_private,
                )
            except worker_runtime.WorkerAlreadyRunning:
                log.info("A separate TransferIQ worker already owns the process lease")
            except Exception:
                log.error("Embedded TransferIQ worker stopped unexpectedly")

        self._stop.clear()
        self._thread = threading.Thread(target=run, name="transferiq-worker", daemon=True)
        self._thread.start()

    def stop(self, *, timeout: float = 5.0) -> bool:
        self._stop.set()
        if self._thread is None:
            return True
        self._thread.join(timeout=max(0.0, timeout))
        stopped = not self._thread.is_alive()
        if not stopped:
            log.warning("TransferIQ worker is still finishing its current job during shutdown")
        return stopped

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()
