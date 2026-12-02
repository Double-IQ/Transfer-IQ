"""Small OS-held exclusive lock candidate for the recovery PoC.

The open file handle owns the lock. The file's existence or timestamp does not.
"""
from __future__ import annotations

import errno
import os
import stat
import time
from pathlib import Path
from types import TracebackType
from typing import Self

if os.name == "nt":
    import msvcrt
else:
    import fcntl




def _is_reparse_or_symlink(path: Path) -> bool:
    """Detect symbolic links and Windows reparse-point lock paths."""
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(metadata.st_mode):
        return True
    return bool(getattr(metadata, "st_file_attributes", 0) & 0x0400)



def _is_reparse_or_symlink(path: Path) -> bool:
    """Detect symbolic links and Windows reparse-point lock paths."""
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(metadata.st_mode):
        return True
    return bool(getattr(metadata, "st_file_attributes", 0) & 0x0400)


class LockTimeout(TimeoutError):
    """The lock was not acquired before the caller's deadline."""


class EngineFileLock:
    def __init__(self, path: str | Path, timeout: float = 5.0, poll_interval: float = 0.05):
        if timeout < 0 or poll_interval <= 0:
            raise ValueError("timeout must be non-negative and poll_interval positive")
        self.path = Path(path)
        self.timeout = timeout
        self.poll_interval = poll_interval
        self._file = None

    def acquire(self) -> Self:
        if self._file is not None:
            raise RuntimeError("lock object already acquired")
        fd = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            flags = os.O_CREAT | os.O_RDWR
            # Prevent a pre-existing symlink from redirecting the lock onto
            # an unrelated file on platforms that expose O_NOFOLLOW.
            flags |= getattr(os, "O_NOFOLLOW", 0)
            if _is_reparse_or_symlink(self.path):
                raise OSError("engine lock path must not be a symlink or reparse point")
            if _is_reparse_or_symlink(self.path):
                raise OSError("engine lock path must not be a symlink or reparse point")
            fd = os.open(self.path, flags, 0o600)
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise OSError("engine lock path is not a regular file")
            self._file = os.fdopen(fd, "r+b")
            fd = None
            if os.name == "nt":
                self._file.seek(0, os.SEEK_END)
                if self._file.tell() == 0:
                    self._file.write(b"\\0")
                    self._file.flush()

            deadline = time.monotonic() + self.timeout
            while True:
                try:
                    if os.name == "nt":
                        self._file.seek(0)
                        msvcrt.locking(self._file.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        fcntl.flock(self._file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    return self
                except OSError as exc:
                    retryable = (
                        exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK)
                        or getattr(exc, "winerror", None) in (33, 36)
                    )
                    if not retryable:
                        raise
                    if time.monotonic() >= deadline:
                        raise LockTimeout(
                            f"Timed out acquiring engine lock: {self.path.name}"
                        ) from exc
                    time.sleep(min(self.poll_interval, max(0.0, deadline - time.monotonic())))
        except BaseException:
            # acquire() has not returned, so its context manager cannot release this handle.
            # Close it for timeout, I/O error and cancellation alike.
            if fd is not None:
                os.close(fd)
            if self._file is not None:
                try:
                    self._file.close()
                finally:
                    self._file = None
            raise

    def release(self) -> None:
        if self._file is None:
            return
        try:
            if os.name == "nt":
                self._file.seek(0)
                msvcrt.locking(self._file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(self._file.fileno(), fcntl.LOCK_UN)
        finally:
            # Clear ownership even if closing the underlying descriptor raises.
            try:
                self._file.close()
            finally:
                self._file = None

    def __enter__(self) -> Self:
        return self.acquire()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.release()
