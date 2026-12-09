"""Process-local SQLite handle registry for restore-quiescence experiments."""
from __future__ import annotations
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

class HandleRegistryError(RuntimeError):
    pass

class HandleQuiescenceTimeout(HandleRegistryError):
    pass

class DatabaseHandleRegistry:
    """Track registered connections and prevent new opens during quiescence."""
    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._active = 0
        self._accepting = True
        self._quiesced = False

    @property
    def active_handles(self) -> int:
        with self._condition:
            return self._active

    @property
    def is_quiesced(self) -> bool:
        with self._condition:
            return self._quiesced and self._active == 0 and not self._accepting

    @contextmanager
    def connect(self, database: str | Path, **kwargs) -> Iterator[sqlite3.Connection]:
        with self._condition:
            if not self._accepting:
                raise HandleRegistryError("database is quiescing; new handles are blocked")
            self._active += 1
        connection = None
        try:
            connection = sqlite3.connect(database, **kwargs)
            yield connection
        finally:
            try:
                if connection is not None:
                    connection.close()
            finally:
                # Release registry accounting even if SQLite close raises.
                with self._condition:
                    self._active -= 1
                    self._condition.notify_all()

    @contextmanager
    def quiesce(self, timeout: float) -> Iterator[None]:
        if timeout < 0:
            raise ValueError("timeout must be non-negative")
        deadline = time.monotonic() + timeout
        with self._condition:
            if self._quiesced or not self._accepting:
                raise HandleRegistryError("database quiescence is already in progress")
            self._accepting = False
            while self._active:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self._accepting = True
                    self._condition.notify_all()
                    raise HandleQuiescenceTimeout(f"{self._active} database handle(s) remained open")
                self._condition.wait(remaining)
            self._quiesced = True
        try:
            yield
        finally:
            with self._condition:
                self._quiesced = False
                self._accepting = True
                self._condition.notify_all()
