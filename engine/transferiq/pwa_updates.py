"""Verified, rollback-safe incremental updates for the Linux PWA assets."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

from .database import database_path

ASSETS = {"index.html", "styles.css", "app.js", "manifest.webmanifest", "sw.js"}
MAX_ARCHIVE = 8 * 1024 * 1024
USER_AGENT = "TransferIQ-PWA-Updater"


class PwaUpdateError(Exception):
    pass


def installed_web_root() -> Path:
    return database_path().parent / "web"


def _download(url: str, limit: int) -> bytes:
    if not isinstance(url, str) or not url.startswith("https://"):
        raise PwaUpdateError("Update asset URL must use HTTPS")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            data = response.read(limit + 1)
    except Exception as exc:
        raise PwaUpdateError("Unable to download the PWA update") from exc
    if len(data) > limit:
        raise PwaUpdateError("PWA update exceeds the permitted size")
    return data


def _verify_archive(data: bytes, checksum_url: str) -> dict[str, bytes]:
    checksum_text = _download(checksum_url, 64 * 1024).decode("ascii")
    expected = {}
    for line in checksum_text.splitlines():
        parts = line.strip().split()
        if len(parts) == 2 and parts[1] == "TransferIQ-PWA-assets.zip":
            expected[parts[1]] = parts[0].lower()
    digest = hashlib.sha256(data).hexdigest()
    if expected.get("TransferIQ-PWA-assets.zip") != digest:
        raise PwaUpdateError("PWA archive checksum verification failed")
    result: dict[str, bytes] = {}
    try:
        with zipfile.ZipFile(__import__("io").BytesIO(data)) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)) or len(names) > len(ASSETS) + 1:
                raise PwaUpdateError("PWA archive contains unexpected entries")
            manifest = json.loads(archive.read("manifest.json"))
            hashes = manifest.get("files")
            if not isinstance(hashes, dict) or set(hashes) != ASSETS:
                raise PwaUpdateError("PWA manifest has an invalid asset list")
            for name in names:
                if name == "manifest.json":
                    continue
                path = PurePosixPath(name)
                if path.is_absolute() or len(path.parts) != 1 or name not in ASSETS:
                    raise PwaUpdateError("PWA archive contains an unsafe path")
                content = archive.read(name)
                if hashlib.sha256(content).hexdigest() != hashes[name]:
                    raise PwaUpdateError(f"Integrity check failed for {name}")
                result[name] = content
    except PwaUpdateError:
        raise
    except Exception as exc:
        raise PwaUpdateError("PWA archive is invalid") from exc
    if set(result) != ASSETS:
        raise PwaUpdateError("PWA archive is missing required assets")
    return result


def install_update(archive_url: str, checksum_url: str) -> dict:
    data = _download(archive_url, MAX_ARCHIVE)
    assets = _verify_archive(data, checksum_url)
    root = installed_web_root()
    root.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    staging = Path(tempfile.mkdtemp(prefix=".pwa-update-", dir=root.parent))
    backup = root.parent / (".web-rollback-" + next(tempfile._get_candidate_names()))
    try:
        for name, content in assets.items():
            target = staging / name
            target.write_bytes(content)
            target.chmod(0o600)
        if root.exists():
            os.replace(root, backup)
        try:
            os.replace(staging, root)
        except Exception:
            if backup.exists():
                os.replace(backup, root)
            raise
        if backup.exists():
            shutil.rmtree(backup)
    except Exception:
        if root.exists() and backup.exists():
            shutil.rmtree(root, ignore_errors=True)
            os.replace(backup, root)
        raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return {"state": "INSTALLED", "files": sorted(assets), "bytes": sum(map(len, assets.values()))}
