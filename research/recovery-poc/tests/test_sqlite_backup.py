from __future__ import annotations

import sqlite3
from pathlib import Path


def test_online_backup_captures_committed_wal_data(tmp_path: Path) -> None:
    source_path = tmp_path / "live.sqlite"
    backup_path = tmp_path / "snapshot.sqlite"

    source = sqlite3.connect(source_path)
    try:
        assert source.execute("PRAGMA journal_mode=WAL").fetchone()[0].lower() == "wal"
        source.execute("PRAGMA wal_autocheckpoint=0")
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

        # Do not checkpoint before taking the snapshot. The Online Backup API
        # must include committed content held in the WAL.
        destination = sqlite3.connect(backup_path)
        try:
            source.backup(destination)
        finally:
            destination.close()
    finally:
        source.close()

    snapshot = sqlite3.connect(backup_path)
    try:
        assert snapshot.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert snapshot.execute("PRAGMA foreign_key_check").fetchall() == []
        assert snapshot.execute("SELECT COUNT(*) FROM child").fetchone() == (1,)
    finally:
        snapshot.close()
