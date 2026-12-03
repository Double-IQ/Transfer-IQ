import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import app
import app as local_engine


ORIGIN = "http://127.0.0.1:8765"


def client():
    return TestClient(app, base_url=ORIGIN)


def reset_state():
    local_engine.PAIRING_CODE = "test-pairing-code"
    local_engine.PAIRING_CODE_USED = False
    local_engine.SESSIONS.clear()


def setup_function():
    reset_state()


def test_health_is_available_without_pairing():
    response = client().get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ready"


def test_pairing_rejects_untrusted_origin():
    response = client().post(
        "/api/pair",
        headers={"Origin": "https://attacker.example"},
        json={"pairing_code": "test-pairing-code"},
    )
    assert response.status_code == 403
    assert local_engine.PAIRING_CODE_USED is False


def test_pairing_code_is_single_use():
    test_client = client()
    headers = {"Origin": ORIGIN}
    first = test_client.post("/api/pair", headers=headers, json={"pairing_code": "test-pairing-code"})
    second = test_client.post("/api/pair", headers=headers, json={"pairing_code": "test-pairing-code"})
    assert first.status_code == 200
    assert second.status_code == 401


def test_status_requires_valid_session():
    test_client = client()
    assert test_client.get("/api/status").status_code == 401
    token = local_engine.issue_session()
    response = test_client.get("/api/status", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["transfers"] == "not implemented"


def test_expired_session_is_rejected_and_removed():
    token = local_engine.issue_session()
    local_engine.SESSIONS[token] = 1
    response = client().get(
        "/api/status", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 401
    assert token not in local_engine.SESSIONS


def test_websocket_requires_valid_session_and_supports_ping():
    test_client = client()
    with pytest.raises(WebSocketDisconnect):
        with test_client.websocket_connect("/ws", headers={"Origin": ORIGIN, "Host": "127.0.0.1:8765"}) as websocket:
            websocket.send_json({"access_token": "not-a-session"})
            websocket.receive_json()

    token = local_engine.issue_session()
    with test_client.websocket_connect("/ws", headers={"Origin": ORIGIN, "Host": "127.0.0.1:8765"}) as websocket:
        websocket.send_json({"access_token": token})
        assert websocket.receive_json()["type"] == "authenticated"
        websocket.send_json({"type": "ping"})
        assert websocket.receive_json()["type"] == "pong"
