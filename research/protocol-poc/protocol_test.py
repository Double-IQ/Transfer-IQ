#!/usr/bin/env python3
"""Research-only TransferIQ FTP/explicit-FTPS/SFTP smoke-test harness."""

from __future__ import annotations

import argparse
import hashlib
import os
import platform
import secrets
import socket
import ssl
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable


def env_required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Required environment variable is not set: {name}")
    return value


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def report(label: str, action: Callable[[], object]) -> object:
    started = time.monotonic()
    try:
        result = action()
        elapsed = time.monotonic() - started
        print(f"PASS {label} ({elapsed:.2f}s)")
        return result
    except Exception as exc:
        elapsed = time.monotonic() - started
        print(f"FAIL {label} ({elapsed:.2f}s): {type(exc).__name__}: {exc}")
        raise


def run_ftp(protocol: str, write_tests: bool) -> None:
    from ftplib import FTP, FTP_TLS

    host = env_required("TQ_HOST")
    port = int(os.environ.get("TQ_PORT", "21"))
    username = env_required("TQ_USERNAME")
    password = env_required("TQ_PASSWORD")
    remote_dir = os.environ.get("TQ_REMOTE_DIR", "/")
    timeout = float(os.environ.get("TQ_TIMEOUT", "15"))

    client = FTP_TLS(context=ssl.create_default_context()) if protocol == "ftps" else FTP()
    client.connect(host, port, timeout=timeout)
    try:
        report("authenticate", lambda: client.login(username, password))
        if protocol == "ftps":
            report("protect FTPS data channel (PROT P)", client.prot_p)
        report("enter configured test directory", lambda: client.cwd(remote_dir))
        print(f"INFO server welcome: {client.getwelcome()!r}")
        print(f"INFO current directory: {client.pwd()}")

        def list_directory() -> list[str]:
            try:
                return [str(item) for item in client.mlsd()]
            except Exception as exc:
                print(f"WARN MLSD unavailable; using NLST fallback: {type(exc).__name__}: {exc}")
                return client.nlst()

        entries = report("list directory (MLSD/NLST)", list_directory)
        print(f"INFO listing entries: {len(entries)}")

        if write_tests:
            run_id = secrets.token_hex(8)
            remote_name = f".transferiq-probe-{run_id}.bin"
            payload = (b"TransferIQ protocol probe\n" + secrets.token_bytes(4096))
            local_download: Path | None = None
            remote_created = False
            try:
                with tempfile.TemporaryDirectory(prefix="transferiq-probe-") as temp_dir:
                    local_source = Path(temp_dir) / "source.bin"
                    local_download = Path(temp_dir) / "download.bin"
                    local_source.write_bytes(payload)
                    report("upload binary probe", lambda: _ftp_upload(client, local_source, remote_name))
                    remote_created = True
                    report("download binary probe", lambda: _ftp_download(client, remote_name, local_download))
                    if sha256_file(local_source) != sha256_file(local_download):
                        raise RuntimeError("SHA-256 mismatch after FTP round-trip")
                    print("PASS binary round-trip SHA-256")
            finally:
                if remote_created:
                    try:
                        client.delete(remote_name)
                        print(f"PASS cleanup remote probe: {remote_name}")
                    except Exception as exc:
                        print(f"WARN cleanup failed; remove remote file manually: {remote_name} ({exc})")
    finally:
        try:
            client.quit()
        except Exception:
            client.close()


def _ftp_upload(client, source: Path, remote_name: str) -> None:
    with source.open("rb") as stream:
        client.storbinary(f"STOR {remote_name}", stream)


def _ftp_download(client, remote_name: str, destination: Path) -> None:
    with destination.open("wb") as stream:
        client.retrbinary(f"RETR {remote_name}", stream.write)


def run_sftp(write_tests: bool) -> None:
    import paramiko

    host = env_required("TQ_HOST")
    port = int(os.environ.get("TQ_PORT", "22"))
    username = env_required("TQ_USERNAME")
    remote_dir = os.environ.get("TQ_REMOTE_DIR", ".")
    known_hosts = Path(env_required("TQ_KNOWN_HOSTS")).expanduser()
    timeout = float(os.environ.get("TQ_TIMEOUT", "15"))
    private_key = os.environ.get("TQ_PRIVATE_KEY")
    passphrase = os.environ.get("TQ_KEY_PASSPHRASE")
    password = os.environ.get("TQ_PASSWORD")

    if not known_hosts.is_file():
        raise RuntimeError(f"Known-hosts file does not exist: {known_hosts}")

    ssh = paramiko.SSHClient()
    ssh.load_host_keys(str(known_hosts))
    ssh.set_missing_host_key_policy(paramiko.RejectPolicy())

    connect_args = {
        "hostname": host,
        "port": port,
        "username": username,
        "timeout": timeout,
        "banner_timeout": timeout,
        "auth_timeout": timeout,
        "look_for_keys": False,
        "allow_agent": False,
    }
    if private_key:
        connect_args["key_filename"] = str(Path(private_key).expanduser())
        if passphrase:
            connect_args["passphrase"] = passphrase
    if password:
        connect_args["password"] = password
    if not private_key and not password:
        raise RuntimeError("Set TQ_PASSWORD or TQ_PRIVATE_KEY for SFTP authentication")

    try:
        report("SSH authentication and strict host-key verification", lambda: ssh.connect(**connect_args))
        sftp = report("open SFTP subsystem", ssh.open_sftp)
        try:
            report("enter configured test directory", lambda: sftp.chdir(remote_dir))
            attrs = report("list directory", sftp.listdir_attr)
            print(f"INFO listing entries: {len(attrs)}")
            try:
                transport = ssh.get_transport()
                if transport:
                    print(f"INFO negotiated SSH transport: {transport.remote_version}")
            except Exception:
                pass

            if write_tests:
                run_id = secrets.token_hex(8)
                remote_name = f".transferiq-probe-{run_id}.bin"
                payload = b"TransferIQ protocol probe\n" + secrets.token_bytes(4096)
                with tempfile.TemporaryDirectory(prefix="transferiq-probe-") as temp_dir:
                    local_source = Path(temp_dir) / "source.bin"
                    local_download = Path(temp_dir) / "download.bin"
                    local_source.write_bytes(payload)
                    remote_created = False
                    try:
                        report("upload binary probe", lambda: sftp.put(str(local_source), remote_name, confirm=True))
                        remote_created = True
                        report("download binary probe", lambda: sftp.get(remote_name, str(local_download)))
                        if sha256_file(local_source) != sha256_file(local_download):
                            raise RuntimeError("SHA-256 mismatch after SFTP round-trip")
                        print("PASS binary round-trip SHA-256")
                    finally:
                        if remote_created:
                            try:
                                sftp.remove(remote_name)
                                print(f"PASS cleanup remote probe: {remote_name}")
                            except Exception as exc:
                                print(f"WARN cleanup failed; remove remote file manually: {remote_name} ({exc})")
        finally:
            sftp.close()
    finally:
        ssh.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("protocol", choices=("ftp", "ftps", "sftp"))
    parser.add_argument(
        "--write-tests",
        action="store_true",
        help="explicitly opt in to creating, downloading and deleting a unique test file in TQ_REMOTE_DIR",
    )
    args = parser.parse_args()

    print("TransferIQ protocol research harness — not production software")
    print(f"INFO OS: {platform.platform()}")
    print(f"INFO Python: {platform.python_version()}")
    print(f"INFO protocol: {args.protocol}")
    print(f"INFO write tests: {'enabled' if args.write_tests else 'disabled (read-only)'}")
    print(f"INFO target host: {os.environ.get('TQ_HOST', '<not set>')}")
    print(f"INFO target port: {os.environ.get('TQ_PORT', '21' if args.protocol in ('ftp', 'ftps') else '22')}")

    try:
        if args.protocol in ("ftp", "ftps"):
            run_ftp(args.protocol, args.write_tests)
        else:
            run_sftp(args.write_tests)
        print("RESULT: smoke test completed; this is not full interoperability certification.")
        return 0
    except (Exception, KeyboardInterrupt) as exc:
        print(f"RESULT: test did not pass: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
