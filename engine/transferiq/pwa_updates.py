"""Verified per-file incremental updates for the Linux PWA."""
from __future__ import annotations
import hashlib, json, os, shutil, tempfile, urllib.request, uuid
from pathlib import Path
from .database import database_path
ASSETS = {"index.html", "styles.css", "app.js", "manifest.webmanifest", "sw.js"}
MAX_MANIFEST = 64 * 1024
MAX_ASSET = 2 * 1024 * 1024
class PwaUpdateError(Exception):
    pass
def installed_web_root() -> Path:
    return database_path().parent / "web"
def _download(url: str, limit: int) -> bytes:
    if not isinstance(url, str) or not url.startswith("https://"):
        raise PwaUpdateError("Update URL must use HTTPS")
    request = urllib.request.Request(url, headers={"User-Agent": "TransferIQ-PWA-Updater"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            data = response.read(limit + 1)
    except Exception as exc:
        raise PwaUpdateError("Unable to download a PWA update file") from exc
    if len(data) > limit:
        raise PwaUpdateError("PWA update file exceeds the permitted size")
    return data
def _manifest(manifest_url: str, checksum_url: str) -> dict:
    raw = _download(manifest_url, MAX_MANIFEST)
    checksums = _download(checksum_url, 64 * 1024).decode("ascii")
    expected = {}
    for line in checksums.splitlines():
        fields = line.strip().split()
        if len(fields) == 2:
            expected[fields[1].lstrip("*")] = fields[0].lower()
    if hashlib.sha256(raw).hexdigest() != expected.get("PWA-MANIFEST.json"):
        raise PwaUpdateError("PWA manifest checksum verification failed")
    try:
        manifest = json.loads(raw)
    except Exception as exc:
        raise PwaUpdateError("PWA manifest is invalid") from exc
    files = manifest.get("files")
    if not isinstance(files, dict) or set(files) != ASSETS:
        raise PwaUpdateError("PWA manifest has an invalid asset list")
    for item in files.values():
        if (not isinstance(item, dict) or not isinstance(item.get("sha256"), str)
                or len(item["sha256"]) != 64 or not isinstance(item.get("url"), str)
                or not item["url"].startswith("https://raw.githubusercontent.com/")):
            raise PwaUpdateError("PWA manifest contains an unsafe asset entry")
    return manifest
def install_update(manifest_url: str, checksum_url: str) -> dict:
    manifest = _manifest(manifest_url, checksum_url)
    root = installed_web_root()
    root.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    changed = {}
    for name, item in manifest["files"].items():
        current = root / name
        if current.is_file() and hashlib.sha256(current.read_bytes()).hexdigest() == item["sha256"]:
            continue
        content = _download(item["url"], MAX_ASSET)
        if hashlib.sha256(content).hexdigest() != item["sha256"]:
            raise PwaUpdateError("Integrity verification failed for " + name)
        changed[name] = content
    if not changed:
        return {"state": "CURRENT", "files": [], "bytes": 0}
    staging = Path(tempfile.mkdtemp(prefix=".pwa-update-", dir=root.parent))
    backup = root.parent / (".web-rollback-" + uuid.uuid4().hex)
    try:
        if root.exists():
            shutil.copytree(root, staging, dirs_exist_ok=True)
        for name, content in changed.items():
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
        shutil.rmtree(backup, ignore_errors=True)
    except Exception:
        if root.exists() and backup.exists():
            shutil.rmtree(root, ignore_errors=True)
            os.replace(backup, root)
        raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return {"state": "INSTALLED", "files": sorted(changed), "bytes": sum(map(len, changed.values()))}
