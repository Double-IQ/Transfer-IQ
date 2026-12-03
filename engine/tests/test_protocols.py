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
