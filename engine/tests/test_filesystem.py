import os
import time
import uuid

import pytest

from transferiq.database import apply_migrations, connect
from transferiq.filesystem import (
    FilesystemAccessError, LocalConflictError, RootNotFound, create_staging_file, discard_staging_file, disable_root, finalise_staging_file, list_local_directory, list_roots,
    open_local_file, register_root, create_root_selection, consume_root_selection,
)


def owner_db(tmp_path):
    db_path = tmp_path / "filesystem.sqlite3"
    apply_migrations(db_path)
    owner = str(uuid.uuid4())
    now = int(time.time())
    db = connect(db_path)
    try:
        db.execute(
            "INSERT INTO owners(owner_id,password_hash,created_at,updated_at) VALUES(?,?,?,?)",
            (owner, "test-hash", now, now),
        )
    finally:
        db.close()
    return db_path, owner


@pytest.mark.skipif(os.name != "posix", reason="first secure adapter uses POSIX directory descriptors")
def test_native_folder_selection_handle_is_owner_bound_single_use_and_expires(tmp_path):
    db_path, owner = owner_db(tmp_path)
    root_path = tmp_path / "selected"
    root_path.mkdir()
    selection = create_root_selection(owner, root_path, path=db_path, now=10_000)
    assert selection["display_name"] == "selected"
    assert selection["expires_at"] == 10_300
    assert str(root_path) not in repr(selection)

    with pytest.raises(ValueError, match="Invalid, expired"):
        consume_root_selection(
            "another-owner", selection["selection_handle"], "Selected",
            ["browse", "read"], path=db_path, now=10_001,
        )

    root = consume_root_selection(
        owner, selection["selection_handle"], "Selected",
        ["browse", "read", "write", "rename"], path=db_path, now=10_001,
    )
    assert root["display_name"] == "Selected"
    assert root["permissions"] == {
        "list": True, "read": True, "create": True,
        "rename": True, "delete": False,
    }
    with pytest.raises(ValueError, match="Invalid, expired or already-used"):
        consume_root_selection(
            owner, selection["selection_handle"], "Selected",
            ["browse", "read"], path=db_path, now=10_002,
        )

    expired = create_root_selection(owner, root_path, path=db_path, now=20_000)
    with pytest.raises(ValueError, match="Invalid, expired"):
        consume_root_selection(
            owner, expired["selection_handle"], "Expired",
            ["browse", "read"], path=db_path, now=20_300,
        )


@pytest.mark.skipif(os.name != "posix", reason="first secure adapter uses POSIX directory descriptors")
def test_native_folder_selection_detects_replaced_directory(tmp_path):
    db_path, owner = owner_db(tmp_path)
    root_path = tmp_path / "selected"
    root_path.mkdir()
    selection = create_root_selection(owner, root_path, path=db_path, now=30_000)
    root_path.rename(tmp_path / "old-selected")
    root_path.mkdir()
    with pytest.raises(RootNotFound, match="changed"):
        consume_root_selection(
            owner, selection["selection_handle"], "Selected",
            ["browse", "read"], path=db_path, now=30_001,
        )


@pytest.mark.skipif(os.name != "posix", reason="first secure adapter uses POSIX directory descriptors")
def test_register_root_lists_and_reads_only_inside_approved_root(tmp_path):
    db_path, owner = owner_db(tmp_path)
    root_path = tmp_path / "allowed"
    root_path.mkdir()
    (root_path / "reports").mkdir()
    (root_path / "reports" / "monthly.csv").write_text("month,total\nDec,42\n")
    root = register_root(
        owner, "Reports", root_path, {"list": True, "read": True},
        path=db_path,
    )
    assert set(root) == {"root_id", "display_name", "permissions", "created_at"}
    entries = list_local_directory(owner, root["root_id"], path=db_path)
    assert [item["name"] for item in entries] == ["reports"]
    with open_local_file(owner, root["root_id"], "reports/monthly.csv", path=db_path) as stream:
        assert stream.read().startswith(b"month,total")
    with pytest.raises(FilesystemAccessError, match="does not grant"):
        open_local_file(owner, root["root_id"], "reports/monthly.csv", access="write_new", path=db_path)
    with pytest.raises(RootNotFound):
        list_local_directory("different-owner", root["root_id"], path=db_path)


@pytest.mark.skipif(os.name != "posix", reason="first secure adapter uses POSIX directory descriptors")
def test_rejects_traversal_symlinks_and_non_regular_files(tmp_path):
    db_path, owner = owner_db(tmp_path)
    root_path = tmp_path / "allowed"
    root_path.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("secret")
    (root_path / "escape").symlink_to(outside)
    (root_path / "folder-link").symlink_to(tmp_path, target_is_directory=True)
    root = register_root(
        owner, "Safe", root_path, {"list": True, "read": True, "create": True},
        path=db_path,
    )
    with pytest.raises(ValueError, match="unsafe"):
        open_local_file(owner, root["root_id"], "../outside.txt", path=db_path)
    with pytest.raises(FilesystemAccessError):
        open_local_file(owner, root["root_id"], "escape", path=db_path)
    with pytest.raises(FilesystemAccessError):
        list_local_directory(owner, root["root_id"], "folder-link", path=db_path)
    entries = list_local_directory(owner, root["root_id"], path=db_path)
    assert next(item for item in entries if item["name"] == "escape")["kind"] == "other"


@pytest.mark.skipif(os.name != "posix", reason="first secure adapter uses POSIX directory descriptors")
def test_write_new_is_exclusive_and_root_replacement_is_detected(tmp_path):
    db_path, owner = owner_db(tmp_path)
    root_path = tmp_path / "allowed"
    root_path.mkdir()
    root = register_root(
        owner, "Writable", root_path, {"list": True, "create": True},
        path=db_path,
    )
    with open_local_file(owner, root["root_id"], "new.bin", access="write_new", path=db_path) as stream:
        stream.write(b"new data")
    with pytest.raises(FilesystemAccessError):
        open_local_file(owner, root["root_id"], "new.bin", access="write_new", path=db_path)
    renamed = tmp_path / "old-root"
    root_path.rename(renamed)
    root_path.mkdir()
    with pytest.raises(RootNotFound, match="replaced"):
        open_local_file(owner, root["root_id"], "another.bin", access="write_new", path=db_path)


@pytest.mark.skipif(os.name != "posix", reason="first secure adapter uses POSIX directory descriptors")
def test_registration_requires_existing_absolute_directory_and_valid_permissions(tmp_path):
    db_path, owner = owner_db(tmp_path)
    with pytest.raises(ValueError, match="absolute"):
        register_root(owner, "Relative", "relative/path", {"read": True}, path=db_path)
    file_path = tmp_path / "not-a-directory"
    file_path.write_text("x")
    with pytest.raises(ValueError, match="directory"):
        register_root(owner, "File", file_path, {"read": True}, path=db_path)
    with pytest.raises(ValueError, match="permissions"):
        register_root(owner, "Bad permissions", tmp_path, {"read": "yes"}, path=db_path)


@pytest.mark.skipif(os.name != "posix", reason="first secure adapter uses POSIX directory descriptors")
def test_root_grant_can_be_revoked(tmp_path):
    db_path, owner = owner_db(tmp_path)
    root_path = tmp_path / "allowed"
    root_path.mkdir()
    root = register_root(owner, "Revocable", root_path, {"list": True}, path=db_path)
    assert disable_root(owner, root["root_id"], path=db_path) is True
    assert disable_root(owner, root["root_id"], path=db_path) is False
    with pytest.raises(RootNotFound):
        list_local_directory(owner, root["root_id"], path=db_path)


@pytest.mark.skipif(os.name != "posix", reason="first secure adapter uses POSIX directory descriptors")
def test_root_listing_exposes_only_opaque_public_metadata(tmp_path):
    db_path, owner = owner_db(tmp_path)
    root_path = tmp_path / "private-documents"
    root_path.mkdir()
    root = register_root(
        owner, "Documents", root_path, {"list": True, "read": True}, path=db_path,
    )
    listed = list_roots(owner, path=db_path)
    assert len(listed) == 1
    assert listed[0]["id"] == root["root_id"]
    assert listed[0]["display_name"] == "Documents"
    assert listed[0]["permissions"] == ["list", "read"]
    assert listed[0]["enabled"] is True
    assert listed[0]["availability"] == "available"
    assert "canonical_path" not in listed[0]
    assert str(root_path) not in repr(listed)


@pytest.mark.skipif(os.name != "posix", reason="first secure adapter uses POSIX directory descriptors")
def test_staging_file_promotes_atomically_and_honours_conflict_policies(tmp_path):
    db_path, owner = owner_db(tmp_path)
    root_path = tmp_path / "destination"
    root_path.mkdir()
    root = register_root(
        owner, "Downloads", root_path,
        {"list": True, "create": True, "rename": True, "read": True}, path=db_path,
    )
    stage, stream = create_staging_file(owner, root["root_id"], "report.txt", path=db_path)
    stream.write(b"verified payload")
    stream.flush()
    os.fsync(stream.fileno())
    stream.close()
    result = finalise_staging_file(owner, root["root_id"], "report.txt", stage, "ask", path=db_path)
    assert result == {"status": "completed", "destination_name": "report.txt", "size_bytes": 16}
    assert (root_path / "report.txt").read_bytes() == b"verified payload"

    stage, stream = create_staging_file(owner, root["root_id"], "report.txt", path=db_path)
    stream.write(b"replacement")
    stream.close()
    with pytest.raises(LocalConflictError, match="already exists"):
        finalise_staging_file(owner, root["root_id"], "report.txt", stage, "ask", path=db_path)
    assert discard_staging_file(owner, root["root_id"], "report.txt", stage, path=db_path) is True

    stage, stream = create_staging_file(owner, root["root_id"], "report.txt", path=db_path)
    stream.write(b"replacement")
    stream.close()
    skipped = finalise_staging_file(owner, root["root_id"], "report.txt", stage, "skip", path=db_path)
    assert skipped["status"] == "skipped"
    assert (root_path / "report.txt").read_bytes() == b"verified payload"

    stage, stream = create_staging_file(owner, root["root_id"], "report.txt", path=db_path)
    stream.write(b"overwritten")
    stream.close()
    replaced = finalise_staging_file(owner, root["root_id"], "report.txt", stage, "overwrite", path=db_path)
    assert replaced["status"] == "completed"
    assert (root_path / "report.txt").read_bytes() == b"overwritten"

    stage, stream = create_staging_file(owner, root["root_id"], "report.txt", path=db_path)
    stream.write(b"renamed")
    stream.close()
    renamed = finalise_staging_file(owner, root["root_id"], "report.txt", stage, "rename", path=db_path)
    assert renamed["destination_name"] == "report (1).txt"
    assert (root_path / "report (1).txt").read_bytes() == b"renamed"


@pytest.mark.skipif(os.name != "posix", reason="first secure adapter uses POSIX directory descriptors")
def test_staging_requires_create_and_rename_permissions(tmp_path):
    db_path, owner = owner_db(tmp_path)
    root_path = tmp_path / "destination"
    root_path.mkdir()
    root = register_root(owner, "Limited", root_path, {"create": True}, path=db_path)
    with pytest.raises(FilesystemAccessError, match="finalisation"):
        create_staging_file(owner, root["root_id"], "report.txt", path=db_path)
