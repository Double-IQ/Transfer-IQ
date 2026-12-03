from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path

import pytest


MODULE_PATH = Path(__file__).with_name("protocol_test.py")
SPEC = importlib.util.spec_from_file_location("transferiq_protocol_test", MODULE_PATH)
assert SPEC and SPEC.loader
protocol_test = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(protocol_test)


def test_env_required_rejects_missing_or_empty(monkeypatch):
    monkeypatch.delenv("TQ_HOST", raising=False)
    with pytest.raises(RuntimeError, match="TQ_HOST"):
        protocol_test.env_required("TQ_HOST")

    monkeypatch.setenv("TQ_HOST", "")
    with pytest.raises(RuntimeError, match="TQ_HOST"):
        protocol_test.env_required("TQ_HOST")


def test_env_required_returns_configured_value(monkeypatch):
    monkeypatch.setenv("TQ_HOST", "example.test")
    assert protocol_test.env_required("TQ_HOST") == "example.test"


def test_sha256_file_hashes_binary_content_in_chunks(tmp_path):
    path = tmp_path / "payload.bin"
    payload = bytes(range(256)) * 8193
    path.write_bytes(payload)

    assert protocol_test.sha256_file(path) == hashlib.sha256(payload).hexdigest()


def test_report_emits_pass_and_returns_result(capsys):
    marker = object()
    assert protocol_test.report("probe", lambda: marker) is marker
    assert "PASS probe" in capsys.readouterr().out


def test_report_emits_failure_and_reraises(capsys):
    def fail():
        raise ValueError("controlled failure")

    with pytest.raises(ValueError, match="controlled failure"):
        protocol_test.report("probe", fail)

    output = capsys.readouterr().out
    assert "FAIL probe" in output
    assert "ValueError" in output
