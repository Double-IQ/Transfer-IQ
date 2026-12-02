"""Handle-level Windows path opening that refuses reparse-point targets.

The caller must keep the engine-owned root ACL-restricted. Every ancestor is
opened without FILE_SHARE_DELETE and retained while the final file is opened,
so ordinary rename/replacement cannot swap an already-checked ancestor.
This is defence in depth, not a substitute for handle-relative NT opens.
"""
from __future__ import annotations

import os
from pathlib import Path


def open_checked_windows_file(
    path: str | Path,
    *,
    access: str,
    disposition: str,
    os_flags: int,
) -> int:
    if os.name != "nt":
        raise OSError("Windows checked-file adapter used on a non-Windows platform")

    import ctypes
    import msvcrt
    from ctypes import wintypes

    access_flags = {"read": 0x80000000, "readwrite": 0xC0000000}
    dispositions = {"open_existing": 3, "open_always": 4}
    if access not in access_flags or disposition not in dispositions:
        raise ValueError("unsupported Windows file open mode")

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create_file = kernel32.CreateFileW
    create_file.argtypes = (
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    )
    create_file.restype = wintypes.HANDLE
    get_info = kernel32.GetFileInformationByHandleEx
    get_info.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
    get_info.restype = wintypes.BOOL
    close_handle = kernel32.CloseHandle
    close_handle.argtypes = (wintypes.HANDLE,)
    close_handle.restype = wintypes.BOOL

    class FILE_ATTRIBUTE_TAG_INFO(ctypes.Structure):
        _fields_ = [("FileAttributes", wintypes.DWORD), ("ReparseTag", wintypes.DWORD)]

    invalid_handle = ctypes.c_void_p(-1).value
    open_flags = 0x00200000 | 0x02000000  # OPEN_REPARSE_POINT | BACKUP_SEMANTICS
    parent_handles = []

    def open_and_check(target: Path, desired_access: int, share_mode: int, *, directory: bool):
        handle = create_file(
            str(target), desired_access, share_mode, None, 3, open_flags, None
        )
        if handle == invalid_handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            info = FILE_ATTRIBUTE_TAG_INFO()
            # FileAttributeTagInfo is information class 9.
            if not get_info(handle, 9, ctypes.byref(info), ctypes.sizeof(info)):
                raise ctypes.WinError(ctypes.get_last_error())
            if info.FileAttributes & 0x0400:  # FILE_ATTRIBUTE_REPARSE_POINT
                raise OSError(f"Windows path component is a reparse point: {target}")
            is_directory = bool(info.FileAttributes & 0x0010)
            if is_directory != directory:
                expected = "directory" if directory else "regular file"
                raise OSError(f"expected a {expected}: {target}")
            return handle
        except BaseException:
            close_handle(handle)
            raise

    try:
        absolute = Path(path).absolute()
        # Walk from the volume/share root down to the final file's parent.
        # Do not share DELETE on these handles: while retained, checked parent
        # directory entries cannot ordinarily be renamed or replaced.
        for parent in reversed(absolute.parents):
            parent_handles.append(
                open_and_check(parent, 0x00000080, 0x1 | 0x2, directory=True)
            )

        final_handle = create_file(
            str(absolute), access_flags[access], 0x1 | 0x2 | 0x4, None,
            dispositions[disposition], open_flags, None,
        )
        if final_handle == invalid_handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            info = FILE_ATTRIBUTE_TAG_INFO()
            if not get_info(final_handle, 9, ctypes.byref(info), ctypes.sizeof(info)):
                raise ctypes.WinError(ctypes.get_last_error())
            if info.FileAttributes & 0x0400:
                raise OSError("Windows final path component is a reparse point")
            if info.FileAttributes & 0x0010:
                raise OSError("expected a regular file, found a directory")
            fd = msvcrt.open_osfhandle(final_handle, os_flags)
            final_handle = None
            return fd
        finally:
            if final_handle not in (None, invalid_handle):
                close_handle(final_handle)
    finally:
        for handle in reversed(parent_handles):
            close_handle(handle)
