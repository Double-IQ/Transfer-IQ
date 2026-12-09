from __future__ import annotations

import json
import os
import sqlite3
import stat
import subprocess
import sys
import time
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

    with pytest.raises(PromotionError, match="pointer and completed journal disagree"):
        active_database(root)



@pytest.mark.parametrize("pointer", [
    [],
    "invalid-pointer",
    {"version": "db-one"},
    {"version": "db-one", "sha256": "0" * 64, "unexpected": True},
    {"version": "db-one", "sha256": "not-a-digest"},
])
def test_malformed_active_pointer_fails_closed(
    tmp_path: Path, pointer,
) -> None:
    root = tmp_path / "store"
    first = tmp_path / "first.sqlite"
    make_database(first, "old")
    promote_database(root, "db-one", first)
    (root / "active.json").write_text(json.dumps(pointer), encoding="utf-8")

    with pytest.raises(PromotionError):
        active_database(root)


@pytest.mark.parametrize(("kill_point", "expected_marker"), [
    ("before", "old"),
    ("after", "new"),
])
def test_killed_process_during_pointer_swap_recovers_consistently(
    tmp_path: Path, kill_point: str, expected_marker: str
) -> None:
    root = tmp_path / "store"
    first = tmp_path / "first.sqlite"
    second = tmp_path / "second.sqlite"
    make_database(first, "old")
    make_database(second, "new")
    promote_database(root, "db-one", first)

    signal = tmp_path / "ready"
    child_code = """
import sys, time
from pathlib import Path
import promotion
root = Path(sys.argv[1])
candidate = Path(sys.argv[2])
signal = Path(sys.argv[3])
point = sys.argv[4]
original = promotion._atomic_json

def intercepted(path, value):
    if Path(path).name == "active.json":
        if point == "after":
            original(path, value)
        signal.write_text("ready", encoding="utf-8")
        while True:
            time.sleep(1)
    original(path, value)

promotion._atomic_json = intercepted
promotion.promote_database(root, "db-two", candidate)
"""
    env = os.environ.copy()
    source_root = Path(__file__).resolve().parents[1]
    env["PYTHONPATH"] = str(source_root) + os.pathsep + env.get("PYTHONPATH", "")
    child = subprocess.Popen(
        [sys.executable, "-c", child_code, str(root), str(second), str(signal), kill_point],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    try:
        deadline = time.monotonic() + 15
        while not signal.exists() and time.monotonic() < deadline:
            if child.poll() is not None:
                stdout, stderr = child.communicate()
                pytest.fail(f"child exited before swap hook: {stdout} {stderr}")
            time.sleep(0.05)
        assert signal.exists(), "child did not reach the pointer-swap hook"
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
    assert marker(recovered) == expected_marker


def test_recovery_removes_orphan_staging_without_touching_live_database(tmp_path: Path) -> None:
    root = tmp_path / "store"
    first = tmp_path / "first.sqlite"
    make_database(first, "old")
    promote_database(root, "db-one", first)

    # Represents a process killed while copying a candidate, before the
    # candidate directory was verified or made eligible for pointer swap.
    orphan = root / ".staging-interrupted"
    orphan.mkdir()
    (orphan / "database.sqlite").write_bytes(b"partial sqlite bytes")

    recovered = recover_interrupted_promotion(root)
    assert marker(recovered) == "old"
    assert not orphan.exists()
    assert active_database(root) == recovered


def test_invalid_journal_digest_fails_closed(tmp_path: Path) -> None:
    root = tmp_path / "store"
    first = tmp_path / "first.sqlite"
    make_database(first, "old")
    promote_database(root, "db-one", first)
    (root / "restore-journal.json").write_text(
        json.dumps({"version": "db-two", "sha256": "z" * 64, "phase": "SWAP_STARTED"})
    )

    with pytest.raises(PromotionError, match="journal is invalid"):
        recover_interrupted_promotion(root)


@pytest.mark.parametrize("version", ["db-", "db-../escape", "db-..\\\\escape", "db-\\x00bad", "db-" + "x" * 65])
def test_invalid_version_identifiers_are_rejected(
    tmp_path: Path, version: str
) -> None:
    candidate = tmp_path / "candidate.sqlite"
    make_database(candidate, "candidate")
    with pytest.raises(PromotionError, match="invalid version"):
        promote_database(tmp_path / "store", version, candidate)


def test_killed_process_during_candidate_copy_leaves_old_database_recoverable(
    tmp_path: Path,
) -> None:
    root = tmp_path / "store"
    first = tmp_path / "first.sqlite"
    second = tmp_path / "second.sqlite"
    make_database(first, "old")
    make_database(second, "new")
    promote_database(root, "db-one", first)

    signal = tmp_path / "staging-ready"
    child_code = """
import shutil, sys, time
from pathlib import Path
import promotion
root, candidate, signal = map(Path, sys.argv[1:4])
def interrupted_copy(source, destination):
    with Path(source).open("rb") as src, Path(destination).open("wb") as dst:
        dst.write(src.read(max(1, Path(source).stat().st_size // 2)))
        dst.flush()
    signal.write_text("ready", encoding="utf-8")
    while True:
        time.sleep(1)
promotion.shutil.copyfile = interrupted_copy
promotion.promote_database(root, "db-two", candidate)
"""
    env = os.environ.copy()
    source_root = Path(__file__).resolve().parents[1]
    env["PYTHONPATH"] = str(source_root) + os.pathsep + env.get("PYTHONPATH", "")
    child = subprocess.Popen(
        [sys.executable, "-c", child_code, str(root), str(second), str(signal)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env,
    )
    try:
        deadline = time.monotonic() + 15
        while not signal.exists() and time.monotonic() < deadline:
            if child.poll() is not None:
                stdout, stderr = child.communicate()
                pytest.fail(f"child exited during staging: {stdout} {stderr}")
            time.sleep(0.05)
        assert signal.exists(), "child did not reach interrupted copy"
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

    assert list(root.glob(".staging-*")), "expected abandoned staging directory"
    recovered = recover_interrupted_promotion(root)
    assert marker(recovered) == "old"
    assert not list(root.glob(".staging-*"))


def test_interruption_after_version_publish_discards_unactivated_candidate(
    tmp_path: Path,
) -> None:
    root = tmp_path / "store"
    first = tmp_path / "first.sqlite"
    second = tmp_path / "second.sqlite"
    make_database(first, "old")
    make_database(second, "new")
    promote_database(root, "db-one", first)

    with pytest.raises(RuntimeError, match="after version directory"):
        promote_database(root, "db-two", second, interrupt_at="after_version_publish")

    assert (root / "db-two" / "database.sqlite").exists()
    recovered = recover_interrupted_promotion(root)
    assert marker(recovered) == "old"
    assert not (root / "db-two").exists()


def test_online_wal_backup_can_be_promoted_as_standalone_database(tmp_path: Path) -> None:
    source_path = tmp_path / "live.sqlite"
    backup_path = tmp_path / "verified-backup.sqlite"
    source = sqlite3.connect(source_path)
    try:
        assert source.execute("PRAGMA journal_mode=WAL").fetchone()[0].lower() == "wal"
        source.execute("PRAGMA wal_autocheckpoint=0")
        source.execute("CREATE TABLE marker(value TEXT NOT NULL)")
        source.execute("INSERT INTO marker(value) VALUES ('wal-backed-up')")
        source.commit()

        backup = sqlite3.connect(backup_path)
        try:
            source.backup(backup)
        finally:
            backup.close()

        assert marker(backup_path) == "wal-backed-up"
        promoted = promote_database(tmp_path / "store", "db-wal", backup_path)
        assert marker(promoted) == "wal-backed-up"
        assert not Path(str(promoted) + "-wal").exists()
        assert not Path(str(promoted) + "-shm").exists()
    finally:
        source.close()


def test_killed_process_after_version_publish_keeps_old_database(
    tmp_path: Path,
) -> None:
    root = tmp_path / "store"
    first = tmp_path / "first.sqlite"
    second = tmp_path / "second.sqlite"
    make_database(first, "old")
    make_database(second, "new")
    promote_database(root, "db-one", first)

    signal = tmp_path / "published"
    child_code = """
import os, sys, time
from pathlib import Path
import promotion
root, candidate, signal = map(Path, sys.argv[1:4])
original = promotion._replace_path
def intercepted(source, destination, *, replace_existing=False):
    original(source, destination, replace_existing=replace_existing)
    if Path(destination).name == "db-two" and Path(source).name.startswith(".staging-"):
        signal.write_text("published", encoding="utf-8")
        while True:
            time.sleep(1)
promotion._replace_path = intercepted
promotion.promote_database(root, "db-two", candidate)
"""
    env = os.environ.copy()
    source_root = Path(__file__).resolve().parents[1]
    env["PYTHONPATH"] = str(source_root) + os.pathsep + env.get("PYTHONPATH", "")
    child = subprocess.Popen(
        [sys.executable, "-c", child_code, str(root), str(second), str(signal)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env,
    )
    try:
        deadline = time.monotonic() + 15
        while not signal.exists() and time.monotonic() < deadline:
            if child.poll() is not None:
                stdout, stderr = child.communicate()
                pytest.fail(f"child exited before version publication: {stdout} {stderr}")
            time.sleep(0.05)
        assert signal.exists(), "child did not reach version publication"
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

    assert (root / "db-two" / "database.sqlite").exists()
    recovered = recover_interrupted_promotion(root)
    assert marker(recovered) == "old"
    assert not (root / "db-two").exists()


def test_active_database_rejects_symlinked_version_directory(tmp_path: Path) -> None:
    root = tmp_path / "store"
    first = tmp_path / "first.sqlite"
    outside = tmp_path / "outside"
    make_database(first, "old")
    make_database(outside / "database.sqlite", "outside") if outside.exists() else None
    outside.mkdir(exist_ok=True)
    external_db = outside / "database.sqlite"
    if not external_db.exists():
        make_database(external_db, "outside")
    root.mkdir()
    try:
        (root / "db-one").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("directory symlinks are unavailable on this runner")
    import hashlib
    digest = hashlib.sha256(external_db.read_bytes()).hexdigest()
    (root / "active.json").write_text(
        json.dumps({"version": "db-one", "sha256": digest}), encoding="utf-8"
    )
    with pytest.raises(PromotionError, match="symlinks"):
        active_database(root)


def test_recovery_removes_unpublished_atomic_metadata_temporary_files(
    tmp_path: Path,
) -> None:
    root = tmp_path / "store"
    first = tmp_path / "first.sqlite"
    make_database(first, "old")
    promote_database(root, "db-one", first)
    abandoned = root / ".pending-interrupted"
    abandoned.write_text('{"incomplete":', encoding="utf-8")

    recovered = recover_interrupted_promotion(root)
    assert marker(recovered) == "old"
    assert not abandoned.exists()


@pytest.mark.parametrize(
    ("interrupt_at", "expected"),
    [("after_version_publish", "old"), ("before_pointer", "old"), ("after_pointer", "new")],
)
def test_repeated_restart_recovery_is_idempotent_at_every_promotion_boundary(
    tmp_path: Path, interrupt_at: str, expected: str,
) -> None:
    root = tmp_path / "store"
    old_source, new_source = tmp_path / "old.sqlite", tmp_path / "new.sqlite"
    make_database(old_source, "old")
    make_database(new_source, "new")
    promote_database(root, "db-old", old_source)

    with pytest.raises(RuntimeError):
        promote_database(root, "db-new", new_source, interrupt_at=interrupt_at)

    first = recover_interrupted_promotion(root)
    snapshot = (root / "restore-journal.json").read_bytes()
    second = recover_interrupted_promotion(root)
    third = recover_interrupted_promotion(root)

    assert first == second == third == active_database(root)
    assert marker(first) == expected
    assert (root / "restore-journal.json").read_bytes() == snapshot
    assert json.loads(snapshot)["phase"] == ("COMPLETE" if expected == "new" else "CANDIDATE_VERIFIED")
    assert not (root / "db-new").exists() if expected == "old" else (root / "db-new").exists()


@pytest.mark.parametrize("phase", ["CANDIDATE_VERIFIED", "SWAP_STARTED"])
def test_recovery_retains_old_pointer_and_discards_only_journal_identified_candidate(
    tmp_path: Path, phase: str,
) -> None:
    import hashlib
    root = tmp_path / "store"
    old_source, candidate_source = tmp_path / "old.sqlite", tmp_path / "candidate.sqlite"
    make_database(old_source, "old")
    make_database(candidate_source, "unactivated-candidate")
    promote_database(root, "db-old", old_source)
    digest = hashlib.sha256(candidate_source.read_bytes()).hexdigest()
    candidate_dir = root / "db-candidate"
    candidate_dir.mkdir()
    (candidate_dir / "database.sqlite").write_bytes(candidate_source.read_bytes())
    (root / "restore-journal.json").write_text(
        json.dumps({"version": "db-candidate", "sha256": digest, "phase": phase}),
        encoding="utf-8",
    )

    recovered = recover_interrupted_promotion(root)
    assert recovered == active_database(root)
    assert marker(recovered) == "old"
    assert not candidate_dir.exists()


@pytest.mark.parametrize(
    "journal",
    [
        {"version": "db-other", "sha256": "0" * 64, "phase": "UNKNOWN"},
        {"version": "db-other", "sha256": "0" * 64, "phase": "COMPLETE"},
        {"version": "db-other", "sha256": "0" * 64, "phase": "SWAP_STARTED", "extra": "unexpected"},
        {"version": "db-other", "sha256": "0" * 64},
        [],
        "stale-journal",
    ],
)
def test_malformed_or_stale_restore_journal_fails_closed_without_changing_live_pointer(
    tmp_path: Path, journal,
) -> None:
    root = tmp_path / "store"
    old_source = tmp_path / "old.sqlite"
    make_database(old_source, "old")
    promote_database(root, "db-old", old_source)
    pointer_before = (root / "active.json").read_bytes()
    (root / "restore-journal.json").write_text(json.dumps(journal), encoding="utf-8")

    with pytest.raises(PromotionError):
        recover_interrupted_promotion(root)

    assert (root / "active.json").read_bytes() == pointer_before
    # A malformed journal blocks normal active-database resolution, but the
    # prior version remains physically intact and the pointer is unchanged.
    assert marker(root / "db-old" / "database.sqlite") == "old"
    with pytest.raises(PromotionError):
        active_database(root)


def test_recovery_rejects_journal_candidate_with_missing_or_changed_database(
    tmp_path: Path,
) -> None:
    import hashlib
    root = tmp_path / "store"
    old_source, candidate_source = tmp_path / "old.sqlite", tmp_path / "candidate.sqlite"
    make_database(old_source, "old")
    make_database(candidate_source, "candidate")
    promote_database(root, "db-old", old_source)
    digest = hashlib.sha256(candidate_source.read_bytes()).hexdigest()
    candidate_dir = root / "db-candidate"
    candidate_dir.mkdir()
    candidate_db = candidate_dir / "database.sqlite"
    candidate_db.write_bytes(candidate_source.read_bytes())
    (root / "restore-journal.json").write_text(
        json.dumps({"version": "db-candidate", "sha256": digest, "phase": "SWAP_STARTED"}),
        encoding="utf-8",
    )
    candidate_db.write_bytes(b"tampered candidate")

    with pytest.raises(PromotionError, match="candidate failed recovery validation"):
        recover_interrupted_promotion(root)

    assert marker(active_database(root)) == "old"
    assert candidate_db.exists()



def test_database_validation_supports_uri_special_characters_in_path(
    tmp_path: Path,
) -> None:
    root = tmp_path / "store #1"
    candidate = tmp_path / "candidate ? # %.sqlite"
    make_database(candidate, "special-path")
    promoted = promote_database(root, "db-special", candidate)
    assert marker(promoted) == "special-path"


def test_promotion_rejects_symlinked_candidate_database(tmp_path: Path) -> None:
    source = tmp_path / "source.sqlite"
    linked = tmp_path / "linked.sqlite"
    root = tmp_path / "store"
    make_database(source, "outside")
    try:
        linked.symlink_to(source)
    except OSError:
        pytest.skip("file symlinks are unavailable on this runner")

    with pytest.raises(PromotionError, match="must not be a symlink"):
        promote_database(root, "db-linked", linked)
    assert not (root / "active.json").exists()


def _make_symlink_or_skip(target: Path, link: Path, *, directory: bool = False) -> None:
    try:
        link.symlink_to(target, target_is_directory=directory)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlink creation is unavailable: {exc}")


def test_active_pointer_symlink_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "store"
    source = tmp_path / "source.sqlite"
    external = tmp_path / "external-pointer.json"
    make_database(source, "old")
    promote_database(root, "db-old", source)
    external.write_text((root / "active.json").read_text(encoding="utf-8"), encoding="utf-8")
    (root / "active.json").unlink()
    _make_symlink_or_skip(external, root / "active.json")
    with pytest.raises(PromotionError, match="regular, non-symlink"):
        active_database(root)


def test_restore_journal_symlink_is_rejected_during_recovery(tmp_path: Path) -> None:
    root = tmp_path / "store"
    source = tmp_path / "source.sqlite"
    external = tmp_path / "external-journal.json"
    make_database(source, "old")
    promote_database(root, "db-old", source)
    external.write_text((root / "restore-journal.json").read_text(encoding="utf-8"), encoding="utf-8")
    (root / "restore-journal.json").unlink()
    _make_symlink_or_skip(external, root / "restore-journal.json")
    with pytest.raises(PromotionError, match="regular, non-symlink"):
        recover_interrupted_promotion(root)


def test_database_store_root_symlink_is_rejected(tmp_path: Path) -> None:
    real_root = tmp_path / "real-store"
    alias_root = tmp_path / "store-alias"
    source = tmp_path / "source.sqlite"
    make_database(source, "old")
    promote_database(real_root, "db-old", source)
    _make_symlink_or_skip(real_root, alias_root, directory=True)
    with pytest.raises(PromotionError, match="real directory"):
        active_database(alias_root)


@pytest.mark.skipif(os.name == "nt" or not hasattr(os, "mkfifo"), reason="POSIX FIFO test")
def test_recovery_metadata_reader_rejects_fifo_without_blocking(tmp_path: Path) -> None:
    from promotion import _read_metadata_json

    root = tmp_path / "store"
    root.mkdir()
    os.mkfifo(root / "active.json")
    with pytest.raises(PromotionError, match="missing or invalid"):
        _read_metadata_json(root, "active.json", "active database pointer")


@pytest.mark.parametrize("failure_point", ["serialize", "file_fsync"])
def test_atomic_metadata_write_failure_preserves_previous_file_and_cleans_temp(
    tmp_path: Path, monkeypatch, failure_point: str,
) -> None:
    import promotion

    destination = tmp_path / "active.json"
    original = {"version": "db-old", "sha256": "a" * 64}
    destination.write_text(json.dumps(original), encoding="utf-8")

    if failure_point == "serialize":
        def fail_dump(*args, **kwargs):
            raise OSError("injected serialization failure")
        monkeypatch.setattr(promotion.json, "dump", fail_dump)
    else:
        def fail_fsync(fd):
            raise OSError("injected temporary-file fsync failure")
        monkeypatch.setattr(promotion.os, "fsync", fail_fsync)

    with pytest.raises(OSError):
        promotion._atomic_json(
            destination, {"version": "db-new", "sha256": "b" * 64},
        )

    assert json.loads(destination.read_text(encoding="utf-8")) == original
    assert list(tmp_path.glob(".pending-*")) == []


def test_atomic_metadata_write_closes_raw_descriptor_if_fdopen_fails(
    tmp_path: Path, monkeypatch,
) -> None:
    import promotion

    destination = tmp_path / "active.json"
    captured = {}

    def fail_fdopen(fd, *args, **kwargs):
        captured["fd"] = fd
        raise OSError("injected fdopen failure")

    monkeypatch.setattr(promotion.os, "fdopen", fail_fdopen)
    with pytest.raises(OSError, match="fdopen failure"):
        promotion._atomic_json(destination, {"version": "db-one", "sha256": "a" * 64})

    with pytest.raises(OSError):
        os.fstat(captured["fd"])
    assert list(tmp_path.glob(".pending-*")) == []


def test_atomic_metadata_replace_failure_preserves_previous_file_and_cleans_temp(
    tmp_path: Path, monkeypatch,
) -> None:
    import promotion

    destination = tmp_path / "active.json"
    original = {"version": "db-old", "sha256": "a" * 64}
    destination.write_text(json.dumps(original), encoding="utf-8")

    def fail_replace(source, target, *, replace_existing=False):
        raise OSError("injected atomic replace failure")

    monkeypatch.setattr(promotion, "_replace_path", fail_replace)
    with pytest.raises(OSError, match="atomic replace failure"):
        promotion._atomic_json(
            destination, {"version": "db-new", "sha256": "b" * 64},
        )

    assert json.loads(destination.read_text(encoding="utf-8")) == original
    assert list(tmp_path.glob(".pending-*")) == []


def test_directory_fsync_failure_reports_error_after_new_metadata_is_visible(
    tmp_path: Path, monkeypatch,
) -> None:
    import promotion

    destination = tmp_path / "active.json"
    original = {"version": "db-old", "sha256": "a" * 64}
    replacement = {"version": "db-new", "sha256": "b" * 64}
    destination.write_text(json.dumps(original), encoding="utf-8")

    def fail_directory_sync(path):
        raise OSError("injected directory fsync failure")

    monkeypatch.setattr(promotion, "_fsync_directory", fail_directory_sync)
    with pytest.raises(OSError, match="directory fsync failure"):
        promotion._atomic_json(destination, replacement)

    # Replacement has already published the new file. A failed directory sync
    # is not a rollback signal; startup must validate/reconcile durable metadata.
    assert json.loads(destination.read_text(encoding="utf-8")) == replacement
    assert list(tmp_path.glob(".pending-*")) == []


@pytest.mark.skipif(os.name == "nt", reason="POSIX directory symlink semantics")
def test_directory_fsync_rejects_symlinked_target(tmp_path: Path) -> None:
    from promotion import _fsync_directory

    real_directory = tmp_path / "real"
    alias = tmp_path / "alias"
    real_directory.mkdir()
    alias.symlink_to(real_directory, target_is_directory=True)

    with pytest.raises(OSError):
        _fsync_directory(alias)



@pytest.mark.parametrize("phase", ["CANDIDATE_VERIFIED", "SWAP_STARTED"])
def test_recovery_never_deletes_active_version_on_same_version_digest_conflict(
    tmp_path: Path, phase: str,
) -> None:
    import hashlib

    root = tmp_path / "store"
    source = tmp_path / "active.sqlite"
    make_database(source, "must-survive")
    active = promote_database(root, "db-active", source)
    pointer_before = (root / "active.json").read_bytes()
    wrong_digest = hashlib.sha256(b"a different candidate").hexdigest()
    (root / "restore-journal.json").write_text(
        json.dumps({
            "version": "db-active",
            "sha256": wrong_digest,
            "phase": phase,
        }),
        encoding="utf-8",
    )

    with pytest.raises(PromotionError, match="active pointer and restore journal digest disagree"):
        recover_interrupted_promotion(root)

    assert (root / "active.json").read_bytes() == pointer_before
    assert active.exists()
    assert marker(active) == "must-survive"


def test_missing_journal_after_pointer_switch_preserves_active_database(
    tmp_path: Path,
) -> None:
    root = tmp_path / "store"
    old_source = tmp_path / "old.sqlite"
    new_source = tmp_path / "new.sqlite"
    make_database(old_source, "old")
    make_database(new_source, "new")
    promote_database(root, "db-old", old_source)

    with pytest.raises(RuntimeError, match="after active pointer"):
        promote_database(root, "db-new", new_source, interrupt_at="after_pointer")

    pointer_before = (root / "active.json").read_bytes()
    active_path = root / "db-new" / "database.sqlite"
    (root / "restore-journal.json").unlink()

    with pytest.raises(PromotionError, match="restore journal is missing"):
        recover_interrupted_promotion(root)

    assert (root / "active.json").read_bytes() == pointer_before
    assert active_path.exists()
    assert marker(active_path) == "new"
    assert (root / "db-old" / "database.sqlite").exists()


@pytest.mark.parametrize("damaged_journal", [
    "",
    '{"version":"db-new","sha256":"',
    '{"version":"db-new","sha256":"' + ("0" * 64) + '","phase":',
    '{"version":"db-new","sha256":"' + ("0" * 64) + '","phase":"SWAP_STARTED","extra":true}',
])
def test_truncated_or_corrupt_journal_after_pointer_switch_preserves_both_versions(
    tmp_path: Path, damaged_journal: str,
) -> None:
    root = tmp_path / "store"
    old_source = tmp_path / "old.sqlite"
    new_source = tmp_path / "new.sqlite"
    make_database(old_source, "old")
    make_database(new_source, "new")
    promote_database(root, "db-old", old_source)

    with pytest.raises(RuntimeError, match="after active pointer"):
        promote_database(root, "db-new", new_source, interrupt_at="after_pointer")

    pointer_before = (root / "active.json").read_bytes()
    old_path = root / "db-old" / "database.sqlite"
    new_path = root / "db-new" / "database.sqlite"
    (root / "restore-journal.json").write_text(damaged_journal, encoding="utf-8")

    with pytest.raises(PromotionError):
        recover_interrupted_promotion(root)

    assert (root / "active.json").read_bytes() == pointer_before
    assert old_path.exists() and marker(old_path) == "old"
    assert new_path.exists() and marker(new_path) == "new"


@pytest.mark.parametrize("failed_publication,expected_active", [
    ("swap_journal", "old"),
    ("active_pointer", "old"),
    ("complete_journal", "new"),
])
def test_promotion_metadata_publication_failures_recover_from_atomic_commit_point(
    tmp_path: Path, monkeypatch, failed_publication: str, expected_active: str,
) -> None:
    import promotion

    root = tmp_path / "store"
    old_source = tmp_path / "old.sqlite"
    new_source = tmp_path / "new.sqlite"
    make_database(old_source, "old")
    make_database(new_source, "new")
    promote_database(root, "db-old", old_source)

    original_atomic_json = promotion._atomic_json
    calls = 0

    def fail_selected_publication(path, value):
        nonlocal calls
        calls += 1
        # Calls 1-3 are candidate journal, SWAP_STARTED journal, and
        # active pointer. Call 4 is the final COMPLETE journal.
        selected = {
            "swap_journal": 2,
            "active_pointer": 3,
            "complete_journal": 4,
        }[failed_publication]
        if calls == selected:
            raise OSError(f"injected {failed_publication} publication failure")
        return original_atomic_json(path, value)

    monkeypatch.setattr(promotion, "_atomic_json", fail_selected_publication)
    with pytest.raises(OSError, match="injected"):
        promote_database(root, "db-new", new_source)

    monkeypatch.setattr(promotion, "_atomic_json", original_atomic_json)
    recovered = recover_interrupted_promotion(root)
    assert marker(recovered) == expected_active
    assert marker(root / "db-old" / "database.sqlite") == "old"
    if expected_active == "new":
        assert marker(root / "db-new" / "database.sqlite") == "new"
        assert json.loads((root / "restore-journal.json").read_text())["phase"] == "COMPLETE"
    else:
        assert not (root / "db-new").exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows MoveFileExW write-through adapter")
def test_windows_write_through_adapter_replaces_metadata_and_publishes_directory(
    tmp_path: Path,
) -> None:
    from promotion import _replace_path

    previous = tmp_path / "active.json"
    replacement = tmp_path / "active.pending"
    previous.write_text('{"version":"db-old"}', encoding="utf-8")
    replacement.write_text('{"version":"db-new"}', encoding="utf-8")
    _replace_path(replacement, previous, replace_existing=True)
    assert json.loads(previous.read_text(encoding="utf-8")) == {"version": "db-new"}
    assert not replacement.exists()

    staging = tmp_path / ".staging-test"
    published = tmp_path / "db-test"
    staging.mkdir()
    (staging / "database.sqlite").write_bytes(b"verified candidate")
    _replace_path(staging, published)
    assert (published / "database.sqlite").read_bytes() == b"verified candidate"
    assert not staging.exists()

@pytest.mark.parametrize("attributes", [0x0400, 0x0440])
def test_windows_reparse_attribute_is_detected_even_when_not_symlink(
    tmp_path: Path, monkeypatch, attributes: int,
) -> None:
    from types import SimpleNamespace
    from promotion import _is_reparse_or_symlink

    path = tmp_path / "junction-like-entry"
    fake_stat = SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=attributes)
    real_lstat = Path.lstat
    monkeypatch.setattr(Path, "lstat", lambda self: fake_stat if self == path else real_lstat(self))
    assert _is_reparse_or_symlink(path)
