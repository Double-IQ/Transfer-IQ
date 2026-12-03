from fastapi.testclient import TestClient
from transferiq.app import app

client = TestClient(app)


def test_health_reports_unimplemented_capabilities_honestly():
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["capabilities"] == {
        "connections": False,
        "remote_browsing": False,
        "transfers": False,
    }


def test_home_serves_transferiq_pwa():
    response = client.get("/")
    assert response.status_code == 200
    assert "TransferIQ" in response.text
    assert 'id="engineLabel"' in response.text


def test_public_assets_are_served():
    assert client.get("/styles.css").status_code == 200
    assert client.get("/app.js").status_code == 200
    assert client.get("/manifest.webmanifest").status_code == 200


def test_repository_files_are_not_exposed():
    assert client.get("/README.md").status_code == 404
    assert client.get("/engine/README.md").status_code == 404
    assert client.get("/engine/transferiq/app.py").status_code == 404


def test_unknown_paths_return_404():
    assert client.get("/does-not-exist").status_code == 404
