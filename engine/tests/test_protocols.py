import socket

import pytest

from transferiq.protocols import ConnectionPolicyError, _safe_path, resolve_target


def test_rejects_loopback_ip_by_default():
    with pytest.raises(ConnectionPolicyError, match="non-public"):
        resolve_target("127.0.0.1", 21)


def test_rejects_private_dns_answers_by_default(monkeypatch):
    monkeypatch.setattr(
        socket, "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.8", 21)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("203.0.113.10", 21)),
        ],
    )
    with pytest.raises(ConnectionPolicyError, match="non-public"):
        resolve_target("ftp.example.test", 21)


def test_explicit_local_network_policy_allows_private_address(monkeypatch):
    monkeypatch.setattr(
        socket, "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.20", 22)),
        ],
    )
    result = resolve_target("nas.example.test", 22, allow_private=True)
    assert result.address == "192.168.1.20"


def test_remote_paths_must_be_absolute_and_cannot_traverse():
    assert _safe_path("/home/user/files") == "/home/user/files"
    with pytest.raises(ValueError):
        _safe_path("../../etc")
    with pytest.raises(ValueError):
        _safe_path("/home/../etc")


def test_hostname_resolution_pins_a_validated_address(monkeypatch):
    monkeypatch.setattr(
        socket, "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 21)),
        ],
    )
    result = resolve_target("ftp.example.test", 21)
    assert result.hostname == "ftp.example.test"
    assert result.address == "8.8.8.8"


def test_dispatcher_selects_explicit_ftps_and_never_accepts_missing_password(monkeypatch):
    import transferiq.protocols as protocols

    calls = {}
    def fake_ftp(host, port, username, password, path, **kwargs):
        calls.update(protocol="ftps", password=password, **kwargs)
        return [{"name": "docs", "type": "directory", "size": None, "modified_at": None}]
    monkeypatch.setattr(protocols, "list_ftp_directory", fake_ftp)
    profile = {"protocol": "ftps_explicit", "host": "files.example.test", "port": 21,
               "username": "user", "options": {"connect_timeout_ms": 5000}}
    result = protocols.list_remote_directory(profile, {"method": "password", "password": "secret"})
    assert result[0]["name"] == "docs"
    assert calls["protocol"] == "ftps"
    assert calls["explicit_tls"] is True
    assert calls["password"] == "secret"
    with pytest.raises(ValueError, match="password credential"):
        protocols.list_remote_directory(profile, {"method": "password"})


def test_dispatcher_selects_sftp_private_key_without_exposing_secret(monkeypatch):
    import transferiq.protocols as protocols

    calls = {}
    def fake_sftp(host, port, username, path, **kwargs):
        calls.update(kwargs)
        return []
    monkeypatch.setattr(protocols, "list_sftp_directory", fake_sftp)
    profile = {"protocol": "sftp", "host": "files.example.test", "port": 22,
               "username": "user", "options": {}}
    protocols.list_remote_directory(
        profile, {"method": "private_key", "private_key_pem": "PRIVATE KEY"},
        known_hosts="/safe/known_hosts",
    )
    assert calls["private_key_pem"] == "PRIVATE KEY"
    assert calls["known_hosts"] == "/safe/known_hosts"
