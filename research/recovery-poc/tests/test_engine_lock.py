from __future__ import annotations

import os
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine_lock import EngineFileLock, LockTimeout


def test_lock_excludes_second_owner_and_releases_on_close(tmp_path: Path) -> None:
    path = tmp_path / "engine.lock"
    first = EngineFileLock(path, timeout=0.2).acquire()
    try:
        with pytest.raises(LockTimeout):
            EngineFileLock(path, timeout=0.15, poll_interval=0.01).acquire()
    finally:
        first.release()

    with EngineFileLock(path, timeout=0.5):
        pass


def test_os_releases_lock_after_owner_process_is_terminated(tmp_path: Path) -> None:
    path = tmp_path / "engine.lock"
    source_root = Path(__file__).resolve().parents[1]
    child_code = """
import sys, time
from engine_lock import EngineFileLock
lock = EngineFileLock(sys.argv[1], timeout=2).acquire()
print('LOCKED', flush=True)
time.sleep(60)
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(source_root) + os.pathsep + env.get("PYTHONPATH", "")
    child = subprocess.Popen(
        [sys.executable, "-c", child_code, str(path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    try:
        assert child.stdout is not None
        assert child.stdout.readline().strip() == "LOCKED"
        with pytest.raises(LockTimeout):
            EngineFileLock(path, timeout=0.15, poll_interval=0.01).acquire()
        child.terminate()
        child.wait(timeout=10)
        deadline = time.monotonic() + 5
        while True:
            try:
                with EngineFileLock(path, timeout=0.1):
                    break
            except LockTimeout:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.05)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=10)
        if child.stdout:
            child.stdout.close()
        if child.stderr:
            child.stderr.close()


def test_interrupted_acquire_closes_unowned_file_handle(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "engine.lock"
    lock = EngineFileLock(path, timeout=1)
    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt
    if os.name == "nt":
        monkeypatch.setattr("msvcrt.locking", interrupt)
    else:
        monkeypatch.setattr("fcntl.flock", interrupt)
    with pytest.raises(KeyboardInterrupt):
        lock.acquire()
    assert lock._file is None


def test_lock_object_can_be_reused_after_failed_acquire(tmp_path: Path) -> None:
    path = tmp_path / "engine.lock"
    held = EngineFileLock(path, timeout=0.2).acquire()
    contender = EngineFileLock(path, timeout=0.02, poll_interval=0.005)
    try:
        with pytest.raises(LockTimeout):
            contender.acquire()
        assert contender._file is None
    finally:
        held.release()
    with contender:
        assert contender._file is not None


@pytest.mark.skipif(os.name == "nt" or not hasattr(os, "O_NOFOLLOW"), reason="O_NOFOLLOW is not available")
def test_lock_rejects_symlink_path_without_touching_target(tmp_path: Path) -> None:
    target = tmp_path / "unrelated.txt"
    target.write_text("preserve me", encoding="utf-8")
    link = tmp_path / "engine.lock"
    link.symlink_to(target)

    with pytest.raises(OSError):
        EngineFileLock(link, timeout=0.1).acquire()
    assert target.read_text(encoding="utf-8") == "preserve me"


def test_lock_rejects_non_regular_existing_path(tmp_path: Path) -> None:
    import stat
    path = tmp_path / "engine.lock"
    path.mkdir()
    with pytest.raises(OSError):
        EngineFileLock(path, timeout=0.1).acquire()


def test_release_clears_lock_ownership_when_close_raises(tmp_path: Path) -> None:
    lock = EngineFileLock(tmp_path / "engine.lock").acquire()
    underlying = lock._file

    class CloseRaises:
        def fileno(self):
            return underlying.fileno()

        def seek(self, *args):
            return underlying.seek(*args)

        def close(self):
            underlying.close()
            raise OSError("injected close failure")

    lock._file = CloseRaises()
    with pytest.raises(OSError, match="injected close failure"):
        lock.release()
    assert lock._file is None

    # The OS lock is released despite the wrapper reporting a close error.
    with EngineFileLock(tmp_path / "engine.lock", timeout=0.2):
        pass


def test_failed_acquire_clears_ownership_even_if_close_raises(tmp_path: Path, monkeypatch) -> None:
    import engine_lock

    real_fdopen = os.fdopen

    class CloseRaises:
        def __init__(self, wrapped):
            self.wrapped = wrapped

        def fileno(self):
            return self.wrapped.fileno()

        def seek(self, *args):
            return self.wrapped.seek(*args)

        def tell(self):
            return self.wrapped.tell()

        def write(self, *args):
            return self.wrapped.write(*args)

        def flush(self):
            return self.wrapped.flush()

        def close(self):
            self.wrapped.close()
            raise OSError("injected acquisition cleanup failure")

    monkeypatch.setattr(engine_lock.os, "fdopen", lambda *a, **k: CloseRaises(real_fdopen(*a, **k)))
    if os.name == "nt":
        monkeypatch.setattr("msvcrt.locking", lambda *a, **k: (_ for _ in ()).throw(KeyboardInterrupt()))
    else:
        monkeypatch.setattr("fcntl.flock", lambda *a, **k: (_ for _ in ()).throw(KeyboardInterrupt()))

    lock = EngineFileLock(tmp_path / "engine.lock", timeout=0.2)
    with pytest.raises(OSError, match="injected acquisition cleanup failure"):
        lock.acquire()
    assert lock._file is None


def test_windows_reparse_attribute_is_rejected_for_lock_path(tmp_path: Path, monkeypatch) -> None:
    from types import SimpleNamespace
    import engine_lock

    path = tmp_path / "engine.lock"
    fake_stat = SimpleNamespace(st_mode=stat.S_IFREG, st_file_attributes=0x0400)
    monkeypatch.setattr(Path, "lstat", lambda self: fake_stat if self == path else Path.lstat(self))
    with pytest.raises(OSError, match="reparse point"):
        EngineFileLock(path).acquire()

def test_windows_reparse_attribute_is_rejected_for_lock_path(tmp_path: Path, monkeypatch) -> None:
    from types import SimpleNamespace

    path = tmp_path / "engine.lock"
    fake_stat = SimpleNamespace(st_mode=stat.S_IFREG, st_file_attributes=0x0400)
    real_lstat = Path.lstat
    monkeypatch.setattr(Path, "lstat", lambda self: fake_stat if self == path else real_lstat(self))
    with pytest.raises(OSError, match="reparse point"):
        EngineFileLock(path).acquire()
