from transferiq import updates

def test_version_key_orders_prereleases_before_final_releases():
    assert updates._version_key("0.2.0") > updates._version_key("0.2.0-rc.1")
    assert updates._version_key("0.2.1") > updates._version_key("0.2.0")

def test_release_metadata_requires_package_and_checksum(monkeypatch):
    import json
    from io import BytesIO
    payload={"tag_name":"v0.2.0","assets":[{"name":"TransferIQ-Linux-x86_64.zip","browser_download_url":"https://example.test/app.zip"},{"name":"SHA256SUMS","browser_download_url":"https://example.test/SHA256SUMS"}]}
    class Response(BytesIO):
        def __enter__(self): return self
        def __exit__(self,*args): self.close()
    monkeypatch.setattr(updates,"current_version",lambda:"0.1.0")
    monkeypatch.setattr(updates.urllib.request,"urlopen",lambda *a,**k:Response(json.dumps(payload).encode()))
    result=updates.check_latest_release()
    assert result["update_available"] is True
    assert result["latest_version"]=="0.2.0"

def test_missing_stable_release_is_reported_as_no_release(monkeypatch):
    import urllib.error
    monkeypatch.setattr(updates,"current_version",lambda:"0.1.0")
    def missing(*args,**kwargs):
        raise urllib.error.HTTPError("https://api.github.com/releases/latest",404,"Not Found",{},None)
    monkeypatch.setattr(updates.urllib.request,"urlopen",missing)
    result=updates.check_latest_release()
    assert result["latest_version"] is None
    assert result["update_available"] is False
