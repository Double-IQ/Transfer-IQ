"""Windows engine-root ACL provisioning and verification.

The engine data directory is private to the selected engine identity plus
LocalSystem and the local Administrators group. The DACL is protected from
inheritance and grants inheritable full control only to those principals.
This module is a PoC adapter; packaging must supply the actual engine SID.
"""
from __future__ import annotations

import os
from pathlib import Path


def _windows_security_api():
    if os.name != "nt":
        raise OSError("Windows ACL adapter used on a non-Windows platform")
    import ctypes
    from ctypes import wintypes

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    return ctypes, wintypes, advapi, kernel


def secure_engine_directory(path: str | Path, principal_sid: str) -> None:
    """Create/apply a protected DACL for SYSTEM, Administrators and engine SID."""
    ctypes, wintypes, advapi, kernel = _windows_security_api()
    target = Path(path)
    # Provision only a new, empty engine root. Reusing an existing directory
    # could leave pre-existing descendants with broader inherited ACLs.
    target.mkdir(parents=False, exist_ok=False)

    convert_sddl = advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW
    convert_sddl.argtypes = (wintypes.LPCWSTR, wintypes.DWORD,
                             ctypes.POINTER(wintypes.LPVOID), ctypes.POINTER(wintypes.DWORD))
    convert_sddl.restype = wintypes.BOOL
    get_dacl = advapi.GetSecurityDescriptorDacl
    get_dacl.argtypes = (wintypes.LPVOID, ctypes.POINTER(wintypes.BOOL),
                         ctypes.POINTER(wintypes.LPVOID), ctypes.POINTER(wintypes.BOOL))
    get_dacl.restype = wintypes.BOOL
    set_security = advapi.SetNamedSecurityInfoW
    set_security.argtypes = (wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD,
                             wintypes.LPVOID, wintypes.LPVOID, wintypes.LPVOID, wintypes.LPVOID)
    set_security.restype = wintypes.DWORD
    local_free = kernel.LocalFree
    local_free.argtypes = (wintypes.HLOCAL,)
    local_free.restype = wintypes.HLOCAL

    # Validate the supplied SID via the Windows SID parser before embedding it.
    sid_ptr = wintypes.LPVOID()
    convert_sid = advapi.ConvertStringSidToSidW
    convert_sid.argtypes = (wintypes.LPCWSTR, ctypes.POINTER(wintypes.LPVOID))
    convert_sid.restype = wintypes.BOOL
    if not convert_sid(principal_sid, ctypes.byref(sid_ptr)):
        raise ctypes.WinError(ctypes.get_last_error())
    local_free(sid_ptr)

    sddl = f"D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;{principal_sid})"
    descriptor = wintypes.LPVOID()
    if not convert_sddl(sddl, 1, ctypes.byref(descriptor), None):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        present, dacl, defaulted = wintypes.BOOL(), wintypes.LPVOID(), wintypes.BOOL()
        if not get_dacl(descriptor, ctypes.byref(present), ctypes.byref(dacl),
                        ctypes.byref(defaulted)):
            raise ctypes.WinError(ctypes.get_last_error())
        if not present.value or not dacl.value:
            raise OSError("generated engine directory DACL is unexpectedly empty")
        # SE_FILE_OBJECT=1; DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION.
        result = set_security(str(target), 1, 0x00000004 | 0x80000000,
                              None, None, dacl, None)
        if result:
            raise OSError(result, "SetNamedSecurityInfoW failed")
    finally:
        local_free(descriptor)

    verify_engine_directory_acl(target, principal_sid)


def verify_engine_directory_acl(path: str | Path, principal_sid: str) -> None:
    """Fail closed unless the protected DACL contains only the three allowed SIDs."""
    ctypes, wintypes, advapi, kernel = _windows_security_api()
    target = str(Path(path))
    descriptor = wintypes.LPVOID()
    get_security = advapi.GetNamedSecurityInfoW
    get_security.argtypes = (wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD,
                             ctypes.POINTER(wintypes.LPVOID), ctypes.POINTER(wintypes.LPVOID),
                             ctypes.POINTER(wintypes.LPVOID), ctypes.POINTER(wintypes.LPVOID),
                             ctypes.POINTER(wintypes.LPVOID))
    get_security.restype = wintypes.DWORD
    result = get_security(target, 1, 0x00000004,
                          None, None, None, None, ctypes.byref(descriptor))
    if result:
        raise OSError(result, "GetNamedSecurityInfoW failed")
    try:
        convert_to_sddl = advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW
        convert_to_sddl.argtypes = (wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD,
                                    ctypes.POINTER(wintypes.LPWSTR), ctypes.POINTER(wintypes.DWORD))
        convert_to_sddl.restype = wintypes.BOOL
        text_ptr = wintypes.LPWSTR()
        if not convert_to_sddl(descriptor, 1, 0x00000004,
                               ctypes.byref(text_ptr), None):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            sddl = text_ptr.value or ""
        finally:
            kernel.LocalFree(ctypes.cast(text_ptr, wintypes.HLOCAL))
    finally:
        kernel.LocalFree(descriptor)

    # The DACL must be protected and may contain only full-control allow ACEs
    # for SYSTEM, Administrators and the configured engine identity.
    if "D:P" not in sddl:
        raise OSError("engine directory DACL is not protected from inheritance")
    allowed = {"SY", "BA", principal_sid}
    dacl_text = sddl.split("D:", 1)[1].split("S:", 1)[0]
    import re
    aces = re.findall(r"\(([^()]*)\)", dacl_text)
    if not aces:
        raise OSError("engine directory DACL contains no allow entries")
    seen = set()
    for ace in aces:
        fields = ace.split(";")
        if len(fields) != 6 or fields[0] != "A" or fields[2] != "FA":
            raise OSError("engine directory DACL contains a non-full-control or non-allow ACE")
        if fields[5] not in allowed or fields[5] in seen:
            raise OSError("engine directory DACL grants access to an unexpected principal")
        if "OI" not in fields[1] or "CI" not in fields[1]:
            raise OSError("engine directory DACL does not inherit to files and directories")
        seen.add(fields[5])
    if seen != allowed:
        raise OSError("engine directory DACL is missing a required principal")
