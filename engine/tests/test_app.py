from fastapi.testclient import TestClient
from transferiq.app import app

client = TestClient(app)


def test_health_reports_implemented_capabilities_honestly():
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["capabilities"] == {
        "connections": True,
        "remote_browsing": True,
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


def test_remote_browse_requires_authenticated_https_session():
    secure_client = TestClient(app, base_url="https://testserver")
    response = secure_client.get("/api/v1/connections/not-a-profile/browse")
    assert response.status_code == 401
    assert response.json()["error"]["message"] == "Authentication required"


def test_remote_browse_refuses_plain_http():
    response = client.get("/api/v1/connections/not-a-profile/browse")
    assert response.status_code == 400
    assert response.json()["error"]["message"] == "HTTPS is required for remote browsing"


def test_connection_test_requires_authenticated_https_session():
    secure_client = TestClient(app, base_url="https://testserver")
    response = secure_client.post("/api/v1/connections/not-a-profile/test", json={})
    assert response.status_code == 401
    assert response.json()["error"]["message"] == "Authentication required"


def test_connection_test_refuses_plain_http():
    response = client.post("/api/v1/connections/not-a-profile/test", json={})
    assert response.status_code == 400
    assert response.json()["error"]["message"] == "HTTPS is required for connection tests"


def test_transfer_queue_requires_authenticated_session():
    secure_client = TestClient(app, base_url="https://testserver")
    response = secure_client.get("/api/v1/transfers")
    assert response.status_code == 401
    assert response.json()["error"]["message"] == "Authentication required"


def test_transfer_creation_requires_https():
    response = client.post("/api/v1/transfers", json={})
    assert response.status_code == 400
    assert response.json()["error"]["message"] == "HTTPS is required for transfer creation"


def test_local_root_routes_require_authenticated_https_session():
    secure_client = TestClient(app, base_url="https://testserver")
    response = secure_client.get("/api/v1/local-roots")
    assert response.status_code == 401
    assert response.json()["error"]["message"] == "Authentication required"
    browse = secure_client.get("/api/v1/local-roots/not-a-root/browse")
    assert browse.status_code == 401
    assert browse.json()["error"]["message"] == "Authentication required"


def test_local_root_routes_refuse_plain_http():
    assert client.get("/api/v1/local-roots").status_code == 400
    response = client.get("/api/v1/local-roots/not-a-root/browse")
    assert response.status_code == 400
    assert response.json()["error"]["message"] == "HTTPS is required for local filesystem access"
