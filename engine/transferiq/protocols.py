"""Secure FTP/explicit-FTPS/SFTP connection primitives.

No credentials are persisted here. Callers pass a credential only for the
lifetime of an operation. Remote destinations are resolved and screened
before sockets are opened; SSH host keys are never auto-accepted.
"""
from __future__ import annotations

import ftplib
import ipaddress
import socket
import ssl
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any


class ConnectionPolicyError(ValueError):
    """The destination or its trust configuration violates engine policy."""


@dataclass(frozen=True)
class ResolvedTarget:
    hostname: str
    address: str
    port: int


def resolve_target(host: str, port: int, *, allow_private: bool = False) -> ResolvedTarget:
    hostname = host.strip().rstrip(".")
    if not hostname or len(hostname) > 253 or any(c.isspace() for c in hostname):
        raise ConnectionPolicyError("Invalid server hostname")
    try:
        literal = ipaddress.ip_address(hostname.strip("[]"))
        addresses = [str(literal)]
        hostname = str(literal)
    except ValueError:
        try:
            answers = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise ConnectionPolicyError("Server hostname could not be resolved") from exc
        addresses = list(dict.fromkeys(answer[4][0] for answer in answers))
    if not addresses:
        raise ConnectionPolicyError("Server hostname has no usable address")
    parsed = [ipaddress.ip_address(address.split("%", 1)[0]) for address in addresses]
    if not allow_private and any(not address.is_global for address in parsed):
        raise ConnectionPolicyError("Server resolves to a non-public network address")
    if allow_private and any(
        address.is_unspecified or address.is_multicast or address.is_reserved
        for address in parsed
    ):
        raise ConnectionPolicyError("Server resolves to a prohibited network address")
    return ResolvedTarget(hostname=hostname, address=str(parsed[0]), port=port)


def _open_pinned_socket(target: ResolvedTarget, timeout: float) -> socket.socket:
    return socket.create_connection((target.address, target.port), timeout=timeout)


def _safe_path(path: str) -> str:
    if not isinstance(path, str) or not path.startswith("/") or "\x00" in path:
        raise ValueError("Remote path must be an absolute POSIX path")
    parts = PurePosixPath(path).parts
    if ".." in parts:
        raise ValueError("Remote path traversal is not allowed")
    return str(PurePosixPath(path))


def _entry(name: str, kind: str, size: int | None, modified: int | None) -> dict[str, Any]:
    return {"name": name, "type": kind, "size": size, "modified_at": modified}


def list_ftp_directory(
    host: str, port: int, username: str, password: str, path: str = "/",
    *, explicit_tls: bool = False, timeout: float = 15.0, allow_private: bool = False,
) -> list[dict[str, Any]]:
    target = resolve_target(host, port, allow_private=allow_private)
    remote_path = _safe_path(path)
    client: ftplib.FTP
    if explicit_tls:
        client = ftplib.FTP_TLS(context=ssl.create_default_context(), timeout=timeout)
    else:
        client = ftplib.FTP(timeout=timeout)
    try:
        client.connect(target.address, target.port, timeout=timeout)
        # Keep the original hostname for TLS SNI and certificate hostname checks.
        client.host = target.hostname
        if explicit_tls:
            client.auth()
        client.login(user=username, passwd=password)
        if isinstance(client, ftplib.FTP_TLS):
            client.prot_p()
        # Ignore the server-supplied PASV address: always use the pinned control peer.
        original_makepasv = client.makepasv
        def pinned_makepasv():
            _server_advertised_host, data_port = original_makepasv()
            if not 1 <= data_port <= 65535:
                raise ConnectionPolicyError("FTP server returned an invalid passive data port")
            return target.address, data_port
        client.makepasv = pinned_makepasv
        rows: list[dict[str, Any]] = []
        try:
            for name, facts in client.mlsd(remote_path):
                if name in {".", ".."}:
                    continue
                kind = facts.get("type", "unknown")
                size = int(facts["size"]) if facts.get("size", "").isdigit() else None
                modified = None
                stamp = facts.get("modify")
                if stamp and len(stamp) >= 14 and stamp[:14].isdigit():
                    import calendar
                    import datetime
                    modified = calendar.timegm(datetime.datetime.strptime(stamp[:14], "%Y%m%d%H%M%S").timetuple())
                rows.append(_entry(name, "directory" if kind == "dir" else "file" if kind == "file" else "other", size, modified))
        except (ftplib.error_perm, AttributeError):
            names: list[str] = []
            client.retrlines(f"NLST {remote_path}", names.append)
            rows = [_entry(name.rsplit("/", 1)[-1], "unknown", None, None) for name in names if name.rsplit("/", 1)[-1] not in {"", ".", ".."}]
        return sorted(rows, key=lambda item: (item["type"] != "directory", item["name"].casefold()))
    finally:
        try:
            client.quit()
        except Exception:
            client.close()


def list_sftp_directory(
    host: str, port: int, username: str, path: str = "/",
    *, password: str | None = None, private_key_pem: str | None = None,
    passphrase: str | None = None, known_hosts: str | None = None,
    timeout: float = 15.0, allow_private: bool = False,
) -> list[dict[str, Any]]:
    if bool(password) == bool(private_key_pem):
        raise ValueError("Provide exactly one SFTP authentication method")
    import io
    import paramiko

    target = resolve_target(host, port, allow_private=allow_private)
    remote_path = _safe_path(path)
    client = paramiko.SSHClient()
    if known_hosts:
        client.load_host_keys(known_hosts)
    else:
        client.load_system_host_keys()
    client.set_missing_host_key_policy(paramiko.RejectPolicy())
    sock = _open_pinned_socket(target, timeout)
    try:
        kwargs: dict[str, Any] = {
            "hostname": target.hostname, "port": target.port, "username": username,
            "sock": sock, "timeout": timeout, "banner_timeout": timeout,
            "auth_timeout": timeout, "allow_agent": False, "look_for_keys": False,
        }
        if password is not None:
            kwargs["password"] = password
        else:
            key_stream = io.StringIO(private_key_pem)
            key_errors = []
            for key_type in (paramiko.Ed25519Key, paramiko.ECDSAKey, paramiko.RSAKey):
                key_stream.seek(0)
                try:
                    kwargs["pkey"] = key_type.from_private_key(key_stream, password=passphrase)
                    break
                except (paramiko.SSHException, ValueError, TypeError) as exc:
                    key_errors.append(exc)
            if kwargs.get("pkey") is None:
                raise ValueError("Unsupported or invalid SFTP private key") from (key_errors[-1] if key_errors else None)
        client.connect(**kwargs)
        sftp = client.open_sftp()
        try:
            entries = []
            for item in sftp.listdir_attr(remote_path):
                if item.filename in {".", ".."}:
                    continue
                mode = item.st_mode or 0
                kind = "directory" if (mode & 0o170000) == 0o040000 else "file" if (mode & 0o170000) == 0o100000 else "other"
                entries.append(_entry(item.filename, kind, item.st_size, item.st_mtime))
            return sorted(entries, key=lambda item: (item["type"] != "directory", item["name"].casefold()))
        finally:
            sftp.close()
    finally:
        client.close()


def list_remote_directory(
    profile: dict[str, Any], credential: dict[str, str], path: str = "/",
    *, known_hosts: str | None = None, allow_private: bool = False,
) -> list[dict[str, Any]]:
    """Dispatch one directory listing without persisting or logging credentials."""
    protocol = profile.get("protocol")
    host, port, username = profile.get("host"), profile.get("port"), profile.get("username")
    timeout_ms = profile.get("options", {}).get("connect_timeout_ms", 15000)
    if not isinstance(timeout_ms, int) or not 1000 <= timeout_ms <= 120000:
        raise ValueError("Invalid connection timeout")
    timeout = timeout_ms / 1000
    if protocol in {"ftp", "ftps_explicit"}:
        if credential.get("method") != "password" or not credential.get("password"):
            raise ValueError("FTP connections require a password credential")
        return list_ftp_directory(
            host, port, username, credential["password"], path,
            explicit_tls=protocol == "ftps_explicit", timeout=timeout,
            allow_private=allow_private,
        )
    if protocol == "sftp":
        if credential.get("method") == "password":
            return list_sftp_directory(
                host, port, username, path, password=credential.get("password"),
                known_hosts=known_hosts, timeout=timeout, allow_private=allow_private,
            )
        if credential.get("method") == "private_key":
            return list_sftp_directory(
                host, port, username, path,
                private_key_pem=credential.get("private_key_pem"),
                passphrase=credential.get("passphrase"), known_hosts=known_hosts,
                timeout=timeout, allow_private=allow_private,
            )
        raise ValueError("SFTP requires a password or private-key credential")
    raise ValueError("Unsupported connection protocol")
