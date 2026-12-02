from __future__ import annotations

import os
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
from research.recovery_poc.engine_lock import EngineFileLock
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
