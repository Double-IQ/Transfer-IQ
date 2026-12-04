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
                         allow_private: bool = False, conflict_policy: str | None = None,
                         staging_callback: Callable[[str], None] | None = None,
                         finalisation_callback: Callable[[dict], None] | None = None) -> int:
    if direction not in {"upload", "download"}:
        raise ValueError("Transfer direction must be upload or download")
    if direction == "upload" and conflict_policy not in {"ask", "skip", "overwrite", "rename"}:
        raise ValueError("Uploads require an explicit remote conflict policy")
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
                # FTP/FTPS has no standard atomic no-replace rename operation.
                # Upload to a unique sibling first; promotion deliberately fails
                # closed until a server-specific safe rename capability exists.
                target_path = remote_staging_path(remote_path)
                if staging_callback:
                    staging_callback(target_path)
                local_file.seek(0)
                def sent(block):
                    nonlocal transferred
                    transferred += len(block)
                    callback(transferred)
                client.storbinary("STOR " + target_path, local_file, blocksize=256 * 1024, callback=sent)
                if conflict_policy is not None:
                    finalise_ftp_upload(client, target_path, remote_path, conflict_policy)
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
                target_path = remote_path
                if conflict_policy is not None:
                    target_path = remote_staging_path(remote_path)
                    if staging_callback:
                        staging_callback(target_path)
                sftp.putfo(local_file, target_path, callback=report, confirm=True)
                if conflict_policy is not None:
                    finalised = finalise_sftp_upload(sftp, target_path, remote_path, conflict_policy)
                    if finalisation_callback:
                        finalisation_callback(finalised)
            else:
                sftp.getfo(remote_path, local_file, callback=report)
            return transferred
        finally:
            sftp.close()
    finally:
        client.close()
        sock.close()


class RemoteConflictError(RuntimeError):
    """A remote destination exists and needs an explicit conflict decision."""


class RemoteAtomicityUnsupported(RuntimeError):
    """The server cannot guarantee the requested atomic promotion."""


def remote_staging_path(destination: str) -> str:
    """Return a unique hidden staging sibling without changing the destination."""
    import secrets
    destination = protocols._safe_path(destination)
    parent, _, name = destination.rpartition("/")
    staging = f".transferiq-{secrets.token_hex(16)}.part"
    return f"{parent}/{staging}" if parent else f"/{staging}"


def finalise_ftp_upload(client, staging_path: str, destination: str,
                         conflict_policy: str) -> dict:
    """Fail closed when FTP cannot prove atomic no-replace/replace promotion.

    RFC-style FTP RNFR/RNTO does not provide a portable no-replace guarantee:
    server implementations may replace an existing destination. Do not issue
    RNTO against the user's destination until a tested server-specific atomic
    promotion capability is available. The completed staging object is retained
    so the transfer can be reconciled without damaging the destination.
    """
    protocols._safe_path(staging_path)
    protocols._safe_path(destination)
    if conflict_policy not in {"ask", "skip", "overwrite", "rename"}:
        raise ValueError("Invalid remote conflict policy")
    raise RemoteAtomicityUnsupported(
        "FTP/FTPS server has no verified atomic promotion capability; "
        "the uploaded staging file was retained and the destination was not changed"
    )


def finalise_sftp_upload(sftp, staging_path: str, destination: str,
                         conflict_policy: str) -> dict:
    """Promote a completed SFTP staging file without deleting a destination first.

    Overwrite is permitted only through the server's atomic posix-rename
    extension. Ordinary SFTP rename is used only when the destination is absent.
    """
    staging_path = protocols._safe_path(staging_path)
    destination = protocols._safe_path(destination)
    if conflict_policy not in {"ask", "skip", "overwrite", "rename"}:
        raise ValueError("Invalid remote conflict policy")

    def exists(path: str) -> bool:
        try:
            sftp.stat(path)
            return True
        except OSError as exc:
            import errno
            if getattr(exc, "errno", None) == errno.ENOENT:
                return False
            # Paramiko commonly maps an SFTP NO_SUCH_FILE response to IOError
            # without errno. Inspect its protocol status, never treat permission
            # failures as absence.
            if getattr(exc, "errno", None) is None and str(exc).lower() in {"no such file", "no such file or directory"}:
                return False
            raise

    if not exists(staging_path):
        raise FileNotFoundError("Remote staging file is missing")

    target = destination
    if exists(destination):
        if conflict_policy == "ask":
            raise RemoteConflictError("Remote destination already exists")
        if conflict_policy == "skip":
            sftp.remove(staging_path)
            return {"action": "skipped", "destination_path": destination}
        if conflict_policy == "rename":
            parent, _, name = destination.rpartition("/")
            stem, dot, suffix = name.rpartition(".")
            if not dot or not stem:
                stem, suffix = name, ""
            for index in range(1, 10000):
                candidate_name = f"{stem} ({index})" + (f".{suffix}" if suffix else "")
                candidate = f"{parent}/{candidate_name}" if parent else f"/{candidate_name}"
                if not exists(candidate):
                    target = candidate
                    break
            else:
                raise RemoteConflictError("No available remote renamed destination")
        elif conflict_policy == "overwrite":
            promote = getattr(sftp, "posix_rename", None)
            if not callable(promote):
                raise RemoteAtomicityUnsupported(
                    "Server does not support atomic overwrite; existing destination was left untouched"
                )
            promote(staging_path, destination)
            return {"action": "overwritten", "destination_path": destination}

    # The destination was absent, or a free renamed target was selected.
    # Standard SFTP rename must fail rather than replace an existing target.
    sftp.rename(staging_path, target)
    return {"action": "renamed" if target != destination else "created",
            "destination_path": target}
