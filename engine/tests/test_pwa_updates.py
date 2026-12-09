import hashlib
import io
import json
import zipfile

from transferiq import pwa_updates


def _archive():
    assets = {name: ("content:" + name).encode() for name in pwa_updates.ASSETS}
    manifest = {"files": {name: hashlib.sha256(data).hexdigest() for name, data in assets.items()}}
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as z:
        for name, data in assets.items():
            z.writestr(name, data)
        z.writestr("manifest.json", json.dumps(manifest))
    return output.getvalue(), assets


def test_archive_requires_archive_checksum_and_per_file_hashes(monkeypatch):
    archive, assets = _archive()
    checksum = hashlib.sha256(archive).hexdigest()
    monkeypatch.setattr(pwa_updates, "_download", lambda url, limit: (f"{checksum}  TransferIQ-PWA-assets.zip\n").encode() if url == "https://example.test/checksums" else archive)
    assert pwa_updates._verify_archive(archive, "https://example.test/checksums") == assets


def test_archive_rejects_checksum_mismatch(monkeypatch):
    archive, _ = _archive()
    monkeypatch.setattr(pwa_updates, "_download", lambda url, limit: b"0" * 64 + b"  TransferIQ-PWA-assets.zip\n")
    try:
        pwa_updates._verify_archive(archive, "https://example.test/checksums")
    except pwa_updates.PwaUpdateError as exc:
        assert "checksum" in str(exc)
    else:
        raise AssertionError("checksum mismatch was accepted")


def test_archive_rejects_path_traversal():
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as z:
        z.writestr("../evil", b"bad")
        z.writestr("manifest.json", "{}")
    import pytest
    with pytest.raises(pwa_updates.PwaUpdateError):
        pwa_updates._verify_archive(output.getvalue(), "https://example.test/checksums")
