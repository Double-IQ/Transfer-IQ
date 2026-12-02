"""Handle-level Windows path opening that refuses reparse-point targets.

The caller must also keep the engine-owned parent directory ACL-restricted.
Opening the final component with OPEN_REPARSE_POINT prevents following a
final-component junction/symlink; the opened handle's attributes are checked
before it is converted to a Python file descriptor.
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
    flags = 0x00200000 | 0x02000000  # OPEN_REPARSE_POINT | BACKUP_SEMANTICS
    handle = create_file(
        str(Path(path)), access_flags[access], 0x1 | 0x2, None,
        dispositions[disposition], flags, None,
    )
    if handle == invalid_handle:
        raise ctypes.WinError(ctypes.get_last_error())

    try:
        info = FILE_ATTRIBUTE_TAG_INFO()
        # FileAttributeTagInfo is information class 9.
        if not get_info(handle, 9, ctypes.byref(info), ctypes.sizeof(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        if info.FileAttributes & 0x0400:  # FILE_ATTRIBUTE_REPARSE_POINT
            raise OSError("Windows path resolves to a reparse point")
        if info.FileAttributes & 0x0010:  # FILE_ATTRIBUTE_DIRECTORY
            raise OSError("expected a regular file, found a directory")
        fd = msvcrt.open_osfhandle(handle, os_flags)
        handle = None
        return fd
    finally:
        if handle not in (None, invalid_handle):
            close_handle(handle)
