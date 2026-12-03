from fastapi.testclient import TestClient

from app import app
import app as local_engine


ORIGIN = "http://127.0.0.1:8765"


def reset_state():
    local_engine.PAIRING_CODE = "test-pairing-code"
    local_engine.PAIRING_CODE_USED = False
    local_engine.SESSIONS.clear()


def setup_function():
    reset_state()


def test_health_is_available_without_pairing():
    response = TestClient(app).get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ready"


def test_pairing_rejects_untrusted_origin():
    response = TestClient(app).post(
        "/api/pair",
        headers={"Origin": "https://attacker.example"},
        json={"pairing_code": "test-pairing-code"},
    )
    assert response.status_code == 403
    assert local_engine.PAIRING_CODE_USED is False


def test_pairing_code_is_single_use():
    client = TestClient(app)
    headers = {"Origin": ORIGIN}
    first = client.post("/api/pair", headers=headers, json={"pairing_code": "test-pairing-code"})
    second = client.post("/api/pair", headers=headers, json={"pairing_code": "test-pairing-code"})
    assert first.status_code == 200
    assert second.status_code == 401


def test_status_requires_valid_session():
    client = TestClient(app)
    assert client.get("/api/status").status_code == 401
    token = local_engine.issue_session()
    response = client.get("/api/status", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["transfers"] == "not implemented"


def test_expired_session_is_rejected_and_removed(monkeypatch):
    token = local_engine.issue_session()
    local_engine.SESSIONS[token] = 1
    response = TestClient(app).get(
        "/api/status", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 401
    assert token not in local_engine.SESSIONS


def test_websocket_requires_trusted_origin_and_valid_session():
    client = TestClient(app)
    with client.websocket_connect("/ws", headers={"Origin": ORIGIN}) as websocket:
        websocket.send_json({"access_token": "not-a-session"})
        try:
            websocket.receive_json()
            assert False, "unauthenticated WebSocket must close"
        except Exception:
            pass

    token = local_engine.issue_session()
    with client.websocket_connect("/ws", headers={"Origin": ORIGIN}) as websocket:
        websocket.send_json({"access_token": token})
        assert websocket.receive_json()["type"] == "authenticated"
        websocket.send_json({"type": "ping"})
        assert websocket.receive_json()["type"] == "pong"
