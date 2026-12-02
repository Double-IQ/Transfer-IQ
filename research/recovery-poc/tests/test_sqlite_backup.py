from __future__ import annotations

import sqlite3
from pathlib import Path


def test_online_backup_captures_committed_wal_data(tmp_path: Path) -> None:
    source_path = tmp_path / "live.sqlite"
    backup_path = tmp_path / "snapshot.sqlite"

    source = sqlite3.connect(source_path)
    try:
        source.execute("PRAGMA journal_mode=WAL")
        source.execute("PRAGMA foreign_keys=ON")
        source.executescript(
            """
            CREATE TABLE parent(id INTEGER PRIMARY KEY);
            CREATE TABLE child(
                id INTEGER PRIMARY KEY,
                parent_id INTEGER NOT NULL REFERENCES parent(id)
            );
            INSERT INTO parent(id) VALUES (1);
            INSERT INTO child(id, parent_id) VALUES (10, 1);
            """
        )
        source.commit()

        # The backup API must include committed state even if it has not been
        # checkpointed into the main database file.
        assert source.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone() is not None
        with sqlite3.connect(backup_path) as destination:
            source.backup(destination)

    finally:
        source.close()

    with sqlite3.connect(backup_path) as snapshot:
        assert snapshot.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert snapshot.execute("PRAGMA foreign_key_check").fetchall() == []
        assert snapshot.execute("SELECT COUNT(*) FROM child").fetchone() == (1,)
