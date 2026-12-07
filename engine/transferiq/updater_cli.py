"""Verified Linux updater helper; runs outside the engine process."""
from __future__ import annotations
import argparse, hashlib, json, os, shutil, signal, sqlite3, subprocess, sys, time, urllib.parse, urllib.request, uuid, zipfile
from pathlib import Path, PurePosixPath

MAX_PACKAGE_BYTES = 250 * 1024 * 1024
EXPECTED_FILES = ("transferiq-engine", "transferiq-picker", "transferiq-updater")
TRUSTED_HOSTS = {"github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com"}

def _download(url: str, destination: Path, limit: int) -> None:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in TRUSTED_HOSTS:
        raise ValueError("Update URL is not an approved GitHub HTTPS host")
    request = urllib.request.Request(url, headers={"User-Agent":"TransferIQ-Updater"})
    with urllib.request.urlopen(request, timeout=30) as response, destination.open("wb") as output:
        final = urllib.parse.urlparse(response.geturl())
        if final.scheme != "https" or final.hostname not in TRUSTED_HOSTS:
            raise ValueError("Update download redirected to an untrusted host")
        total = 0
        while True:
            block = response.read(1024 * 1024)
            if not block: break
            total += len(block)
            if total > limit: raise ValueError("Update download exceeds the allowed size")
            output.write(block)
        output.flush()
        os.fsync(output.fileno())

def _verify_checksum(package: Path, manifest: Path) -> None:
    expected = None
    for line in manifest.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split()
        if len(parts) == 2 and parts[1].lstrip("*") == "TransferIQ-Linux-x86_64.zip":
            expected = parts[0].lower()
            break
    if not expected or len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected):
        raise ValueError("Release checksum manifest is missing a valid package digest")
    digest = hashlib.sha256()
    with package.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""): digest.update(block)
    if digest.hexdigest() != expected: raise ValueError("Update package checksum mismatch")

def _extract_verified(package: Path, staging: Path) -> None:
    staging.mkdir(mode=0o700)
    total = 0
    with zipfile.ZipFile(package) as archive:
        found = set()
        for item in archive.infolist():
            name = item.filename
            path = PurePosixPath(name)
            if item.is_dir() and path.parts == ("TransferIQ-Linux",): continue
            if "\\" in name or path.is_absolute() or ".." in path.parts or ":" in name or len(path.parts) != 2 or path.parts[0] != "TransferIQ-Linux":
                raise ValueError("Update archive contains an unexpected path")
            target_name = path.parts[1]
            if target_name not in EXPECTED_FILES: continue
            mode = item.external_attr >> 16
            if mode and (mode & 0o170000) == 0o120000: raise ValueError("Update archive contains a symbolic link")
            if item.is_dir(): continue
            total += item.file_size
            if total > MAX_PACKAGE_BYTES: raise ValueError("Update archive expands beyond the allowed size")
            target = staging / target_name
            with archive.open(item) as source, target.open("xb") as output: shutil.copyfileobj(source, output, 1024 * 1024)
            target.chmod(0o755)
            found.add(target_name)
        if found != set(EXPECTED_FILES): raise ValueError("Update archive is missing required executables")

def _wait_for_exit(pid: int, timeout: float = 45.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try: os.kill(pid, 0)
        except ProcessLookupError: return
        except PermissionError: raise RuntimeError("Cannot verify that the previous engine stopped")
        time.sleep(0.25)
    raise TimeoutError("TransferIQ engine did not stop in time")

def _health(port: int, version: str, timeout: float = 30.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1) as response:
                body = json.loads(response.read(65536).decode("utf-8"))
            if body.get("status") == "ready" and body.get("version") == version: return True
        except Exception: pass
        time.sleep(0.5)
    return False

def _launch(engine: Path, port: int, log_path: Path):
    env = os.environ.copy()
    env.update({"TRANSFERIQ_PORT":str(port),"TRANSFERIQ_NO_BROWSER":"1"})
    log = log_path.open("ab")
    try: return subprocess.Popen([str(engine)], cwd=str(engine.parent), env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True, close_fds=True)
    finally: log.close()

def _database_location() -> Path:
    configured = os.environ.get("TRANSFERIQ_DATA_DIR")
    root = Path(configured).expanduser() if configured else Path.home() / ".local" / "share" / "transferiq"
    return root / "transferiq.sqlite3"


def _backup_database(backup_dir: Path):
    source_path = _database_location()
    if not source_path.is_file():
        return None
    snapshot = backup_dir / "transferiq.sqlite3"
    source = sqlite3.connect(str(source_path), timeout=10)
    target = sqlite3.connect(str(snapshot), timeout=10)
    try:
        source.backup(target)
        result = target.execute("PRAGMA integrity_check").fetchone()[0]
        if result != "ok":
            raise RuntimeError("Pre-update database backup failed its integrity check")
    finally:
        target.close()
        source.close()
    snapshot.chmod(0o600)
    return snapshot, source_path


def _restore_database(snapshot: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    staged = destination.with_name(destination.name + ".rollback-" + uuid.uuid4().hex)
    shutil.copy2(snapshot, staged)
    staged.chmod(0o600)
    os.replace(staged, destination)
    Path(str(destination) + "-wal").unlink(missing_ok=True)
    Path(str(destination) + "-shm").unlink(missing_ok=True)


def apply_update(pid: int, install_dir: Path, port: int, version: str, package_url: str, checksum_url: str) -> None:
    install_dir = install_dir.resolve()
    if not install_dir.is_dir() or any(not (install_dir / name).is_file() for name in EXPECTED_FILES):
        raise ValueError("TransferIQ installation is incomplete or invalid")
    transaction = install_dir / (".update-" + uuid.uuid4().hex)
    transaction.mkdir(mode=0o700)
    stage, backup = transaction / "stage", transaction / "backup"
    backup.mkdir(mode=0o700)
    package, manifest = transaction / "release.zip", transaction / "SHA256SUMS"
    _download(package_url, package, MAX_PACKAGE_BYTES)
    _download(checksum_url, manifest, 1024 * 1024)
    _verify_checksum(package, manifest)
    _extract_verified(package, stage)
    for name in EXPECTED_FILES: shutil.copy2(install_dir / name, backup / name)
    database_backup = _backup_database(backup)
    try:
        running_exe = Path(os.readlink(f"/proc/{pid}/exe")).resolve()
    except OSError as exc:
        raise RuntimeError("Cannot verify the running TransferIQ engine process") from exc
    if running_exe != (install_dir / "transferiq-engine").resolve():
        raise RuntimeError("The requested process is not this TransferIQ installation")
    os.kill(pid, signal.SIGTERM)
    _wait_for_exit(pid)
    replaced = []
    try:
        for name in EXPECTED_FILES:
            os.replace(stage / name, install_dir / name)
            replaced.append(name)
        candidate = _launch(install_dir / "transferiq-engine", port, install_dir / "update.log")
        if not _health(port, version):
            try: candidate.terminate(); candidate.wait(timeout=5)
            except Exception:
                try: candidate.kill(); candidate.wait(timeout=5)
                except Exception: pass
            raise RuntimeError("Updated engine failed its versioned health check")
    except Exception:
        for name in reversed(replaced): os.replace(backup / name, install_dir / name)
        if database_backup is not None:
            snapshot, database_path = database_backup
            _restore_database(snapshot, database_path)
        _launch(install_dir / "transferiq-engine", port, install_dir / "update.log")
        raise
    (transaction / "SUCCESS").write_text(version, encoding="utf-8")
    package.unlink(missing_ok=True)
    manifest.unlink(missing_ok=True)
    shutil.rmtree(stage, ignore_errors=True)

def main() -> int:
    parser=argparse.ArgumentParser(description="TransferIQ verified Linux updater")
    parser.add_argument("--pid",type=int,required=True)
    parser.add_argument("--install-dir",type=Path,required=True)
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--version",required=True)
    parser.add_argument("--package-url",required=True)
    parser.add_argument("--checksum-url",required=True)
    args=parser.parse_args()
    try:
        apply_update(args.pid,args.install_dir,args.port,args.version,args.package_url,args.checksum_url)
        return 0
    except Exception as exc:
        print(f"TransferIQ update failed: {exc}",file=sys.stderr,flush=True)
        return 1

if __name__ == "__main__": raise SystemExit(main())
