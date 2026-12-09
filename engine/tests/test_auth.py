import pytest

from transferiq.auth import (
    AuthenticationFailed, AuthenticationRateLimited, SessionInvalid, SetupUnavailable,
    authenticate_session, issue_setup_proof, login, logout, setup_owner,
)
from transferiq.database import connect


def test_first_owner_setup_consumes_one_time_proof_and_issues_session(tmp_path):
    path = tmp_path / "db.sqlite3"
    from transferiq.database import apply_migrations
    apply_migrations(path)
    proof = issue_setup_proof(path=path, now=1000)
    assert len(proof) == 43
    token, response = setup_owner(proof, "a-long-owner-password", "My TransferIQ", path=path, now=1001)
    assert response["data"]["owner"]["display_name"] == "My TransferIQ"
    assert response["data"]["session"]["absolute_expires_at"].endswith("Z")
    session = authenticate_session(token, path=path, now=1002)
    assert session["owner_id"]
    with pytest.raises(SetupUnavailable):
        issue_setup_proof(path=path, now=1003)
    with pytest.raises(SetupUnavailable):
        setup_owner(proof, "another-long-password", path=path, now=1004)


def test_setup_proof_is_expiring_and_single_use(tmp_path):
    from transferiq.database import apply_migrations
    path = tmp_path / "db.sqlite3"
    apply_migrations(path)
    proof = issue_setup_proof(path=path, now=2000)
    with pytest.raises(AuthenticationFailed, match="expired"):
        setup_owner(proof, "a-long-owner-password", path=path, now=2301)
    # Expired proof cannot be replayed even if the owner table remains empty.
    with pytest.raises(AuthenticationFailed):
        setup_owner(proof, "a-long-owner-password", path=path, now=2302)


def test_login_rejects_wrong_password_and_logout_revokes_session(tmp_path):
    from transferiq.database import apply_migrations
    path = tmp_path / "db.sqlite3"
    apply_migrations(path)
    proof = issue_setup_proof(path=path, now=3000)
    setup_owner(proof, "a-long-owner-password", path=path, now=3001)
    with pytest.raises(AuthenticationFailed):
        login("incorrect-password", path=path, now=3002)
    token, _ = login("a-long-owner-password", path=path, now=3003)
    assert authenticate_session(token, path=path, now=3004)["owner_id"]
    logout(token, path=path, now=3005)
    with pytest.raises(SessionInvalid):
        authenticate_session(token, path=path, now=3006)


def test_login_throttles_five_failures_per_peer_and_expires_lockout(tmp_path):
    from transferiq.database import apply_migrations
    path = tmp_path / "login-throttle.sqlite3"
    apply_migrations(path)
    proof = issue_setup_proof(path=path, now=5000)
    setup_owner(proof, "a-long-owner-password", path=path, now=5001)

    for now in range(5002, 5007):
        with pytest.raises(AuthenticationFailed):
            login("wrong-password", path=path, now=now, peer_id="192.0.2.10")

    with pytest.raises(AuthenticationRateLimited) as limited:
        login("a-long-owner-password", path=path, now=5006, peer_id="192.0.2.10")
    assert limited.value.retry_after == 300

    # A separate peer is not locked out by the first peer's failures.
    token, _ = login("a-long-owner-password", path=path, now=5006, peer_id="192.0.2.11")
    assert authenticate_session(token, path=path, now=5008)["owner_id"]

    # The original peer can authenticate once its five-minute lockout expires.
    token, _ = login("a-long-owner-password", path=path, now=5306, peer_id="192.0.2.10")
    assert authenticate_session(token, path=path, now=5307)["owner_id"]


def test_idle_session_expiry_is_enforced(tmp_path):
    from transferiq.database import apply_migrations
    path = tmp_path / "db.sqlite3"
    apply_migrations(path)
    proof = issue_setup_proof(path=path, now=4000)
    token, _ = setup_owner(proof, "a-long-owner-password", path=path, now=4001)
    with pytest.raises(SessionInvalid):
        authenticate_session(token, path=path, now=5802)
