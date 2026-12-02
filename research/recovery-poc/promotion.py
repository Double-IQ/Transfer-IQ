"""Experimental versioned SQLite database promotion using an atomic pointer.

The candidate and live database are kept in immutable version directories.
Only active.json is replaced atomically. This is a prototype, not a
production restore implementation or a guarantee for every filesystem.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from pathlib import Path
from typing import Callable


class PromotionError(RuntimeError):
    pass


def _fsync_directory(path: Path) -> None:
    # Directory fsync is available on many POSIX filesystems. Windows does
    # not expose the same portable Python operation; that limitation is
    # explicitly tested/documented rather than silently emulated.
    if os.name == "nt":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _validate_database(path: Path) -> None:
    if not path.is_file():
        raise PromotionError("candidate database is missing")
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        if connection.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise PromotionError("candidate integrity check failed")
        if connection.execute("PRAGMA foreign_key_check").fetchall():
            raise PromotionError("candidate foreign-key check failed")
    finally:
        connection.close()


def _atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=".pending-", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(value, stream, sort_keys=True, separators=(",", ":"))
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        _fsync_directory(path.parent)
    finally:
        if temporary.exists():
            temporary.unlink()


def _read_pointer(root: Path) -> dict:
    try:
        value = json.loads((root / "active.json").read_text(encoding="utf-8"))
        version = value["version"]
        digest = value["sha256"]
        if not isinstance(version, str) or not version.startswith("db-") or "/" in version or "\\" in version:
            raise ValueError("invalid version")
        if not isinstance(digest, str) or len(digest) != 64:
            raise ValueError("invalid digest")
        return value
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise PromotionError("active database pointer is missing or invalid") from exc


def active_database(root: str | Path) -> Path:
    root = Path(root)
    pointer = _read_pointer(root)
    database = root / pointer["version"] / "database.sqlite"
    _validate_database(database)
    if _digest(database) != pointer["sha256"]:
        raise PromotionError("active database digest mismatch")
    return database


def promote_database(
    root: str | Path,
    version: str,
    candidate: str | Path,
    *,
    interrupt_at: str | None = None,
) -> Path:
    """Promote a pre-staged immutable candidate; interruption hooks are test-only."""
    root = Path(root)
    candidate = Path(candidate)
    if not version.startswith("db-") or "/" in version or "\\" in version:
        raise PromotionError("invalid version identifier")
    root.mkdir(parents=True, exist_ok=True)
    versions = root / version
    if versions.exists():
        raise PromotionError("version directory already exists")

    _validate_database(candidate)
    digest = _digest(candidate)
    versions.mkdir()
    staged = versions / "database.sqlite"
    shutil.copyfile(candidate, staged)
    with staged.open("rb+") as stream:
        os.fsync(stream.fileno())
    _validate_database(staged)
    if _digest(staged) != digest:
        raise PromotionError("staged candidate digest mismatch")
    _fsync_directory(versions)
    _atomic_json(root / "restore-journal.json", {
        "version": version,
        "sha256": digest,
        "phase": "CANDIDATE_VERIFIED",
    })
    if interrupt_at == "before_pointer":
        raise RuntimeError("injected interruption before active pointer swap")

    _atomic_json(root / "restore-journal.json", {
        "version": version,
        "sha256": digest,
        "phase": "SWAP_STARTED",
    })
    _atomic_json(root / "active.json", {"version": version, "sha256": digest})
    if interrupt_at == "after_pointer":
        raise RuntimeError("injected interruption after active pointer swap")

    _atomic_json(root / "restore-journal.json", {
        "version": version,
        "sha256": digest,
        "phase": "COMPLETE",
    })
    return active_database(root)


def recover_interrupted_promotion(root: str | Path) -> Path:
    """Resolve a pending journal using the verified active pointer as authority."""
    root = Path(root)
    journal_path = root / "restore-journal.json"
    if not journal_path.exists():
        return active_database(root)
    try:
        journal = json.loads(journal_path.read_text(encoding="utf-8"))
        version = journal["version"]
        expected = journal["sha256"]
        phase = journal["phase"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise PromotionError("restore journal is invalid") from exc

    pointer = _read_pointer(root)
    active = root / pointer["version"] / "database.sqlite"
    _validate_database(active)
    if _digest(active) != pointer["sha256"]:
        raise PromotionError("active database failed recovery validation")

    if pointer["version"] == version and pointer["sha256"] == expected:
        # The atomic pointer swap happened. Finish the journal idempotently.
        _atomic_json(journal_path, {
            "version": version,
            "sha256": expected,
            "phase": "COMPLETE",
        })
    elif phase in ("CANDIDATE_VERIFIED", "SWAP_STARTED"):
        # The pointer was not switched; retain the old verified live version.
        pass
    else:
        raise PromotionError("journal and active pointer disagree")
    return active
