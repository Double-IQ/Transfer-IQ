"""Streaming remote file transfer primitives for FTP, explicit FTPS and SFTP.

The worker supplies an already-authorised local file object. This module never
chooses local paths or stores credentials and reports cumulative byte progress.
"""
from __future__ import annotations
import ftplib
import io
import ssl
from typing import BinaryIO, Callable
from . import protocols

Progress = Callable[[int], None]


def transfer_remote_file(profile: dict, credential: dict, local_file: BinaryIO,
                         remote_path: str, direction: str,
                         progress: Progress | None = None, *,
                         known_hosts: str | None = None,
                         allow_private: bool = False) -> int:
    if direction not in {"upload", "download"}:
        raise ValueError("Transfer direction must be upload or download")
    remote_path = protocols._safe_path(remote_path)
    callback = progress or (lambda _count: None)
    protocol = profile.get("protocol")
    host, port, username = profile.get("host"), profile.get("port"), profile.get("username")
    timeout_ms = profile.get("options", {}).get("connect_timeout_ms", 15000)
    if not isinstance(timeout_ms, int) or isinstance(timeout_ms, bool) or not 1000 <= timeout_ms <= 120000:
        raise ValueError("Invalid connection timeout")
    timeout = timeout_ms / 1000

    if protocol in {"ftp", "ftps_explicit"}:
        if credential.get("method") != "password" or not credential.get("password"):
            raise ValueError("FTP connections require a password credential")
        target = protocols.resolve_target(host, port, allow_private=allow_private)
        cls = ftplib.FTP_TLS if protocol == "ftps_explicit" else ftplib.FTP
        client = cls(context=ssl.create_default_context(), timeout=timeout) if protocol == "ftps_explicit" else cls(timeout=timeout)
        transferred = 0
        try:
            client.connect(target.address, target.port, timeout=timeout)
            client.host = target.hostname
            if protocol == "ftps_explicit":
                client.auth()
            client.login(user=username, passwd=credential["password"])
            if isinstance(client, ftplib.FTP_TLS):
                client.prot_p()
            original_makepasv = client.makepasv
            def pinned_makepasv():
                _advertised, data_port = original_makepasv()
                if not 1 <= data_port <= 65535:
                    raise protocols.ConnectionPolicyError("FTP server returned an invalid passive data port")
                return target.address, data_port
            client.makepasv = pinned_makepasv
            if direction == "upload":
                local_file.seek(0)
                def sent(block):
                    nonlocal transferred
                    transferred += len(block)
                    callback(transferred)
                client.storbinary("STOR " + remote_path, local_file, blocksize=256 * 1024, callback=sent)
            else:
                def received(block):
                    nonlocal transferred
                    local_file.write(block)
                    transferred += len(block)
                    callback(transferred)
                client.retrbinary("RETR " + remote_path, received, blocksize=256 * 1024)
            return transferred
        finally:
            try:
                client.quit()
            except Exception:
                client.close()

    if protocol != "sftp":
        raise ValueError("Unsupported connection protocol")
    import paramiko
    target = protocols.resolve_target(host, port, allow_private=allow_private)
    client = paramiko.SSHClient()
    if known_hosts:
        client.load_host_keys(known_hosts)
    else:
        client.load_system_host_keys()
    client.set_missing_host_key_policy(paramiko.RejectPolicy())
    kwargs = {"hostname": target.hostname, "port": target.port, "username": username,
              "timeout": timeout, "banner_timeout": timeout,
              "auth_timeout": timeout, "allow_agent": False, "look_for_keys": False}
    if credential.get("method") == "password" and credential.get("password"):
        kwargs["password"] = credential["password"]
    elif credential.get("method") == "private_key":
        pem = credential.get("private_key_pem")
        if not isinstance(pem, str):
            raise ValueError("Invalid SFTP private-key credential")
        stream = io.StringIO(pem)
        errors = []
        for key_type in (paramiko.Ed25519Key, paramiko.ECDSAKey, paramiko.RSAKey):
            stream.seek(0)
            try:
                kwargs["pkey"] = key_type.from_private_key(stream, password=credential.get("passphrase"))
                break
            except (paramiko.SSHException, ValueError, TypeError) as exc:
                errors.append(exc)
        if kwargs.get("pkey") is None:
            raise ValueError("Unsupported or invalid SFTP private key") from (errors[-1] if errors else None)
    else:
        raise ValueError("SFTP requires a password or private-key credential")
    sock = protocols._open_pinned_socket(target, timeout)
    kwargs["sock"] = sock
    transferred = 0
    def report(done, _total):
        nonlocal transferred
        transferred = done
        callback(done)
    try:
        client.connect(**kwargs)
        sftp = client.open_sftp()
        try:
            if direction == "upload":
                local_file.seek(0)
                sftp.putfo(local_file, remote_path, callback=report, confirm=True)
            else:
                sftp.getfo(remote_path, local_file, callback=report)
            return transferred
        finally:
            sftp.close()
    finally:
        client.close()
        sock.close()
