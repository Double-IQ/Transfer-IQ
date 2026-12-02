from __future__ import annotations
import sqlite3
import sys
import threading
import time
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from handle_registry import DatabaseHandleRegistry, HandleQuiescenceTimeout, HandleRegistryError
from promotion import PromotionError, active_database, promote_database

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
        assert Path(str(old_path) + "-wal").exists()
        # SHM may be created lazily; it remains paired with this database path.
        old_connection.execute("INSERT INTO marker VALUES ('write-from-old-handle')")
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
