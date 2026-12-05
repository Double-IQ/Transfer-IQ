"""Engine-owned, owner-scoped local filesystem roots.

The browser receives opaque root IDs only. Absolute paths remain in the private
engine database and every access is anchored by directory descriptors with
no-follow traversal (POSIX platforms only for this first adapter).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import stat
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from .database import connect


class FilesystemAccessError(RuntimeError):
    pass


class RootNotFound(FilesystemAccessError):
    pass


class FilesystemPlatformUnsupported(FilesystemAccessError):
    pass


class FilesystemPickerUnavailable(FilesystemAccessError):
    pass


def select_directory() -> str | None:
    """Open a native directory chooser in an isolated local desktop process.

    The selected path is returned only to the engine process. It is never
    accepted from or returned to the browser. A child process keeps GUI
    toolkits on their own main thread and isolates the modal dialog from the
    async API server.
    """
    _require_posix()
    picker_script = (
        "import json, tkinter as tk; "
        "from tkinter import filedialog; "
        "root=tk.Tk(); root.withdraw(); root.attributes('-topmost', True); "
        "selected=filedialog.askdirectory(parent=root, "
        "title='Choose a TransferIQ folder', mustexist=True); "
        "root.destroy(); print(json.dumps(selected))"
    )
    if getattr(sys, "frozen", False):
        picker_executable = Path(sys.executable).with_name(
            "transferiq-picker" + (".exe" if os.name == "nt" else "")
        )
        command = [str(picker_executable)]
    else:
        command = [sys.executable, "-c", picker_script]
    try:
        result = subprocess.run(
            command,
            stdin=subprocess.DEVNULL, capture_output=True, text=True,
            timeout=180, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise FilesystemPickerUnavailable(
            "The native folder picker could not start or timed out"
        ) from exc
    if result.returncode != 0:
        raise FilesystemPickerUnavailable(
            "The native folder picker is unavailable in this desktop session"
        )
    try:
        selected = json.loads(result.stdout.strip())
    except (ValueError, TypeError) as exc:
        raise FilesystemPickerUnavailable(
            "The native folder picker returned an invalid selection"
        ) from exc
    if selected is None or selected == "":
        return None
    if not isinstance(selected, str):
        raise FilesystemPickerUnavailable("The native folder picker returned an invalid selection")
    return selected


def _require_posix() -> None:
    if os.name != "posix" or not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY"):
        raise FilesystemPlatformUnsupported(
            "Secure local-root access is not yet supported by this engine platform"
        )


def _segments(relative_path: str) -> list[str]:
    if (not isinstance(relative_path, str) or not relative_path or len(relative_path) > 4096
            or "\x00" in relative_path or "\\" in relative_path or relative_path.startswith("/")):
        raise ValueError("Local path must be a non-empty relative path")
    parts = relative_path.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError("Local path contains an unsafe component")
    return parts


def _open_absolute_directory(path: str) -> int:
    """Open every path component without following symlinks."""
    _require_posix()
    if not os.path.isabs(path):
        raise ValueError("Registered root path must be absolute")
    fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        for component in [p for p in path.split("/") if p]:
            next_fd = os.open(
                component,
                os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
                dir_fd=fd,
            )
            os.close(fd)
            fd = next_fd
        return fd
    except Exception:
        os.close(fd)
        raise


def register_root(owner_id: str, display_name: str, selected_path: str | os.PathLike,
                  permissions: dict, *, path=None) -> dict:
    """Bind a path selected by a trusted local provisioning flow to an opaque ID.

    Do not expose selected_path as a public API parameter. The caller must be a
    trusted local setup/provisioning component, not an untrusted browser request.
    """
    _require_posix()
    if not isinstance(owner_id, str) or not owner_id:
        raise ValueError("Invalid owner")
    if not isinstance(display_name, str) or not display_name.strip() or len(display_name.strip()) > 120:
        raise ValueError("Invalid root display name")
    if not isinstance(permissions, dict) or not permissions or set(permissions) - {
        "list", "read", "write", "create", "rename", "delete"
    } or any(type(v) is not bool for v in permissions.values()):
        raise ValueError("Invalid root permissions")
    if not any(permissions.values()):
        raise ValueError("At least one root permission must be granted")
    candidate = Path(selected_path).expanduser()
    if not candidate.is_absolute():
        raise ValueError("Selected root must be an absolute path")
    try:
        canonical = str(candidate.resolve(strict=True))
    except OSError as exc:
        raise ValueError("Selected folder is no longer available") from exc
    try:
        fd = _open_absolute_directory(canonical)
    except OSError as exc:
        raise ValueError("Selected root is not an accessible directory") from exc
    try:
        info = os.fstat(fd)
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("Selected root is not a directory")
    finally:
        os.close(fd)

    root_id = str(uuid.uuid4())
    root_ref = secrets.token_urlsafe(32)
    now = int(time.time())
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM owners WHERE owner_id=?", (owner_id,)).fetchone() is None:
            raise ValueError("Owner not found")
        db.execute(
            """INSERT INTO filesystem_roots
               (root_id,owner_id,display_name,engine_path_ref,permissions_json,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?)""",
            (root_id, owner_id, display_name.strip(), root_ref,
             json.dumps(permissions, separators=(",", ":"), sort_keys=True), now, now),
        )
        db.execute(
            """INSERT INTO filesystem_root_bindings
               (root_id,owner_id,canonical_path,device_id,inode_id,created_at)
               VALUES(?,?,?,?,?,?)""",
            (root_id, owner_id, canonical, info.st_dev, info.st_ino, now),
        )
        db.commit()
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()
    return {"root_id": root_id, "display_name": display_name.strip(),
            "permissions": dict(permissions), "created_at": now}


def create_root_selection(owner_id: str, selected_path: str | os.PathLike, *,
                         path=None, now: int | None = None) -> dict:
    """Create a five-minute opaque capability for a path chosen by the OS picker."""
    _require_posix()
    if not isinstance(owner_id, str) or not owner_id:
        raise ValueError("Invalid owner")
    candidate = Path(selected_path).expanduser()
    if not candidate.is_absolute():
        raise ValueError("Selected root must be an absolute path")
    canonical = str(candidate.resolve(strict=True))
    try:
        fd = _open_absolute_directory(canonical)
    except OSError as exc:
        raise ValueError("Selected root is not an accessible directory") from exc
    try:
        info = os.fstat(fd)
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("Selected root is not a directory")
        device_id, inode_id = info.st_dev, info.st_ino
    finally:
        os.close(fd)

    handle = secrets.token_urlsafe(32)
    selection_hash = hashlib.sha256(handle.encode("utf-8")).hexdigest()
    current = int(time.time()) if now is None else now
    expires_at = current + 300
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM owners WHERE owner_id=?", (owner_id,)).fetchone() is None:
            raise ValueError("Owner not found")
        db.execute(
            "DELETE FROM filesystem_root_selections WHERE expires_at<=? OR "
            "(consumed_at IS NOT NULL AND consumed_at<?)",
            (current, current - 86400),
        )
        db.execute(
            """INSERT INTO filesystem_root_selections
               (selection_hash,owner_id,canonical_path,device_id,inode_id,created_at,expires_at)
               VALUES(?,?,?,?,?,?,?)""",
            (selection_hash, owner_id, canonical, device_id, inode_id, current, expires_at),
        )
        db.commit()
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()
    return {
        "selection_handle": handle,
        "display_name": Path(canonical).name or "Selected folder",
        "expires_at": expires_at,
    }


def consume_root_selection(owner_id: str, selection_handle: str, display_name: str,
                           permissions: list[str], *, path=None,
                           now: int | None = None) -> dict:
    """Consume a picker capability once and atomically create the root grant."""
    allowed = {"browse", "read", "write", "rename", "delete"}
    if (not isinstance(selection_handle, str) or len(selection_handle) < 40
            or len(selection_handle) > 128):
        raise ValueError("Invalid or expired folder selection")
    if (not isinstance(display_name, str) or not display_name.strip()
            or len(display_name.strip()) > 120):
        raise ValueError("Invalid root display name")
    if (not isinstance(permissions, list) or not permissions
            or len(set(permissions)) != len(permissions)
            or set(permissions) - allowed or "browse" not in permissions
            or not ({"read", "write"} & set(permissions))):
        raise ValueError("Invalid root permissions")
    internal_permissions = {
        "list": "browse" in permissions,
        "read": "read" in permissions,
        "create": "write" in permissions,
        "rename": "rename" in permissions,
        "delete": "delete" in permissions,
    }
    if internal_permissions["create"] and not internal_permissions["rename"]:
        raise ValueError("Write access also requires rename permission for safe staging")
    current = int(time.time()) if now is None else now
    selection_hash = hashlib.sha256(selection_handle.encode("utf-8")).hexdigest()
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        selection = db.execute(
            """SELECT canonical_path,device_id,inode_id,expires_at,consumed_at
               FROM filesystem_root_selections
               WHERE selection_hash=? AND owner_id=?""",
            (selection_hash, owner_id),
        ).fetchone()
        if (selection is None or selection["consumed_at"] is not None
                or selection["expires_at"] <= current):
            raise ValueError("Invalid, expired or already-used folder selection")
        try:
            fd = _open_absolute_directory(selection["canonical_path"])
        except (OSError, ValueError) as exc:
            raise RootNotFound("Selected folder is no longer available") from exc
        try:
            info = os.fstat(fd)
            if (info.st_dev != selection["device_id"]
                    or info.st_ino != selection["inode_id"]):
                raise RootNotFound("Selected folder changed; choose it again")
        finally:
            os.close(fd)

        root_id = str(uuid.uuid4())
        root_ref = secrets.token_urlsafe(32)
        now_value = current
        db.execute(
            """UPDATE filesystem_root_selections SET consumed_at=?
               WHERE selection_hash=? AND owner_id=? AND consumed_at IS NULL""",
            (now_value, selection_hash, owner_id),
        )
        if db.execute("SELECT changes()").fetchone()[0] != 1:
            raise ValueError("Folder selection has already been used")
        db.execute(
            """INSERT INTO filesystem_roots
               (root_id,owner_id,display_name,engine_path_ref,permissions_json,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?)""",
            (root_id, owner_id, display_name.strip(), root_ref,
             json.dumps(internal_permissions, separators=(",", ":"), sort_keys=True),
             now_value, now_value),
        )
        db.execute(
            """INSERT INTO filesystem_root_bindings
               (root_id,owner_id,canonical_path,device_id,inode_id,created_at)
               VALUES(?,?,?,?,?,?)""",
            (root_id, owner_id, selection["canonical_path"],
             selection["device_id"], selection["inode_id"], now_value),
        )
        db.commit()
        return {
            "id": root_id, "display_name": display_name.strip(),
            "permissions": [name for name, granted in internal_permissions.items() if granted],
            "enabled": True, "availability": "available", "version": 1,
        }
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()


def _root_record(owner_id: str, root_id: str, required_permission: str, db_path=None):
    db = connect(db_path)
    try:
        row = db.execute(
            """SELECT r.root_id,r.permissions_json,b.canonical_path,b.device_id,b.inode_id
               FROM filesystem_roots r JOIN filesystem_root_bindings b
                 ON b.root_id=r.root_id AND b.owner_id=r.owner_id
               WHERE r.owner_id=? AND r.root_id=? AND r.disabled_at IS NULL
                 AND b.disabled_at IS NULL""",
            (owner_id, root_id),
        ).fetchone()
        if row is None:
            raise RootNotFound("Local root is unavailable")
        permissions = json.loads(row["permissions_json"])
        if permissions.get(required_permission) is not True:
            raise FilesystemAccessError("Local root does not grant this operation")
        return dict(row)
    finally:
        db.close()


def _open_registered_root(record: dict) -> int:
    try:
        fd = _open_absolute_directory(record["canonical_path"])
    except (OSError, ValueError) as exc:
        raise RootNotFound("Local root is unavailable or its path changed") from exc
    info = os.fstat(fd)
    if info.st_dev != record["device_id"] or info.st_ino != record["inode_id"]:
        os.close(fd)
        raise RootNotFound("Local root was replaced; re-register it before use")
    return fd


def _open_parent(root_fd: int, parts: list[str]) -> tuple[int, str]:
    current = os.dup(root_fd)
    try:
        for component in parts[:-1]:
            nxt = os.open(
                component,
                os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
                dir_fd=current,
            )
            os.close(current)
            current = nxt
        return current, parts[-1]
    except Exception:
        os.close(current)
        raise


def open_local_file(owner_id: str, root_id: str, relative_path: str, *,
                    access: str = "read", path=None):
    """Open a file beneath an approved root without following symlinks.

    access='read' opens an existing regular file.
    access='write_new' creates a new file exclusively; overwrite/finalisation
    is intentionally a separate operation.
    """
    if access not in {"read", "write_new"}:
        raise ValueError("Unsupported local file access mode")
    parts = _segments(relative_path)
    permission = "read" if access == "read" else "create"
    record = _root_record(owner_id, root_id, permission, path)
    root_fd = _open_registered_root(record)
    parent_fd = None
    try:
        parent_fd, name = _open_parent(root_fd, parts)
        if access == "read":
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC
        else:
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
        file_fd = os.open(name, flags, 0o600, dir_fd=parent_fd)
        info = os.fstat(file_fd)
        if not stat.S_ISREG(info.st_mode):
            os.close(file_fd)
            raise FilesystemAccessError("Only regular files can be transferred")
        return os.fdopen(file_fd, "rb" if access == "read" else "wb")
    except OSError as exc:
        raise FilesystemAccessError("Local file could not be opened safely") from exc
    finally:
        if parent_fd is not None:
            os.close(parent_fd)
        os.close(root_fd)


def list_local_directory(owner_id: str, root_id: str, relative_path: str = ".", *, path=None) -> list[dict]:
    """List one directory; symlinks are reported as non-traversable entries."""
    if relative_path == ".":
        parts = []
    else:
        parts = _segments(relative_path)
    record = _root_record(owner_id, root_id, "list", path)
    root_fd = _open_registered_root(record)
    current = os.dup(root_fd)
    os.close(root_fd)
    try:
        for component in parts:
            nxt = os.open(
                component,
                os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
                dir_fd=current,
            )
            os.close(current)
            current = nxt
        entries = []
        for name in sorted(os.listdir(current), key=str.casefold):
            try:
                info = os.stat(name, dir_fd=current, follow_symlinks=False)
                kind = "directory" if stat.S_ISDIR(info.st_mode) else (
                    "file" if stat.S_ISREG(info.st_mode) else "other"
                )
                entries.append({
                    "name": name, "kind": kind,
                    "size_bytes": info.st_size if kind == "file" else None,
                    "modified_at": datetime.fromtimestamp(info.st_mtime, timezone.utc).isoformat().replace("+00:00", "Z"),
                    "permissions": None,
                    "capabilities": ["browse"] if kind == "directory" else (["read"] if kind == "file" else []),
                })
            except FileNotFoundError:
                continue
        return entries
    except OSError as exc:
        raise FilesystemAccessError("Local directory could not be listed safely") from exc
    finally:
        os.close(current)


def disable_root(owner_id: str, root_id: str, *, path=None) -> bool:
    """Revoke an owner's root grant; future opens fail immediately."""
    now = int(time.time())
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT root_id FROM filesystem_roots WHERE owner_id=? AND root_id=? AND disabled_at IS NULL",
            (owner_id, root_id),
        ).fetchone()
        if row is None:
            db.commit()
            return False
        db.execute(
            "UPDATE filesystem_roots SET disabled_at=?,updated_at=?,version=version+1 WHERE root_id=?",
            (now, now, root_id),
        )
        db.execute(
            "UPDATE filesystem_root_bindings SET disabled_at=? WHERE root_id=? AND disabled_at IS NULL",
            (now, root_id),
        )
        db.commit()
        return True
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()


def list_roots(owner_id: str, *, path=None) -> list[dict]:
    """Return only public root metadata; never disclose engine filesystem paths."""
    db = connect(path)
    try:
        rows = db.execute(
            """SELECT r.root_id,r.display_name,r.permissions_json,r.created_at,r.version
               FROM filesystem_roots r JOIN filesystem_root_bindings b
                 ON b.root_id=r.root_id AND b.owner_id=r.owner_id
               WHERE r.owner_id=? AND r.disabled_at IS NULL AND b.disabled_at IS NULL
               ORDER BY r.display_name COLLATE NOCASE,r.root_id""",
            (owner_id,),
        ).fetchall()
        return [
            {"id": row["root_id"], "display_name": row["display_name"],
             "permissions": [name for name, granted in json.loads(row["permissions_json"]).items() if granted],
             "enabled": True, "availability": "available", "version": row["version"]}
            for row in rows
        ]
    finally:
        db.close()


class LocalConflictError(FilesystemAccessError):
    pass


def create_staging_file(owner_id: str, root_id: str, destination_path: str, *,
                        path=None) -> tuple[str, object]:
    """Create a private temporary file beside its eventual destination.

    The caller streams bytes into the returned binary file object, flushes and
    closes it, then calls finalise_staging_file. Intermediate directories must
    already exist; no parent directory is implicitly created.
    """
    parts = _segments(destination_path)
    record = _root_record(owner_id, root_id, "create", path)
    if json.loads(record["permissions_json"]).get("rename") is not True:
        raise FilesystemAccessError("Local root does not grant finalisation")
    root_fd = _open_registered_root(record)
    parent_fd = None
    try:
        parent_fd, _destination_name = _open_parent(root_fd, parts)
        staging_name = ".transferiq-" + uuid.uuid4().hex + ".part"
        fd = os.open(
            staging_name,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
            0o600,
            dir_fd=parent_fd,
        )
        return staging_name, os.fdopen(fd, "wb")
    except OSError as exc:
        raise FilesystemAccessError("Unable to create a safe staging file") from exc
    finally:
        if parent_fd is not None:
            os.close(parent_fd)
        os.close(root_fd)


def finalise_staging_file(owner_id: str, root_id: str, destination_path: str,
                          staging_name: str, conflict_policy: str, *, path=None) -> dict:
    """Atomically promote a verified same-directory staging file."""
    if conflict_policy not in {"ask", "skip", "overwrite", "rename"}:
        raise ValueError("Invalid conflict policy")
    if not isinstance(staging_name, str) or not re.fullmatch(r"\.transferiq-[0-9a-f]{32}\.part", staging_name):
        raise ValueError("Invalid staging file reference")
    parts = _segments(destination_path)
    record = _root_record(owner_id, root_id, "rename", path)
    root_fd = _open_registered_root(record)
    parent_fd = None
    try:
        parent_fd, destination_name = _open_parent(root_fd, parts)
        stage_fd = os.open(
            staging_name, os.O_WRONLY | os.O_NOFOLLOW | os.O_CLOEXEC,
            dir_fd=parent_fd,
        )
        try:
            stage_info = os.fstat(stage_fd)
            if not stat.S_ISREG(stage_info.st_mode):
                raise FilesystemAccessError("Staging object is not a regular file")
            os.fsync(stage_fd)
        finally:
            os.close(stage_fd)

        target_name = destination_name
        exists = True
        try:
            target_info = os.stat(target_name, dir_fd=parent_fd, follow_symlinks=False)
            if stat.S_ISDIR(target_info.st_mode):
                raise LocalConflictError("Destination is a directory")
        except FileNotFoundError:
            exists = False

        if exists and conflict_policy == "ask":
            raise LocalConflictError("Destination already exists; user resolution is required")
        if exists and conflict_policy == "skip":
            os.unlink(staging_name, dir_fd=parent_fd)
            os.fsync(parent_fd)
            return {"status": "skipped", "destination_name": target_name, "size_bytes": stage_info.st_size}
        if exists and conflict_policy == "rename":
            original = PurePosixPath(destination_name)
            stem, suffix = original.stem, original.suffix
            for index in range(1, 10000):
                candidate = f"{stem} ({index}){suffix}"
                try:
                    os.link(staging_name, candidate, src_dir_fd=parent_fd,
                            dst_dir_fd=parent_fd, follow_symlinks=False)
                    os.unlink(staging_name, dir_fd=parent_fd)
                    os.fsync(parent_fd)
                    target_name = candidate
                    return {"status": "completed", "destination_name": target_name,
                            "size_bytes": stage_info.st_size}
                except FileExistsError:
                    continue
            raise LocalConflictError("Unable to find an unused destination name")
        if conflict_policy == "overwrite" and exists:
            os.replace(staging_name, target_name, src_dir_fd=parent_fd, dst_dir_fd=parent_fd)
        else:
            try:
                os.link(staging_name, target_name, src_dir_fd=parent_fd,
                        dst_dir_fd=parent_fd, follow_symlinks=False)
            except FileExistsError as exc:
                raise LocalConflictError("Destination appeared during finalisation") from exc
            os.unlink(staging_name, dir_fd=parent_fd)
        os.fsync(parent_fd)
        return {"status": "completed", "destination_name": target_name,
                "size_bytes": stage_info.st_size}
    except OSError as exc:
        raise FilesystemAccessError("Unable to finalise the local staging file safely") from exc
    finally:
        if parent_fd is not None:
            os.close(parent_fd)
        os.close(root_fd)


def discard_staging_file(owner_id: str, root_id: str, destination_path: str,
                         staging_name: str, *, path=None) -> bool:
    """Remove only the named private staging file beneath its approved root."""
    if not isinstance(staging_name, str) or not re.fullmatch(r"\.transferiq-[0-9a-f]{32}\.part", staging_name):
        raise ValueError("Invalid staging file reference")
    parts = _segments(destination_path)
    record = _root_record(owner_id, root_id, "create", path)
    root_fd = _open_registered_root(record)
    parent_fd = None
    try:
        parent_fd, _destination_name = _open_parent(root_fd, parts)
        try:
            os.unlink(staging_name, dir_fd=parent_fd)
            return True
        except FileNotFoundError:
            return False
    except OSError as exc:
        raise FilesystemAccessError("Unable to remove the local staging file safely") from exc
    finally:
        if parent_fd is not None:
            os.close(parent_fd)
        os.close(root_fd)
