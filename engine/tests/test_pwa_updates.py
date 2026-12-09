import hashlib, json
from transferiq import pwa_updates


def test_manifest_checksum_and_asset_hashes_are_verified(monkeypatch, tmp_path):
    files = {}
    downloads = {}
    for name in pwa_updates.ASSETS:
        content = ("asset:" + name).encode()
        files[name] = {"sha256": hashlib.sha256(content).hexdigest(), "url": "https://raw.githubusercontent.com/example/repo/main/" + name}
        downloads[files[name]["url"]] = content
    raw = json.dumps({"version": "0.2.0", "files": files}).encode()
    checksum = (hashlib.sha256(raw).hexdigest() + "  PWA-MANIFEST.json\n").encode()
    def fetch(url, limit):
        if url == "https://example.test/manifest": return raw
        if url == "https://example.test/checksums": return checksum
        return downloads[url]
    monkeypatch.setattr(pwa_updates, "_download", fetch)
    manifest = pwa_updates._manifest("https://example.test/manifest", "https://example.test/checksums")
    assert set(manifest["files"]) == pwa_updates.ASSETS


def test_manifest_rejects_bad_checksum(monkeypatch):
    monkeypatch.setattr(pwa_updates, "_download", lambda url, limit: b"{}" if "manifest" in url else b"0" * 64 + b"  PWA-MANIFEST.json\n")
    import pytest
    with pytest.raises(pwa_updates.PwaUpdateError, match="checksum"):
        pwa_updates._manifest("https://example.test/manifest", "https://example.test/checksums")


def test_install_downloads_only_changed_files(monkeypatch, tmp_path):
    root = tmp_path / "web"
    root.mkdir()
    for name in pwa_updates.ASSETS:
        (root / name).write_bytes(("asset:" + name).encode())
    monkeypatch.setattr(pwa_updates, "installed_web_root", lambda: root)
    changed_name = "app.js"
    new_content = b"updated app"
    files = {}
    for name in pwa_updates.ASSETS:
        content = new_content if name == changed_name else ("asset:" + name).encode()
        files[name] = {"sha256": hashlib.sha256(content).hexdigest(), "url": "https://raw.githubusercontent.com/example/repo/main/" + name}
    raw = json.dumps({"version": "0.2.0", "files": files}).encode()
    checksum = (hashlib.sha256(raw).hexdigest() + "  PWA-MANIFEST.json\n").encode()
    fetched = []
    def fetch(url, limit):
        fetched.append(url)
        if url == "https://example.test/manifest": return raw
        if url == "https://example.test/checksums": return checksum
        return new_content
    monkeypatch.setattr(pwa_updates, "_download", fetch)
    result = pwa_updates.install_update("https://example.test/manifest", "https://example.test/checksums")
    assert result["files"] == [changed_name]
    assert fetched.count(files[changed_name]["url"]) == 1
    assert all(files[name]["url"] not in fetched for name in pwa_updates.ASSETS if name != changed_name)
    assert (root / changed_name).read_bytes() == new_content
