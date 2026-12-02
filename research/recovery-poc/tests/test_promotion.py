from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from promotion import PromotionError, active_database, promote_database, recover_interrupted_promotion


def make_database(path: Path, marker: str) -> None:
    connection = sqlite3.connect(path)
    try:
        connection.execute("CREATE TABLE marker(value TEXT NOT NULL)")
        connection.execute("INSERT INTO marker(value) VALUES (?)", (marker,))
        connection.commit()
    finally:
        connection.close()


def marker(path: Path) -> str:
    connection = sqlite3.connect(path)
    try:
        return connection.execute("SELECT value FROM marker").fetchone()[0]
    finally:
        connection.close()


def test_pointer_promotion_keeps_previous_version(tmp_path: Path) -> None:
    root = tmp_path / "store"
    first = tmp_path / "first.sqlite"
    second = tmp_path / "second.sqlite"
    make_database(first, "old")
    make_database(second, "new")

    promote_database(root, "db-one", first)
    old_live = active_database(root)
    assert marker(old_live) == "old"

    promote_database(root, "db-two", second)
    new_live = active_database(root)
    assert marker(new_live) == "new"
    assert old_live.exists()
    assert marker(root / "db-one" / "database.sqlite") == "old"


def test_interruption_before_pointer_swap_recovers_old_database(tmp_path: Path) -> None:
    root = tmp_path / "store"
    first = tmp_path / "first.sqlite"
    second = tmp_path / "second.sqlite"
    make_database(first, "old")
    make_database(second, "new")
    promote_database(root, "db-one", first)

    with pytest.raises(RuntimeError, match="before active pointer"):
        promote_database(root, "db-two", second, interrupt_at="before_pointer")

    recovered = recover_interrupted_promotion(root)
    assert marker(recovered) == "old"
    assert json.loads((root / "restore-journal.json").read_text())["phase"] == "CANDIDATE_VERIFIED"


def test_interruption_after_pointer_swap_finishes_new_database(tmp_path: Path) -> None:
    root = tmp_path / "store"
    first = tmp_path / "first.sqlite"
    second = tmp_path / "second.sqlite"
    make_database(first, "old")
    make_database(second, "new")
    promote_database(root, "db-one", first)

    with pytest.raises(RuntimeError, match="after active pointer"):
        promote_database(root, "db-two", second, interrupt_at="after_pointer")

    recovered = recover_interrupted_promotion(root)
    assert marker(recovered) == "new"
    assert json.loads((root / "restore-journal.json").read_text())["phase"] == "COMPLETE"


def test_corrupt_candidate_never_replaces_live_database(tmp_path: Path) -> None:
    root = tmp_path / "store"
    first = tmp_path / "first.sqlite"
    corrupt = tmp_path / "corrupt.sqlite"
    make_database(first, "old")
    corrupt.write_bytes(b"not a sqlite database")
    promote_database(root, "db-one", first)

    with pytest.raises((PromotionError, sqlite3.DatabaseError)):
        promote_database(root, "db-two", corrupt)

    assert marker(active_database(root)) == "old"


def test_tampered_active_pointer_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "store"
    first = tmp_path / "first.sqlite"
    make_database(first, "old")
    promote_database(root, "db-one", first)
    (root / "active.json").write_text('{"version":"db-one","sha256":"' + ("0" * 64) + '"}')

    with pytest.raises(PromotionError, match="digest mismatch"):
        active_database(root)
