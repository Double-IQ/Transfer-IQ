"""Orchestrate the isolated offline restore sequence.

This experiment assumes the caller's worker supervisor can stop every worker
and verify process exit. The OS lock serializes engine coordinators; it does
not magically stop worker processes that ignore the supervisor protocol.
"""
from __future__ import annotations

from pathlib import Path
import sqlite3
from typing import Callable

from engine_lock import EngineFileLock, LockTimeout
from promotion import active_database, promote_database


class RestoreCoordinationError(RuntimeError):
    pass


class RestoreCoordinator:
    def __init__(self, lock_path: str | Path, handle_registry) -> None:
        self.lock_path = Path(lock_path)
        self.handle_registry = handle_registry

    def restore(
        self,
        root: str | Path,
        version: str,
        candidate: str | Path,
        *,
        stop_workers: Callable[[float], bool],
        wait_external_handles_closed: Callable[[float], bool],
        timeout: float = 10.0,
        before_checkpoint: Callable[[], None] | None = None,
        after_checkpoint: Callable[[], None] | None = None,
    ) -> Path:
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        try:
            with EngineFileLock(self.lock_path, timeout=timeout):
                if not stop_workers(timeout):
                    raise RestoreCoordinationError("worker shutdown was not confirmed")
                if not wait_external_handles_closed(timeout):
                    raise RestoreCoordinationError("external database handles remain open")
                with self.handle_registry.quiesce(timeout=timeout):
                    if not self.handle_registry.is_quiesced:
                        raise RestoreCoordinationError("local database handles remain open")
                    # Verify the WAL checkpoint after every known handle closes.
                    live_database = active_database(root)
                    connection = None
                    try:
                        if before_checkpoint is not None:
                            before_checkpoint()
                        connection = sqlite3.connect(live_database, timeout=timeout)
                        checkpoint = connection.execute(
                            "PRAGMA wal_checkpoint(TRUNCATE)"
                        ).fetchone()
                    except sqlite3.Error as exc:
                        raise RestoreCoordinationError(
                            "active database WAL checkpoint failed"
                        ) from exc
                    finally:
                        if connection is not None:
                            connection.close()
                    if (checkpoint is None or checkpoint[0] != 0
                            or (checkpoint[1] >= 0 and checkpoint[2] != checkpoint[1])):
                        raise RestoreCoordinationError(
                            f"active database WAL checkpoint was incomplete: {checkpoint}"
                        )
                    # Deterministic fault-injection seam for the narrow interval
                    # after a verified checkpoint but before pointer promotion.
                    if after_checkpoint is not None:
                        after_checkpoint()
                    return promote_database(
                        root, version, candidate,
                        handle_registry=self.handle_registry,
                    )
        except LockTimeout as exc:
            raise RestoreCoordinationError("engine restore lock is already held") from exc
