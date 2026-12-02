"""Experimental versioned SQLite database promotion using an atomic pointer.

Candidates are copied into unique staging directories, independently verified,
then renamed into immutable version directories. Only active.json is replaced
atomically. This is a prototype, not a production restore implementation.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import uuid
from pathlib import Path


class PromotionError(RuntimeError):
    pass


def _is_reparse_or_symlink(path: Path) -> bool:
    """Detect POSIX symlinks and Windows reparse points (junctions included)."""
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(metadata.st_mode):
        return True
    # Windows exposes FILE_ATTRIBUTE_REPARSE_POINT through st_file_attributes.
    # This catches junctions and other reparse-tagged filesystem objects,
    # not only symbolic links.
    reparse_attribute = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    attributes = getattr(metadata, "st_file_attributes", 0)
    return bool(attributes & reparse_attribute)


def _replace_path(source: Path, destination: Path, *, replace_existing: bool = False) -> None:
    """Publish a same-volume path; request write-through on Windows."""
    if os.name != "nt":
        os.replace(source, destination)
        return

    # Windows has no portable directory-fsync equivalent exposed by Python.
    # MoveFileExW with MOVEFILE_WRITE_THROUGH requests that the move complete
    # on disk before returning. Keep this as a distinct platform adapter so
    # Windows CI can exercise the actual API rather than silently skipping it.
    import ctypes

    move_file_ex = ctypes.WinDLL("kernel32", use_last_error=True).MoveFileExW
    move_file_ex.argtypes = (ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32)
    move_file_ex.restype = ctypes.c_int
    flags = 0x00000008  # MOVEFILE_WRITE_THROUGH
    if replace_existing:
        flags |= 0x00000001  # MOVEFILE_REPLACE_EXISTING
    if not move_file_ex(str(source), str(destination), flags):
        raise ctypes.WinError(ctypes.get_last_error())


def _fsync_directory(path: Path) -> None:
    # MoveFileExW's write-through flag is used at each Windows publication
    # boundary; Python does not expose a portable directory-fsync operation.
    if os.name == "nt":
        return
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        if not stat.S_ISDIR(os.fstat(fd).st_mode):
            raise PromotionError("directory sync target must be a real directory")
        os.fsync(fd)
    finally:
        os.close(fd)


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _validate_version(version: object) -> str:
    if not isinstance(version, str) or re.fullmatch(r"db-[A-Za-z0-9][A-Za-z0-9_-]{0,63}", version) is None:
        raise PromotionError("invalid version identifier")
    return version

def _validate_digest(digest: object) -> str:
    if (not isinstance(digest, str) or len(digest) != 64
            or any(char not in "0123456789abcdef" for char in digest)):
        raise PromotionError("invalid SHA-256 digest")
    return digest


def _validate_database(path: Path) -> None:
    # Resolve URI-special characters (#, ?, %) before passing a read-only
    # SQLite file URI. Reject symlinks so validation cannot silently inspect
    # a file outside the candidate/version directory.
    if _is_reparse_or_symlink(path):
        raise PromotionError("database path must not be a symlink or reparse point")
    if not path.is_file():
        raise PromotionError("candidate database is missing")
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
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
        # fdopen takes ownership only after it succeeds. Keep the raw descriptor
        # tracked until then so wrapper/setup failures cannot leak it.
        raw_fd = fd
        try:
            stream = os.fdopen(raw_fd, "w", encoding="utf-8", newline="")
            raw_fd = None
            with stream:
                json.dump(value, stream, sort_keys=True, separators=(",", ":"))
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
        finally:
            if raw_fd is not None:
                os.close(raw_fd)
        # The previous metadata remains authoritative until the complete,
        # flushed temporary file is atomically published.
        _replace_path(temporary, path, replace_existing=True)
        _fsync_directory(path.parent)
    finally:
        if temporary.exists():
            temporary.unlink()


def _validate_store_root(root: Path) -> None:
    try:
        mode = root.lstat().st_mode
    except OSError as exc:
        raise PromotionError("database store root is missing or inaccessible") from exc
    if _is_reparse_or_symlink(root) or not stat.S_ISDIR(mode):
        raise PromotionError("database store root must be a real directory")


def _read_metadata_json(root: Path, filename: str, label: str) -> dict:
    path = root / filename
    fd = None
    try:
        if _is_reparse_or_symlink(path):
            raise PromotionError(f"{label} must not be a symlink or reparse point")
        flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)
        # On POSIX, reject symlinks atomically at open time rather than relying
        # on a separate lstat() that can race with a path replacement.
        flags |= getattr(os, "O_NOFOLLOW", 0)
        if os.name == "nt":
            from windows_paths import open_checked_windows_file
            fd = open_checked_windows_file(
                path, access="read", disposition="open_existing",
                os_flags=os.O_RDONLY | os.O_BINARY,
            )
        else:
            fd = os.open(path, flags)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise PromotionError(f"{label} must be a regular, non-symlink file")
        with os.fdopen(fd, "r", encoding="utf-8") as stream:
            fd = None
            value = json.load(stream)
        if not isinstance(value, dict):
            raise PromotionError(f"{label} must contain a JSON object")
        return value
    except (OSError, ValueError) as exc:
        raise PromotionError(f"{label} is missing or invalid") from exc
    finally:
        if fd is not None:
            os.close(fd)


def _read_pointer(root: Path) -> dict:
    _validate_store_root(root)
    try:
        value = _read_metadata_json(root, "active.json", "active database pointer")
        if not isinstance(value, dict) or set(value) != {"version", "sha256"}:
            raise PromotionError("active database pointer has an unexpected shape")
        _validate_version(value["version"])
        _validate_digest(value["sha256"])
        return value
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise PromotionError("active database pointer is missing or invalid") from exc


def _remove_abandoned_staging(root: Path) -> None:
    # Recovery is an offline operation: the engine lock must already be held
    # and all workers/database handles must be stopped in the eventual product.
    for staging in root.glob(".staging-*"):
        if staging.is_dir() and not _is_reparse_or_symlink(staging):
            shutil.rmtree(staging)
        elif staging.exists() or _is_reparse_or_symlink(staging):
            staging.unlink()
    # Atomic JSON writes can leave an unreferenced temporary file if the
    # process dies before os.replace. The verified active pointer and journal
    # are already read, so these unpublished temporary files are disposable.
    for pending in root.glob(".pending-*"):
        if pending.is_dir() and not _is_reparse_or_symlink(pending):
            shutil.rmtree(pending)
        elif pending.exists() or _is_reparse_or_symlink(pending):
            pending.unlink()
    _fsync_directory(root)


def _database_for_version(root: Path, version: str) -> Path:
    version_dir = root / _validate_version(version)
    database = version_dir / "database.sqlite"
    if _is_reparse_or_symlink(version_dir) or _is_reparse_or_symlink(database):
        raise PromotionError("database version path must not contain symlinks or reparse points")
    if not version_dir.is_dir():
        raise PromotionError("database version directory is missing")
    return database


def active_database(root: str | Path) -> Path:
    root = Path(root)
    pointer = _read_pointer(root)
    database = _database_for_version(root, pointer["version"])
    _validate_database(database)
    # The SHA-256 in active.json identifies the candidate as it was verified
    # at activation. The live SQLite file is mutable: committed transactions
    # and WAL checkpoints legitimately change its bytes after activation.
    # Compare pointer identity to a COMPLETE journal record, not to the live
    # database file's current digest.
    journal_path = root / "restore-journal.json"
    if journal_path.exists() or journal_path.is_symlink():
        journal = _read_metadata_json(root, "restore-journal.json", "restore journal")
        if set(journal) != {"version", "sha256", "phase"}:
            raise PromotionError("restore journal is invalid")
        try:
            journal_version = _validate_version(journal["version"])
            journal_digest = _validate_digest(journal["sha256"])
        except (KeyError, TypeError, PromotionError) as exc:
            raise PromotionError("restore journal is invalid") from exc
        if journal["phase"] not in ("CANDIDATE_VERIFIED", "SWAP_STARTED", "COMPLETE"):
            raise PromotionError("restore journal is invalid")
        if (journal["phase"] == "COMPLETE"
                and journal_version == pointer["version"]
                and journal_digest != pointer["sha256"]):
            raise PromotionError("active pointer and completed journal disagree")
    return database


def promote_database(
    root: str | Path,
    version: str,
    candidate: str | Path,
    *,
    interrupt_at: str | None = None,
    handle_registry=None,
) -> Path:
    """Promote a candidate; interruption hooks exist only for tests.

    If supplied, the process-local registry must already be quiesced and empty.
    This is not a cross-process engine-wide coordination guarantee.
    """
    if handle_registry is not None and not handle_registry.is_quiesced:
        raise PromotionError("database handle quiescence is required before promotion")
    root = Path(root)
    candidate = Path(candidate)
    version = _validate_version(version)
    root.mkdir(parents=True, exist_ok=True)
    _validate_store_root(root)
    final_dir = root / version
    if final_dir.exists():
        raise PromotionError("version directory already exists")

    _validate_database(candidate)
    digest = _digest(candidate)
    staging = root / (".staging-" + uuid.uuid4().hex)
    staging.mkdir()
    staged = staging / "database.sqlite"
    try:
        if interrupt_at == "during_staging":
            with candidate.open("rb") as source, staged.open("wb") as target:
                target.write(source.read(max(1, candidate.stat().st_size // 2)))
                target.flush()
                os.fsync(target.fileno())
            raise RuntimeError("injected interruption during candidate staging")

        shutil.copyfile(candidate, staged)
        with staged.open("rb+") as stream:
            os.fsync(stream.fileno())
        _validate_database(staged)
        if _digest(staged) != digest:
            raise PromotionError("staged candidate digest mismatch")
        _fsync_directory(staging)
        # Persist candidate identity before publishing the version directory.
        # Recovery can then distinguish an unactivated candidate from an older
        # retained database if the process dies between rename and pointer swap.
        _atomic_json(root / "restore-journal.json", {
            "version": version, "sha256": digest, "phase": "CANDIDATE_VERIFIED",
        })
        _replace_path(staging, final_dir)
        _fsync_directory(root)
    except BaseException:
        # Simulated/real process death bypasses this cleanup; startup recovery
        # removes orphan staging directories after verifying the live pointer.
        if staging.exists():
            shutil.rmtree(staging)
        raise

    if interrupt_at == "after_version_publish":
        raise RuntimeError("injected interruption after version directory publish")
    if interrupt_at == "before_pointer":
        raise RuntimeError("injected interruption before active pointer swap")

    _atomic_json(root / "restore-journal.json", {
        "version": version, "sha256": digest, "phase": "SWAP_STARTED",
    })
    _atomic_json(root / "active.json", {"version": version, "sha256": digest})
    if interrupt_at == "after_pointer":
        raise RuntimeError("injected interruption after active pointer swap")

    _atomic_json(root / "restore-journal.json", {
        "version": version, "sha256": digest, "phase": "COMPLETE",
    })
    return active_database(root)


def recover_interrupted_promotion(root: str | Path) -> Path:
    """Resolve journal and clean orphan staging only after verifying live DB."""
    root = Path(root)
    _validate_store_root(root)
    pointer = _read_pointer(root)
    active = _database_for_version(root, pointer["version"])
    _validate_database(active)
    # A live SQLite database may have changed since activation. Integrity and
    # foreign-key checks are authoritative here; the stored digest identifies
    # the original verified candidate, not every subsequent mutable DB state.

    journal_path = root / "restore-journal.json"
    if not journal_path.exists() and not journal_path.is_symlink():
        # Every pointer publication is preceded by a durable SWAP_STARTED
        # journal. A missing journal therefore cannot be treated as a clean
        # first-install state: the pointer may have switched, but its
        # activation record has been lost. Preserve the validated active DB
        # and fail closed rather than silently declaring recovery complete.
        raise PromotionError("restore journal is missing; manual recovery is required")
    if journal_path.exists() or journal_path.is_symlink():
        try:
            journal = _read_metadata_json(root, "restore-journal.json", "restore journal")
            if set(journal) != {"version", "sha256", "phase"}:
                raise ValueError("restore journal has an unexpected shape")
            version = _validate_version(journal["version"])
            expected = _validate_digest(journal["sha256"])
            phase = journal["phase"]
            if phase not in ("CANDIDATE_VERIFIED", "SWAP_STARTED", "COMPLETE"):
                raise ValueError("unknown journal phase")
        except (OSError, ValueError, KeyError, TypeError, PromotionError) as exc:
            raise PromotionError("restore journal is invalid") from exc

        if pointer["version"] == version and pointer["sha256"] != expected:
            # The pointer already names this journal's version. A digest
            # disagreement is corruption or an interrupted metadata conflict,
            # never evidence that this directory is an unactivated candidate.
            # In particular, do not delete the active version directory.
            raise PromotionError("active pointer and restore journal digest disagree")
        if pointer["version"] == version and pointer["sha256"] == expected:
            _atomic_json(journal_path, {
                "version": version, "sha256": expected, "phase": "COMPLETE",
            })
        elif phase in ("CANDIDATE_VERIFIED", "SWAP_STARTED"):
            # Pointer never switched; retain the old database and discard only
            # this journal-identified, digest-matching unactivated candidate.
            candidate_dir = root / version
            if candidate_dir.exists() or candidate_dir.is_symlink():
                candidate_db = _database_for_version(root, version)
                if (not candidate_db.is_file() or _digest(candidate_db) != expected):
                    raise PromotionError("unactivated candidate failed recovery validation")
                shutil.rmtree(candidate_dir)
                _fsync_directory(root)
        else:
            raise PromotionError("journal and active pointer disagree")

    _remove_abandoned_staging(root)
    return active
