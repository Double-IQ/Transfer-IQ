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
    assert 'id="uploadSelected"' in response.text
    assert 'id="downloadSelected"' in response.text
    assert 'id="transferNotice"' in response.text


def test_public_assets_are_served():
    assert client.get("/styles.css").status_code == 200
    script = client.get("/app.js")
    assert script.status_code == 200
    assert "queueSelectedTransfer" in script.text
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


def test_localhost_origin_is_accepted_only_from_loopback_peer():
    local_client = TestClient(
        app, base_url="http://localhost:8765", client=("127.0.0.1", 50123)
    )
    response = local_client.get("/api/v1/connections/not-a-profile/browse")
    assert response.status_code == 401
    assert response.json()["error"]["message"] == "Authentication required"


def test_localhost_origin_is_rejected_from_non_loopback_peer():
    remote_client = TestClient(
        app, base_url="http://localhost:8765", client=("192.0.2.10", 50123)
    )
    response = remote_client.get("/api/v1/connections/not-a-profile/browse")
    assert response.status_code == 400
    assert response.json()["error"]["message"] == "HTTPS is required for remote browsing"


def test_non_local_http_hostname_is_rejected_even_from_loopback_peer():
    rebinding_client = TestClient(
        app, base_url="http://attacker.example:8765", client=("127.0.0.1", 50123)
    )
    response = rebinding_client.get("/api/v1/connections/not-a-profile/browse")
    assert response.status_code == 400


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


def test_login_route_returns_retry_after_when_peer_is_throttled(tmp_path, monkeypatch):
    from transferiq import auth
    from transferiq.database import apply_migrations, connect as db_connect
    db_path = tmp_path / "login-route.sqlite3"
    apply_migrations(db_path)
    monkeypatch.setattr(auth, "connect", lambda path=None: db_connect(db_path))
    proof = auth.issue_setup_proof()
    auth.setup_owner(proof, "a-long-owner-password")
    remote_client = TestClient(
        app, base_url="https://engine.example.test", client=("192.0.2.20", 50123)
    )
    for _ in range(4):
        response = remote_client.post(
            "/api/v1/auth/login", json={"password": "wrong-password"}
        )
        assert response.status_code == 401
    limited = remote_client.post(
        "/api/v1/auth/login", json={"password": "wrong-password"}
    )
    assert limited.status_code == 429
    limited = remote_client.post(
        "/api/v1/auth/login", json={"password": "a-long-owner-password"}
    )
    assert limited.status_code == 429
    assert int(limited.headers["retry-after"]) > 0


def test_local_setup_proof_is_only_delivered_to_same_origin_loopback(tmp_path, monkeypatch):
    from transferiq.database import apply_migrations
    from transferiq import auth
    db_path = tmp_path / "local-setup.sqlite3"
    apply_migrations(db_path)
    monkeypatch.setattr(auth, "connect", lambda path=None: __import__(
        "transferiq.database", fromlist=["connect"]
    ).connect(db_path))
    local_client = TestClient(
        app, base_url="http://localhost:8765", client=("127.0.0.1", 50123)
    )
    response = local_client.post(
        "/api/v1/auth/local-setup-proof",
        headers={"Origin": "http://localhost:8765", "Sec-Fetch-Site": "same-origin"},
    )
    assert response.status_code == 200
    assert len(response.json()["data"]["setup_proof"]) == 43
    assert response.headers["cache-control"] == "no-store"


def test_localhost_first_run_setup_creates_owner_with_secure_cookies(tmp_path, monkeypatch):
    from transferiq import auth
    from transferiq.database import apply_migrations, connect as db_connect
    db_path = tmp_path / "first-run.sqlite3"
    apply_migrations(db_path)
    monkeypatch.setattr(auth, "connect", lambda path=None: db_connect(db_path))
    local_client = TestClient(
        app, base_url="http://localhost:8765", client=("127.0.0.1", 50123)
    )
    proof_response = local_client.post(
        "/api/v1/auth/local-setup-proof",
        headers={"Origin": "http://localhost:8765", "Sec-Fetch-Site": "same-origin"},
    )
    assert proof_response.status_code == 200
    proof = proof_response.json()["data"]["setup_proof"]
    setup_response = local_client.post(
        "/api/v1/auth/setup",
        json={"setup_proof": proof, "password": "a-long-owner-password",
              "display_name": "Local Owner"},
    )
    assert setup_response.status_code == 201
    cookies = setup_response.headers.get_list("set-cookie")
    assert any(value.startswith("__Host-tq_session=") and "HttpOnly" in value and "Secure" in value for value in cookies)
    assert any(value.startswith("transferiq_csrf=") and "Secure" in value for value in cookies)


def test_local_setup_proof_is_disabled_after_owner_creation(tmp_path, monkeypatch):
    from transferiq import auth
    from transferiq.database import apply_migrations, connect as db_connect
    db_path = tmp_path / "configured-owner.sqlite3"
    apply_migrations(db_path)
    monkeypatch.setattr(auth, "connect", lambda path=None: db_connect(db_path))
    proof = auth.issue_setup_proof()
    auth.setup_owner(proof, "a-long-owner-password")
    local_client = TestClient(
        app, base_url="http://localhost:8765", client=("127.0.0.1", 50123)
    )
    response = local_client.post(
        "/api/v1/auth/local-setup-proof",
        headers={"Origin": "http://localhost:8765", "Sec-Fetch-Site": "same-origin"},
    )
    assert response.status_code == 409
    assert response.json()["error"]["message"] == "Owner setup is already complete"


def test_local_setup_proof_rejects_cross_origin_and_remote_clients():
    cross_origin = TestClient(
        app, base_url="http://localhost:8765", client=("127.0.0.1", 50123)
    )
    response = cross_origin.post(
        "/api/v1/auth/local-setup-proof",
        headers={"Origin": "http://attacker.example", "Sec-Fetch-Site": "cross-site"},
    )
    assert response.status_code == 403

    remote = TestClient(
        app, base_url="http://localhost:8765", client=("192.0.2.10", 50123)
    )
    response = remote.post(
        "/api/v1/auth/local-setup-proof",
        headers={"Origin": "http://localhost:8765"},
    )
    assert response.status_code == 403


def test_native_folder_selection_creates_private_opaque_root(tmp_path, monkeypatch):
    from transferiq import auth, filesystem
    from transferiq.database import apply_migrations, connect as db_connect

    db_path = tmp_path / "native-picker.sqlite3"
    apply_migrations(db_path)
    monkeypatch.setattr(auth, "connect", lambda path=None: db_connect(db_path))
    monkeypatch.setattr(filesystem, "connect", lambda path=None: db_connect(db_path))
    selected = tmp_path / "My Documents"
    selected.mkdir()
    monkeypatch.setattr(filesystem, "select_directory", lambda: str(selected))

    local_client = TestClient(
        app, base_url="http://localhost:8765", client=("127.0.0.1", 50123)
    )
    proof = auth.issue_setup_proof()
    setup = local_client.post(
        "/api/v1/auth/setup",
        json={"setup_proof": proof, "password": "a-long-owner-password",
              "display_name": "Local Owner"},
    )
    assert setup.status_code == 201
    csrf = local_client.cookies.get("transferiq_csrf")
    session_cookie = local_client.cookies.get("__Host-tq_session")
    headers = {
        "Origin": "http://localhost:8765", "X-CSRF-Token": csrf,
        "Cookie": f"__Host-tq_session={session_cookie}; transferiq_csrf={csrf}",
    }
    selection_response = local_client.post(
        "/api/v1/files/roots/selection", json={}, headers=headers
    )
    assert selection_response.status_code == 201
    selection = selection_response.json()["data"]
    assert selection["display_name"] == "My Documents"
    assert str(selected) not in selection_response.text
    response = local_client.post(
        "/api/v1/files/roots",
        json={"display_name": "My Documents",
              "selection_handle": selection["selection_handle"],
              "permissions": ["browse", "read", "write", "rename"]},
        headers=headers,
    )
    assert response.status_code == 201
    root = response.json()["data"]
    assert root["display_name"] == "My Documents"
    assert set(root["permissions"]) == {"list", "read", "create", "rename"}
    assert "canonical_path" not in root
    assert str(selected) not in response.text

    listed = local_client.get("/api/v1/files/roots", headers={
        "Cookie": f"__Host-tq_session={session_cookie}; transferiq_csrf={csrf}"
    })
    assert listed.status_code == 200
    assert listed.json()["data"][0]["id"] == root["id"]

    revoked = local_client.delete(
        "/api/v1/files/roots/" + root["id"], headers=headers
    )
    assert revoked.status_code == 204
    after_revoke = local_client.get(
        "/api/v1/files/roots",
        headers={"Cookie": f"__Host-tq_session={session_cookie}; transferiq_csrf={csrf}"},
    )
    assert after_revoke.status_code == 200
    assert after_revoke.json()["data"] == []
    unavailable = local_client.get(
        "/api/v1/files/local/" + root["id"],
        headers={"Cookie": f"__Host-tq_session={session_cookie}; transferiq_csrf={csrf}"},
    )
    assert unavailable.status_code == 404


def test_native_folder_picker_is_unavailable_to_remote_https_hosts():
    remote_client = TestClient(
        app, base_url="https://engine.example.test", client=("192.0.2.30", 50123)
    )
    response = remote_client.post(
        "/api/v1/files/roots/selection", json={},
        headers={"Origin": "https://engine.example.test"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["message"] == (
        "Native folder selection is available only from the local loopback app"
    )


def test_native_folder_selection_never_accepts_a_browser_path(tmp_path, monkeypatch):
    from transferiq import auth
    from transferiq.database import apply_migrations, connect as db_connect

    db_path = tmp_path / "no-browser-path.sqlite3"
    apply_migrations(db_path)
    monkeypatch.setattr(auth, "connect", lambda path=None: db_connect(db_path))
    proof = auth.issue_setup_proof()
    auth.setup_owner(proof, "a-long-owner-password")
    picker_calls = []
    from transferiq import filesystem
    monkeypatch.setattr(filesystem, "select_directory", lambda: picker_calls.append(True))
    local_client = TestClient(
        app, base_url="http://localhost:8765", client=("127.0.0.1", 50123)
    )
    # Auth setup is performed directly above; create a session via the login route.
    login = local_client.post(
        "/api/v1/auth/login", json={"password": "a-long-owner-password"}
    )
    assert login.status_code == 200
    csrf = local_client.cookies.get("transferiq_csrf")
    session_cookie = local_client.cookies.get("__Host-tq_session")
    headers = {
        "Origin": "http://localhost:8765", "X-CSRF-Token": csrf,
        "Cookie": f"__Host-tq_session={session_cookie}; transferiq_csrf={csrf}",
    }
    response = local_client.post(
        "/api/v1/files/roots/selection",
        json={"path": str(tmp_path)},
        headers=headers,
    )
    assert response.status_code == 422
    assert picker_calls == []


def test_local_root_routes_require_authenticated_https_session():
    secure_client = TestClient(app, base_url="https://testserver")
    response = secure_client.get("/api/v1/files/roots")
    assert response.status_code == 401
    assert response.json()["error"]["message"] == "Authentication required"
    browse = secure_client.get("/api/v1/files/local/not-a-root")
    assert browse.status_code == 401
    assert browse.json()["error"]["message"] == "Authentication required"


def test_local_root_routes_refuse_plain_http():
    assert client.get("/api/v1/files/roots").status_code == 400
    response = client.get("/api/v1/files/local/not-a-root")
    assert response.status_code == 400
    assert response.json()["error"]["message"] == "HTTPS is required for local filesystem access"


def test_update_apply_requires_authenticated_session():
    secure_client = TestClient(app, base_url="https://localhost:8765", client=("127.0.0.1", 50123))
    response = secure_client.post("/api/v1/updates/apply", json={})
    assert response.status_code == 401
    assert response.json()["error"]["message"] == "Authentication required"


def test_loopback_ip_origin_is_accepted_over_http():
    local_client = TestClient(
        app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50123)
    )
    response = local_client.get("/api/v1/connections/not-a-profile/browse")
    assert response.status_code == 401
    assert response.json()["error"]["message"] == "Authentication required"

def test_update_apply_is_not_exposed_to_remote_https_clients():
    remote_client = TestClient(
        app, base_url="https://engine.example.test", client=("192.0.2.30", 50123)
    )
    response = remote_client.post(
        "/api/v1/updates/apply", json={},
        headers={"Origin": "https://engine.example.test"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["message"] == "In-app updates are available only through the local engine"
