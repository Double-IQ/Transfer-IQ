from __future__ import annotations

import os
from pathlib import Path

import pytest
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Win32 handle adapter")

from windows_paths import open_checked_windows_file


def test_handle_adapter_opens_regular_file_without_following_final_component(tmp_path: Path) -> None:
    target = tmp_path / "metadata.json"
    target.write_text('{"ok": true}', encoding="utf-8")
    fd = open_checked_windows_file(
        target, access="read", disposition="open_existing",
        os_flags=os.O_RDONLY | os.O_BINARY,
    )
    with os.fdopen(fd, "r", encoding="utf-8") as stream:
        assert stream.read() == '{"ok": true}'


def test_handle_adapter_rejects_directory_as_file(tmp_path: Path) -> None:
    with pytest.raises(OSError, match="regular file"):
        open_checked_windows_file(
            tmp_path, access="read", disposition="open_existing",
            os_flags=os.O_RDONLY | os.O_BINARY,
        )


def test_handle_adapter_rejects_final_component_symlink_when_available(tmp_path: Path) -> None:
    target = tmp_path / "target.json"
    link = tmp_path / "link.json"
    target.write_text('{"secret": false}', encoding="utf-8")
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("Windows symlink creation is not permitted on this runner")
    with pytest.raises(OSError, match="reparse point"):
        open_checked_windows_file(
            link, access="read", disposition="open_existing",
            os_flags=os.O_RDONLY | os.O_BINARY,
        )



def test_handle_adapter_rejects_reparse_point_in_ancestor_chain(tmp_path: Path) -> None:
    target_dir = tmp_path / "real-directory"
    target_dir.mkdir()
    junction = tmp_path / "directory-junction"
    result = __import__("subprocess").run(
        ["cmd", "/c", "mklink", "/J", str(junction), str(target_dir)],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        pytest.skip("Windows runner cannot create directory junctions")
    target_file = target_dir / "inside.json"
    target_file.write_text('{"inside": true}', encoding="utf-8")
    with pytest.raises(OSError, match="reparse point"):
        open_checked_windows_file(
            junction / "inside.json", access="read", disposition="open_existing",
            os_flags=os.O_RDONLY | os.O_BINARY,
        )
