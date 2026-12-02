from __future__ import annotations
import sqlite3
import sys
import threading
import time
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from handle_registry import DatabaseHandleRegistry, HandleQuiescenceTimeout, HandleRegistryError
from promotion import PromotionError, active_database, promote_database, recover_interrupted_promotion
from restore_coordinator import RestoreCoordinator, RestoreCoordinationError

def make_db(path: Path, value: str) -> None:
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE marker(value TEXT NOT NULL)")
        connection.execute("INSERT INTO marker VALUES (?)", (value,))

def read_marker(path: Path) -> str:
    with sqlite3.connect(path) as connection:
        return connection.execute("SELECT value FROM marker ORDER BY rowid LIMIT 1").fetchone()[0]

def test_open_handle_stays_attached_to_retired_database_after_pointer_switch(tmp_path: Path) -> None:
    root, old_source, new_source = tmp_path / "store", tmp_path / "old.sqlite", tmp_path / "new.sqlite"
    make_db(old_source, "old")
    make_db(new_source, "new")
    promote_database(root, "db-old", old_source)
    old_path = active_database(root)
    old_connection = sqlite3.connect(old_path)
    try:
        old_connection.execute("PRAGMA journal_mode=WAL")
        old_connection.execute("INSERT INTO marker VALUES ('write-from-old-handle')")
        assert Path(str(old_path) + "-wal").exists()
        # SHM may be created lazily; it remains paired with this database path.
        promote_database(root, "db-new", new_source)
        new_path = active_database(root)
        assert read_marker(new_path) == "new"
        old_connection.commit()
        assert old_connection.execute("SELECT value FROM marker WHERE value='write-from-old-handle'").fetchone()
        assert read_marker(new_path) == "new"
    finally:
        old_connection.close()

def test_quiescence_timeout_then_close_allows_promotion(tmp_path: Path) -> None:
    root, old_source, new_source = tmp_path / "store", tmp_path / "old.sqlite", tmp_path / "new.sqlite"
    make_db(old_source, "old")
    make_db(new_source, "new")
    promote_database(root, "db-old", old_source)
    registry = DatabaseHandleRegistry()
    with registry.connect(active_database(root)) as connection:
        with pytest.raises(HandleQuiescenceTimeout):
            with registry.quiesce(timeout=0.01):
                pytest.fail("quiescence passed with an open handle")
        assert registry.active_handles == 1
        assert connection.execute("SELECT value FROM marker").fetchone()[0] == "old"
    assert registry.active_handles == 0
    with registry.quiesce(timeout=0.5):
        assert registry.is_quiesced
        with pytest.raises(HandleRegistryError, match="new handles are blocked"):
            with registry.connect(active_database(root)):
                pass
        promote_database(root, "db-new", new_source, handle_registry=registry)
    assert read_marker(active_database(root)) == "new"

def test_promotion_rejects_missing_quiescence_when_registry_is_supplied(tmp_path: Path) -> None:
    root, old_source, new_source = tmp_path / "store", tmp_path / "old.sqlite", tmp_path / "new.sqlite"
    make_db(old_source, "old")
    make_db(new_source, "new")
    promote_database(root, "db-old", old_source)
    registry = DatabaseHandleRegistry()
    with pytest.raises(PromotionError, match="quiescence"):
        promote_database(root, "db-new", new_source, handle_registry=registry)
    assert read_marker(active_database(root)) == "old"

def test_quiescence_waits_for_handle_close_and_blocks_new_handles(tmp_path: Path) -> None:
    database = tmp_path / "db.sqlite"
    make_db(database, "value")
    registry = DatabaseHandleRegistry()
    opened, release = threading.Event(), threading.Event()
    def hold_handle() -> None:
        with registry.connect(database) as connection:
            assert connection.execute("SELECT value FROM marker").fetchone()[0] == "value"
            opened.set()
            release.wait(2)
    worker = threading.Thread(target=hold_handle)
    worker.start()
    assert opened.wait(2)
    outcome = []
    def request_quiescence() -> None:
        with registry.quiesce(timeout=1):
            outcome.append("quiesced")
    waiter = threading.Thread(target=request_quiescence)
    waiter.start()
    time.sleep(0.05)
    with pytest.raises(HandleRegistryError, match="new handles are blocked"):
        with registry.connect(database):
            pass
    release.set()
    worker.join(2)
    waiter.join(2)
    assert not worker.is_alive() and not waiter.is_alive()
    assert outcome == ["quiesced"]


def _start_sqlite_worker(database: Path, ready: Path, shutdown: Path, code: str):
    import os
    import subprocess
    import sys
    env = os.environ.copy()
    return subprocess.Popen(
        [sys.executable, "-c", code, str(database), str(ready), str(shutdown)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env,
    )

def _wait_for_file(path: Path, process, timeout: float = 10) -> None:
    deadline = time.monotonic() + timeout
    while not path.exists() and time.monotonic() < deadline:
        if process.poll() is not None:
            stdout, stderr = process.communicate()
            pytest.fail(f"SQLite worker exited early: {stdout} {stderr}")
        time.sleep(0.025)
    assert path.exists(), "SQLite worker did not reach its synchronization point"

def test_separate_worker_process_can_write_to_retired_database_after_pointer_switch(tmp_path: Path) -> None:
    root, old_source, new_source = tmp_path / "store", tmp_path / "old.sqlite", tmp_path / "new.sqlite"
    make_db(old_source, "old")
    make_db(new_source, "new")
    promote_database(root, "db-old", old_source)
    old_path = active_database(root)
    ready, shutdown = tmp_path / "worker-ready", tmp_path / "worker-stop"
    worker_code = """
import sqlite3, sys, time
from pathlib import Path
database, ready, shutdown = map(Path, sys.argv[1:4])
connection = sqlite3.connect(database)
connection.execute("PRAGMA journal_mode=WAL")
connection.execute("INSERT INTO marker VALUES (?)", ("worker-started",))
connection.commit()
ready.write_text("ready")
while not shutdown.exists():
    time.sleep(0.02)
connection.execute("INSERT INTO marker VALUES ('late-worker-write')")
connection.commit()
connection.close()
"""
    worker = _start_sqlite_worker(old_path, ready, shutdown, worker_code)
    try:
        _wait_for_file(ready, worker)
        assert Path(str(old_path) + "-wal").exists()
        promote_database(root, "db-new", new_source)
        assert read_marker(active_database(root)) == "new"
        shutdown.write_text("stop")
        stdout, stderr = worker.communicate(timeout=10)
        assert worker.returncode == 0, f"worker failed: {stdout} {stderr}"
        assert read_marker(old_path) == "old"
        with sqlite3.connect(old_path) as connection:
            assert connection.execute(
                "SELECT value FROM marker WHERE value='late-worker-write'"
            ).fetchone()
        assert read_marker(active_database(root)) == "new"
    finally:
        if worker.poll() is None:
            worker.kill()
            worker.wait(timeout=10)

def test_cooperative_worker_shutdown_closes_handle_before_restore_promotion(tmp_path: Path) -> None:
    root, old_source, new_source = tmp_path / "store", tmp_path / "old.sqlite", tmp_path / "new.sqlite"
    make_db(old_source, "old")
    make_db(new_source, "new")
    promote_database(root, "db-old", old_source)
    old_path = active_database(root)
    ready, shutdown = tmp_path / "worker-ready", tmp_path / "worker-stop"
    worker_code = """
import sqlite3, sys, time
from pathlib import Path
database, ready, shutdown = map(Path, sys.argv[1:4])
connection = sqlite3.connect(database)
connection.execute("PRAGMA journal_mode=WAL")
connection.execute("INSERT INTO marker VALUES ('worker-checkpoint')")
connection.commit()
ready.write_text("ready")
while not shutdown.exists():
    time.sleep(0.02)
connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
connection.close()
"""
    worker = _start_sqlite_worker(old_path, ready, shutdown, worker_code)
    try:
        _wait_for_file(ready, worker)
        shutdown.write_text("stop")
        stdout, stderr = worker.communicate(timeout=10)
        assert worker.returncode == 0, f"worker failed: {stdout} {stderr}"
        # The worker process has exited and SQLite has closed its WAL handle.
        with sqlite3.connect(old_path) as connection:
            assert connection.execute(
                "SELECT value FROM marker WHERE value='worker-checkpoint'"
            ).fetchone()
        promote_database(root, "db-new", new_source)
        assert read_marker(active_database(root)) == "new"
    finally:
        if worker.poll() is None:
            worker.kill()
            worker.wait(timeout=10)


def test_killed_worker_leaves_recoverable_wal_and_restore_does_not_delete_sidecars(tmp_path: Path) -> None:
    import subprocess
    root, old_source, new_source = tmp_path / "store", tmp_path / "old.sqlite", tmp_path / "new.sqlite"
    make_db(old_source, "old")
    make_db(new_source, "new")
    promote_database(root, "db-old", old_source)
    old_path = active_database(root)
    ready = tmp_path / "wal-ready"
    worker_code = """
import sqlite3, sys, time
from pathlib import Path
database, ready = map(Path, sys.argv[1:3])
connection = sqlite3.connect(database)
connection.execute("PRAGMA journal_mode=WAL")
connection.execute("PRAGMA wal_autocheckpoint=0")
connection.execute("INSERT INTO marker VALUES (?)", ("committed-before-crash",))
connection.commit()
assert Path(str(database) + "-wal").exists()
ready.write_text("committed", encoding="utf-8")
while True:
    time.sleep(1)
"""
    worker = subprocess.Popen(
        [sys.executable, "-c", worker_code, str(old_path), str(ready)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        _wait_for_file(ready, worker)
        wal_path = Path(str(old_path) + "-wal")
        shm_path = Path(str(old_path) + "-shm")
        assert wal_path.exists() and wal_path.stat().st_size > 0
        assert shm_path.exists()
        worker.kill()
        worker.wait(timeout=10)
        assert wal_path.exists()
        recovered = recover_interrupted_promotion(root)
        assert recovered == old_path
        with sqlite3.connect(recovered) as connection:
            values = {row[0] for row in connection.execute("SELECT value FROM marker")}
        assert "old" in values
        assert "committed-before-crash" in values
        promote_database(root, "db-new", new_source)
        assert read_marker(active_database(root)) == "new"
    finally:
        if worker.poll() is None:
            worker.kill()
            worker.wait(timeout=10)
        if worker.stdout:
            worker.stdout.close()
        if worker.stderr:
            worker.stderr.close()


def test_restore_coordinator_serializes_worker_shutdown_handle_close_and_promotion(tmp_path: Path) -> None:
    import subprocess
    from engine_lock import EngineFileLock
    from restore_coordinator import RestoreCoordinator
    root, old_source, new_source = tmp_path / "store", tmp_path / "old.sqlite", tmp_path / "new.sqlite"
    make_db(old_source, "old")
    make_db(new_source, "new")
    promote_database(root, "db-old", old_source)
    old_path = active_database(root)
    ready, shutdown = tmp_path / "worker-ready", tmp_path / "worker-stop"
    worker_code = """
import sqlite3, sys, time
from pathlib import Path
database, ready, shutdown = map(Path, sys.argv[1:4])
connection = sqlite3.connect(database)
connection.execute("PRAGMA journal_mode=WAL")
connection.execute("PRAGMA wal_autocheckpoint=0")
connection.execute("INSERT INTO marker VALUES (?)", ("worker-durable-write",))
connection.commit()
ready.write_text("ready")
while not shutdown.exists():
    time.sleep(0.02)
connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
connection.close()
"""
    worker = subprocess.Popen(
        [sys.executable, "-c", worker_code, str(old_path), str(ready), str(shutdown)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    registry = DatabaseHandleRegistry()
    coordinator = RestoreCoordinator(tmp_path / "engine.lock", registry)
    try:
        _wait_for_file(ready, worker)
        assert Path(str(old_path) + "-wal").exists()
        def stop_workers(timeout: float) -> bool:
            shutdown.write_text("stop", encoding="utf-8")
            try:
                stdout, stderr = worker.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                return False
            assert worker.returncode == 0, f"worker failed: {stdout} {stderr}"
            return True
        def handles_closed(timeout: float) -> bool:
            return worker.poll() is not None
        promoted = coordinator.restore(
            root, "db-new", new_source,
            stop_workers=stop_workers,
            wait_external_handles_closed=handles_closed,
            timeout=5,
        )
        assert promoted == active_database(root)
        assert read_marker(promoted) == "new"
        with sqlite3.connect(old_path) as connection:
            assert connection.execute(
                "SELECT value FROM marker WHERE value='worker-durable-write'"
            ).fetchone()
    finally:
        if worker.poll() is None:
            worker.kill()
            worker.wait(timeout=10)
        if worker.stdout:
            worker.stdout.close()
        if worker.stderr:
            worker.stderr.close()

def test_restore_coordinator_fails_closed_when_worker_shutdown_is_not_confirmed(tmp_path: Path) -> None:
    root, old_source, new_source = tmp_path / "store", tmp_path / "old.sqlite", tmp_path / "new.sqlite"
    make_db(old_source, "old")
    make_db(new_source, "new")
    promote_database(root, "db-old", old_source)
    registry = DatabaseHandleRegistry()
    coordinator = RestoreCoordinator(tmp_path / "engine.lock", registry)
    with pytest.raises(RestoreCoordinationError, match="worker shutdown"):
        coordinator.restore(
            root, "db-new", new_source,
            stop_workers=lambda timeout: False,
            wait_external_handles_closed=lambda timeout: True,
            timeout=1,
        )
    assert read_marker(active_database(root)) == "old"


def test_active_database_remains_valid_after_live_wal_writes_and_checkpoint(tmp_path: Path) -> None:
    root, source = tmp_path / "store", tmp_path / "initial.sqlite"
    make_db(source, "initial")
    live = promote_database(root, "db-live", source)
    connection = sqlite3.connect(live)
    try:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("INSERT INTO marker VALUES ('normal-live-write')")
        connection.commit()
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        connection.close()
    # The activation digest is not a checksum of the mutable live database.
    assert active_database(root) == live
    with sqlite3.connect(live) as connection:
        assert connection.execute(
            "SELECT value FROM marker WHERE value='normal-live-write'"
        ).fetchone()


def test_restore_coordinator_does_not_stop_workers_until_engine_lock_is_acquired(tmp_path: Path) -> None:
    from engine_lock import EngineFileLock
    root, old_source, new_source = tmp_path / "store", tmp_path / "old.sqlite", tmp_path / "new.sqlite"
    make_db(old_source, "old")
    make_db(new_source, "new")
    promote_database(root, "db-old", old_source)
    lock_path = tmp_path / "engine.lock"
    coordinator = RestoreCoordinator(lock_path, DatabaseHandleRegistry())
    stop_called = []
    with EngineFileLock(lock_path, timeout=1):
        with pytest.raises(RestoreCoordinationError, match="engine restore lock"):
            coordinator.restore(
                root, "db-new", new_source,
                stop_workers=lambda timeout: stop_called.append(True) or True,
                wait_external_handles_closed=lambda timeout: True,
                timeout=0.05,
            )
    assert stop_called == []
    assert read_marker(active_database(root)) == "old"


def test_restore_coordinator_refuses_promotion_when_external_handles_remain(tmp_path: Path) -> None:
    root, old_source, new_source = tmp_path / "store", tmp_path / "old.sqlite", tmp_path / "new.sqlite"
    make_db(old_source, "old")
    make_db(new_source, "new")
    promote_database(root, "db-old", old_source)
    coordinator = RestoreCoordinator(tmp_path / "engine.lock", DatabaseHandleRegistry())
    with pytest.raises(RestoreCoordinationError, match="external database handles"):
        coordinator.restore(
            root, "db-new", new_source,
            stop_workers=lambda timeout: True,
            wait_external_handles_closed=lambda timeout: False,
            timeout=1,
        )
    assert read_marker(active_database(root)) == "old"


def test_wal_checkpoint_truncate_waits_for_reader_handle_to_close(tmp_path: Path) -> None:
    database = tmp_path / "checkpoint.sqlite"
    make_db(database, "initial")
    writer = sqlite3.connect(database, timeout=0.1)
    reader = sqlite3.connect(database, timeout=0.1)
    try:
        assert writer.execute("PRAGMA journal_mode=WAL").fetchone()[0].lower() == "wal"
        writer.execute("PRAGMA wal_autocheckpoint=0")
        reader.execute("BEGIN")
        assert reader.execute("SELECT value FROM marker").fetchone()[0] == "initial"
        writer.execute("INSERT INTO marker VALUES (?)", ("after-reader-snapshot",))
        writer.commit()
        blocked = writer.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        assert blocked[0] == 1, f"checkpoint unexpectedly unblocked with reader open: {blocked}"
        assert reader.execute("SELECT value FROM marker WHERE value='after-reader-snapshot'").fetchone() is None
        reader.rollback()
        reader.close()
        completed = writer.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        assert completed[0] == 0, f"checkpoint remained busy after reader closed: {completed}"
        assert completed[1] == completed[2]
    finally:
        try:
            reader.close()
        except sqlite3.Error:
            pass
        writer.close()
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT value FROM marker WHERE value='after-reader-snapshot'").fetchone()


def test_unconfirmed_worker_exit_blocks_promotion_and_preserves_committed_wal(tmp_path: Path) -> None:
    import subprocess
    root, old_source, new_source = tmp_path / "store", tmp_path / "old.sqlite", tmp_path / "new.sqlite"
    make_db(old_source, "old")
    make_db(new_source, "new")
    promote_database(root, "db-old", old_source)
    old_path = active_database(root)
    ready = tmp_path / "shutdown-boundary-ready"
    worker_code = """
import sqlite3, sys, time
from pathlib import Path
database, ready = map(Path, sys.argv[1:3])
connection = sqlite3.connect(database)
connection.execute("PRAGMA journal_mode=WAL")
connection.execute("PRAGMA wal_autocheckpoint=0")
connection.execute("INSERT INTO marker VALUES ('committed-before-shutdown')") 
connection.commit()
ready.write_text("ready", encoding="utf-8")
while True:
    time.sleep(1)
"""
    worker = subprocess.Popen(
        [sys.executable, "-c", worker_code, str(old_path), str(ready)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    coordinator = RestoreCoordinator(tmp_path / "engine.lock", DatabaseHandleRegistry())
    try:
        _wait_for_file(ready, worker)
        wal_path = Path(str(old_path) + "-wal")
        assert wal_path.exists() and wal_path.stat().st_size > 0

        def shutdown_not_confirmed(timeout: float) -> bool:
            worker.kill()
            worker.wait(timeout=10)
            return False

        with pytest.raises(RestoreCoordinationError, match="worker shutdown"):
            coordinator.restore(
                root, "db-new", new_source,
                stop_workers=shutdown_not_confirmed,
                wait_external_handles_closed=lambda timeout: True,
                timeout=2,
            )

        assert active_database(root) == old_path
        recovered = recover_interrupted_promotion(root)
        assert recovered == old_path
        with sqlite3.connect(recovered) as connection:
            values = {row[0] for row in connection.execute("SELECT value FROM marker")}
        assert "old" in values
        assert "committed-before-shutdown" in values
    finally:
        if worker.poll() is None:
            worker.kill()
            worker.wait(timeout=10)
        if worker.stdout:
            worker.stdout.close()
        if worker.stderr:
            worker.stderr.close()


@pytest.mark.parametrize("interrupt_at", ["after_pointer", "after_version_publish"])
def test_restore_journal_recovery_is_idempotent_across_restarts(
    tmp_path: Path, interrupt_at: str
) -> None:
    root, old_source, new_source = tmp_path / "store", tmp_path / "old.sqlite", tmp_path / "new.sqlite"
    make_db(old_source, "old")
    make_db(new_source, "new")
    promote_database(root, "db-old", old_source)

    with pytest.raises(RuntimeError, match="injected interruption"):
        promote_database(root, "db-new", new_source, interrupt_at=interrupt_at)

    # Repeated startup recovery must converge on the same verified active DB.
    first = recover_interrupted_promotion(root)
    second = recover_interrupted_promotion(root)
    third = recover_interrupted_promotion(root)
    assert first == second == third == active_database(root)
    expected = "new" if interrupt_at == "after_pointer" else "old"
    assert read_marker(first) == expected


def test_restore_journal_recovers_after_pointer_swap_before_complete_with_wal_sidecars(
    tmp_path: Path,
) -> None:
    root, old_source, new_source = tmp_path / "store", tmp_path / "old.sqlite", tmp_path / "new.sqlite"
    make_db(old_source, "old")
    make_db(new_source, "new")
    promote_database(root, "db-old", old_source)
    old_path = active_database(root)

    # Leave committed WAL data on the old version, as can happen immediately
    # before a restore process is terminated at the promotion boundary.
    connection = sqlite3.connect(old_path)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA wal_autocheckpoint=0")
    connection.execute("INSERT INTO marker VALUES ('old-version-wal-commit')")
    connection.commit()
    wal_path = Path(str(old_path) + "-wal")
    assert wal_path.exists() and wal_path.stat().st_size > 0

    try:
        with pytest.raises(RuntimeError, match="after active pointer swap"):
            promote_database(root, "db-new", new_source, interrupt_at="after_pointer")

        new_path = recover_interrupted_promotion(root)
        assert new_path == active_database(root)
        assert read_marker(new_path) == "new"
        # Recovery does not unlink the retired DB's WAL/SHM while its handle is open.
        assert wal_path.exists()
        assert connection.execute(
            "SELECT value FROM marker WHERE value='old-version-wal-commit'"
        ).fetchone()
    finally:
        connection.close()


def test_shutdown_request_timeout_does_not_treat_live_worker_as_stopped(tmp_path: Path) -> None:
    import subprocess
    root, old_source, new_source = tmp_path / "store", tmp_path / "old.sqlite", tmp_path / "new.sqlite"
    make_db(old_source, "old")
    make_db(new_source, "new")
    promote_database(root, "db-old", old_source)
    old_path = active_database(root)
    ready, shutdown = tmp_path / "request-ready", tmp_path / "request-stop"
    worker_code = """
import sqlite3, sys, time
from pathlib import Path
database, ready, shutdown = map(Path, sys.argv[1:4])
connection = sqlite3.connect(database)
connection.execute("PRAGMA journal_mode=WAL")
connection.execute("INSERT INTO marker VALUES ('worker-still-running')")
connection.commit()
ready.write_text("ready", encoding="utf-8")
while not shutdown.exists():
    time.sleep(0.02)
connection.close()
"""
    worker = subprocess.Popen(
        [sys.executable, "-c", worker_code, str(old_path), str(ready), str(shutdown)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    coordinator = RestoreCoordinator(tmp_path / "engine.lock", DatabaseHandleRegistry())
    try:
        _wait_for_file(ready, worker)
        with pytest.raises(RestoreCoordinationError, match="worker shutdown"):
            coordinator.restore(
                root, "db-new", new_source,
                stop_workers=lambda timeout: False,
                wait_external_handles_closed=lambda timeout: worker.poll() is not None,
                timeout=0.1,
            )
        assert worker.poll() is None
        assert active_database(root) == old_path
        shutdown.write_text("stop", encoding="utf-8")
        stdout, stderr = worker.communicate(timeout=10)
        assert worker.returncode == 0, f"worker failed: {stdout} {stderr}"
    finally:
        if worker.poll() is None:
            worker.kill()
            worker.wait(timeout=10)
        if worker.stdout:
            worker.stdout.close()
        if worker.stderr:
            worker.stderr.close()


def test_worker_exit_with_external_reader_blocks_restore_until_wal_can_checkpoint(
    tmp_path: Path,
) -> None:
    import subprocess
    root, old_source, new_source = tmp_path / "store", tmp_path / "old.sqlite", tmp_path / "new.sqlite"
    make_db(old_source, "old")
    make_db(new_source, "new")
    promote_database(root, "db-old", old_source)
    old_path = active_database(root)
    ready, shutdown = tmp_path / "exit-ready", tmp_path / "exit-stop"
    worker_code = """
import sqlite3, sys, time
from pathlib import Path
database, ready, shutdown = map(Path, sys.argv[1:4])
connection = sqlite3.connect(database)
connection.execute("PRAGMA journal_mode=WAL")
connection.execute("PRAGMA wal_autocheckpoint=0")
connection.execute("INSERT INTO marker VALUES ('worker-commit-before-exit')")
connection.commit()
ready.write_text("ready", encoding="utf-8")
while not shutdown.exists():
    time.sleep(0.02)
connection.close()
"""
    worker = subprocess.Popen(
        [sys.executable, "-c", worker_code, str(old_path), str(ready), str(shutdown)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    reader = sqlite3.connect(old_path, timeout=0.1)
    coordinator = RestoreCoordinator(tmp_path / "engine.lock", DatabaseHandleRegistry())
    try:
        _wait_for_file(ready, worker)
        reader.execute("BEGIN")
        assert reader.execute("SELECT value FROM marker").fetchone()[0] == "old"
        shutdown.write_text("stop", encoding="utf-8")
        stdout, stderr = worker.communicate(timeout=10)
        assert worker.returncode == 0, f"worker failed: {stdout} {stderr}"
        wal_path = Path(str(old_path) + "-wal")
        assert wal_path.exists() and wal_path.stat().st_size > 0

        with pytest.raises(RestoreCoordinationError, match="external database handles"):
            coordinator.restore(
                root, "db-new", new_source,
                stop_workers=lambda timeout: True,
                wait_external_handles_closed=lambda timeout: False,
                timeout=1,
            )
        assert active_database(root) == old_path

        reader.rollback()
        reader.close()
        promoted = coordinator.restore(
            root, "db-new", new_source,
            stop_workers=lambda timeout: True,
            wait_external_handles_closed=lambda timeout: True,
            timeout=1,
        )
        assert read_marker(promoted) == "new"
        with sqlite3.connect(old_path) as connection:
            assert connection.execute(
                "SELECT value FROM marker WHERE value='worker-commit-before-exit'"
            ).fetchone()
    finally:
        try:
            reader.close()
        except sqlite3.Error:
            pass
        if worker.poll() is None:
            worker.kill()
            worker.wait(timeout=10)
        if worker.stdout:
            worker.stdout.close()
        if worker.stderr:
            worker.stderr.close()



def test_restore_coordinator_checkpoints_active_wal_after_worker_shutdown(tmp_path: Path) -> None:
    root, old_source, new_source = tmp_path / "store", tmp_path / "old.sqlite", tmp_path / "new.sqlite"
    make_db(old_source, "old")
    make_db(new_source, "new")
    promote_database(root, "db-old", old_source)
    old_path = active_database(root)
    with sqlite3.connect(old_path) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA wal_autocheckpoint=0")
        connection.execute("INSERT INTO marker VALUES ('committed-before-restore')")
        connection.commit()
    wal_path = Path(str(old_path) + "-wal")
    assert wal_path.exists() and wal_path.stat().st_size > 0

    coordinator = RestoreCoordinator(tmp_path / "engine.lock", DatabaseHandleRegistry())
    promoted = coordinator.restore(
        root, "db-new", new_source,
        stop_workers=lambda timeout: True,
        wait_external_handles_closed=lambda timeout: True,
        timeout=2,
    )
    assert read_marker(promoted) == "new"
    # The coordinator itself performs and verifies the old generation's
    # TRUNCATE checkpoint before it changes the active pointer.
    with sqlite3.connect(old_path) as connection:
        assert connection.execute(
            "SELECT value FROM marker WHERE value='committed-before-restore'"
        ).fetchone()


def test_restore_coordinator_fails_closed_when_checkpoint_is_still_busy(tmp_path: Path) -> None:
    root, old_source, new_source = tmp_path / "store", tmp_path / "old.sqlite", tmp_path / "new.sqlite"
    make_db(old_source, "old")
    make_db(new_source, "new")
    promote_database(root, "db-old", old_source)
    old_path = active_database(root)
    writer = sqlite3.connect(old_path, timeout=0.1)
    reader = sqlite3.connect(old_path, timeout=0.1)
    try:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("PRAGMA wal_autocheckpoint=0")
        reader.execute("BEGIN")
        assert reader.execute("SELECT value FROM marker").fetchone()[0] == "old"
        writer.execute("INSERT INTO marker VALUES ('pending-checkpoint')")
        writer.commit()

        coordinator = RestoreCoordinator(tmp_path / "engine.lock", DatabaseHandleRegistry())
        with pytest.raises(RestoreCoordinationError, match="checkpoint was incomplete"):
            coordinator.restore(
                root, "db-new", new_source,
                stop_workers=lambda timeout: True,
                # Deliberately simulate an incorrect supervisor acknowledgement:
                # the real SQLite checkpoint must independently catch the reader.
                wait_external_handles_closed=lambda timeout: True,
                timeout=0.1,
            )
        assert active_database(root) == old_path
        assert writer.execute(
            "SELECT value FROM marker WHERE value='pending-checkpoint'"
        ).fetchone()
        reader.rollback()
        reader.close()

        promoted = coordinator.restore(
            root, "db-new", new_source,
            stop_workers=lambda timeout: True,
            wait_external_handles_closed=lambda timeout: True,
            timeout=2,
        )
        assert read_marker(promoted) == "new"
    finally:
        reader.close()
        writer.close()


def test_interruption_after_verified_checkpoint_keeps_old_generation_and_recovers(
    tmp_path: Path,
) -> None:
    root, old_source, new_source = tmp_path / "store", tmp_path / "old.sqlite", tmp_path / "new.sqlite"
    make_db(old_source, "old")
    make_db(new_source, "new")
    promote_database(root, "db-old", old_source)
    old_path = active_database(root)
    with sqlite3.connect(old_path) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA wal_autocheckpoint=0")
        connection.execute("INSERT INTO marker VALUES ('checkpointed-before-interruption')")
        connection.commit()

    coordinator = RestoreCoordinator(tmp_path / "engine.lock", DatabaseHandleRegistry())
    def interrupt_after_checkpoint() -> None:
        raise RuntimeError("simulated process interruption after verified checkpoint")

    with pytest.raises(RuntimeError, match="after verified checkpoint"):
        coordinator.restore(
            root, "db-new", new_source,
            stop_workers=lambda timeout: True,
            wait_external_handles_closed=lambda timeout: True,
            timeout=2,
            after_checkpoint=interrupt_after_checkpoint,
        )

    assert active_database(root) == old_path
    assert read_marker(old_path) == "old"
    with sqlite3.connect(old_path) as connection:
        assert connection.execute(
            "SELECT value FROM marker WHERE value='checkpointed-before-interruption'"
        ).fetchone()

    recovered = recover_interrupted_promotion(root)
    assert recovered == old_path
    assert read_marker(recovered) == "old"

    promoted = coordinator.restore(
        root, "db-new", new_source,
        stop_workers=lambda timeout: True,
        wait_external_handles_closed=lambda timeout: True,
        timeout=2,
    )
    assert read_marker(promoted) == "new"


def test_killed_process_after_verified_checkpoint_recovers_old_generation(
    tmp_path: Path,
) -> None:
    import subprocess
    root, old_source, new_source = tmp_path / "store", tmp_path / "old.sqlite", tmp_path / "new.sqlite"
    make_db(old_source, "old")
    make_db(new_source, "new")
    promote_database(root, "db-old", old_source)
    old_path = active_database(root)
    with sqlite3.connect(old_path) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA wal_autocheckpoint=0")
        connection.execute("INSERT INTO marker VALUES ('committed-before-kill')")
        connection.commit()

    signal = tmp_path / "checkpoint-complete"
    child_code = """
import sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from handle_registry import DatabaseHandleRegistry
from restore_coordinator import RestoreCoordinator
root, candidate, lock, signal = map(Path, sys.argv[2:6])
def stop_workers(timeout): return True
def external_handles_closed(timeout): return True
def after_checkpoint():
    signal.write_text("checkpoint verified", encoding="utf-8")
    while True: time.sleep(1)
RestoreCoordinator(lock, DatabaseHandleRegistry()).restore(
    root, "db-new", candidate,
    stop_workers=stop_workers,
    wait_external_handles_closed=external_handles_closed,
    timeout=2,
    after_checkpoint=after_checkpoint,
)
"""
    source_root = Path(__file__).resolve().parents[1]
    child = subprocess.Popen(
        [sys.executable, "-c", child_code, str(source_root), str(root),
         str(new_source), str(tmp_path / "engine.lock"), str(signal)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        deadline = time.monotonic() + 15
        while not signal.exists() and time.monotonic() < deadline:
            if child.poll() is not None:
                stdout, stderr = child.communicate()
                pytest.fail(f"child exited before verified checkpoint: {stdout} {stderr}")
            time.sleep(0.05)
        assert signal.exists(), "child did not reach post-checkpoint boundary"
        child.kill()
        child.wait(timeout=10)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=10)
        if child.stdout:
            child.stdout.close()
        if child.stderr:
            child.stderr.close()

    recovered = recover_interrupted_promotion(root)
    assert recovered == old_path
    assert read_marker(recovered) == "old"
    with sqlite3.connect(recovered) as connection:
        assert connection.execute(
            "SELECT value FROM marker WHERE value='committed-before-kill'"
        ).fetchone()


def test_killed_worker_during_uncommitted_wal_transaction_recovers_committed_state_only(
    tmp_path: Path,
) -> None:
    import subprocess
    root, old_source, new_source = tmp_path / "store", tmp_path / "old.sqlite", tmp_path / "new.sqlite"
    make_db(old_source, "old")
    make_db(new_source, "new")
    promote_database(root, "db-old", old_source)
    old_path = active_database(root)
    ready = tmp_path / "inside-write-transaction"
    worker_code = """
import sqlite3, sys, time
from pathlib import Path
database, ready = map(Path, sys.argv[1:3])
connection = sqlite3.connect(database)
connection.execute("PRAGMA journal_mode=WAL")
connection.execute("PRAGMA wal_autocheckpoint=0")
connection.execute("INSERT INTO marker VALUES ('committed-before-active-transaction')")
connection.commit()
connection.execute("BEGIN IMMEDIATE")
connection.execute("INSERT INTO marker VALUES ('uncommitted-at-crash')")
ready.write_text("transaction open", encoding="utf-8")
while True:
    time.sleep(1)
"""
    worker = subprocess.Popen(
        [sys.executable, "-c", worker_code, str(old_path), str(ready)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        _wait_for_file(ready, worker)
        wal_path = Path(str(old_path) + "-wal")
        shm_path = Path(str(old_path) + "-shm")
        assert wal_path.exists() and wal_path.stat().st_size > 0
        assert shm_path.exists()
        worker.kill()
        worker.wait(timeout=10)

        # Startup validation must let SQLite recover its own DB/WAL/SHM state.
        # The application never unlinks one sidecar independently.
        recovered = recover_interrupted_promotion(root)
        assert recovered == old_path
        with sqlite3.connect(recovered) as connection:
            values = {row[0] for row in connection.execute("SELECT value FROM marker")}
        assert "old" in values
        assert "committed-before-active-transaction" in values
        assert "uncommitted-at-crash" not in values

        promoted = promote_database(root, "db-new", new_source)
        assert read_marker(promoted) == "new"
    finally:
        if worker.poll() is None:
            worker.kill()
            worker.wait(timeout=10)
        if worker.stdout:
            worker.stdout.close()
        if worker.stderr:
            worker.stderr.close()


def test_killed_coordinator_while_wal_checkpoint_is_blocked_by_reader_recovers_cleanly(
    tmp_path: Path,
) -> None:
    import subprocess
    root, old_source, new_source = tmp_path / "store", tmp_path / "old.sqlite", tmp_path / "new.sqlite"
    make_db(old_source, "old")
    make_db(new_source, "new")
    promote_database(root, "db-old", old_source)
    old_path = active_database(root)

    # Pin a WAL reader snapshot before a later committed write. TRUNCATE
    # checkpoint cannot complete while this reader remains open.
    reader = sqlite3.connect(old_path, timeout=0.1)
    reader.execute("PRAGMA journal_mode=WAL")
    reader.execute("BEGIN")
    assert reader.execute("SELECT value FROM marker").fetchone()[0] == "old"
    writer = sqlite3.connect(old_path, timeout=0.1)
    try:
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.execute("INSERT INTO marker VALUES ('committed-behind-reader')")
        writer.commit()
    finally:
        writer.close()

    wal_path = Path(str(old_path) + "-wal")
    shm_path = Path(str(old_path) + "-shm")
    assert wal_path.exists() and wal_path.stat().st_size > 0
    assert shm_path.exists()

    checkpoint_started = tmp_path / "checkpoint-started"
    checkpoint_finished = tmp_path / "checkpoint-finished"
    child_code = """
import sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from handle_registry import DatabaseHandleRegistry
from restore_coordinator import RestoreCoordinator
root, candidate, lock, started, finished = map(Path, sys.argv[2:7])
def before_checkpoint():
    started.write_text("entered checkpoint boundary", encoding="utf-8")
def after_checkpoint():
    finished.write_text("checkpoint returned", encoding="utf-8")
RestoreCoordinator(lock, DatabaseHandleRegistry()).restore(
    root, "db-new", candidate,
    stop_workers=lambda timeout: True,
    # Deliberately emulate a supervisor that missed the external reader.
    wait_external_handles_closed=lambda timeout: True,
    timeout=30,
    before_checkpoint=before_checkpoint,
    after_checkpoint=after_checkpoint,
)
"""
    source_root = Path(__file__).resolve().parents[1]
    child = subprocess.Popen(
        [sys.executable, "-c", child_code, str(source_root), str(root),
         str(new_source), str(tmp_path / "engine.lock"),
         str(checkpoint_started), str(checkpoint_finished)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        _wait_for_file(checkpoint_started, child, timeout=15)
        # Give SQLite time to enter its bounded busy wait behind the pinned
        # reader. It must not reach the post-checkpoint callback.
        time.sleep(0.4)
        assert child.poll() is None
        assert not checkpoint_finished.exists()
        child.kill()
        child.wait(timeout=10)
        assert wal_path.exists()
        assert shm_path.exists()

        # Startup validation is safe while the old reader is still open and
        # must not switch the active pointer or unlink its sidecars.
        recovered = recover_interrupted_promotion(root)
        assert recovered == old_path
        assert active_database(root) == old_path
        assert wal_path.exists() and shm_path.exists()

        reader.rollback()
        reader.close()
        with sqlite3.connect(old_path) as connection:
            values = {row[0] for row in connection.execute("SELECT value FROM marker")}
        assert "old" in values
        assert "committed-behind-reader" in values

        # Once the reader is gone, a fresh coordinator can checkpoint and
        # complete the restore. The engine lock was released by process death.
        coordinator = RestoreCoordinator(tmp_path / "engine.lock", DatabaseHandleRegistry())
        promoted = coordinator.restore(
            root, "db-new", new_source,
            stop_workers=lambda timeout: True,
            wait_external_handles_closed=lambda timeout: True,
            timeout=3,
        )
        assert read_marker(promoted) == "new"
    finally:
        try:
            reader.close()
        except sqlite3.Error:
            pass
        if child.poll() is None:
            child.kill()
            child.wait(timeout=10)
        if child.stdout:
            child.stdout.close()
        if child.stderr:
            child.stderr.close()


def test_restore_timeout_is_one_total_budget_across_all_stages(tmp_path: Path) -> None:
    import time
    root, old_source, new_source = tmp_path / "store", tmp_path / "old.sqlite", tmp_path / "new.sqlite"
    make_db(old_source, "old")
    make_db(new_source, "new")
    promote_database(root, "db-old", old_source)
    calls = []

    def slow_shutdown(timeout: float) -> bool:
        calls.append(("shutdown", timeout))
        time.sleep(0.07)
        return True

    def external_closed(timeout: float) -> bool:
        calls.append(("external", timeout))
        time.sleep(0.07)
        return True

    coordinator = RestoreCoordinator(tmp_path / "engine.lock", DatabaseHandleRegistry())
    with pytest.raises(RestoreCoordinationError, match="deadline expired"):
        coordinator.restore(
            root, "db-new", new_source,
            stop_workers=slow_shutdown,
            wait_external_handles_closed=external_closed,
            timeout=0.1,
        )
    assert [name for name, _ in calls] == ["shutdown", "external"]
    assert calls[1][1] < calls[0][1]
    assert read_marker(active_database(root)) == "old"


def test_close_error_still_releases_registry_accounting(tmp_path: Path, monkeypatch) -> None:
    class BrokenCloseConnection:
        def close(self) -> None:
            raise sqlite3.OperationalError("injected close failure")

    registry = DatabaseHandleRegistry()
    monkeypatch.setattr("handle_registry.sqlite3.connect", lambda *args, **kwargs: BrokenCloseConnection())
    with pytest.raises(sqlite3.OperationalError, match="injected close failure"):
        with registry.connect(tmp_path / "unused.sqlite"):
            pass

    assert registry.active_handles == 0
    with registry.quiesce(timeout=0.1):
        assert registry.is_quiesced
