from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows ACL adapter")

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from windows_acl import secure_engine_directory, verify_engine_directory_acl


def current_user_sid() -> str:
    result = subprocess.run(
        ["whoami", "/user", "/fo", "csv", "/nh"],
        check=True, capture_output=True, text=True,
    )
    import csv
    row = next(csv.reader([result.stdout.strip()]))
    return row[-1].strip()


def test_secure_engine_directory_applies_and_verifies_private_dacl(tmp_path: Path) -> None:
    root = tmp_path / "engine-state"
    sid = current_user_sid()
    secure_engine_directory(root, sid)
    verify_engine_directory_acl(root, sid)


def test_acl_verifier_rejects_broad_everyone_access(tmp_path: Path) -> None:
    root = tmp_path / "engine-state"
    sid = current_user_sid()
    secure_engine_directory(root, sid)
    subprocess.run(
        ["icacls", str(root), "/grant", "*S-1-1-0:(OI)(CI)F"],
        check=True, capture_output=True, text=True,
    )
    with pytest.raises(OSError, match="unexpected principal"):
        verify_engine_directory_acl(root, sid)
