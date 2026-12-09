"""Verifying an email signs the person in, once."""
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from main import app
from services.auth_service import create_verification_token

USER = {"_id": "u-new", "name": "New", "email": "new@example.com", "auth_provider": "local",
        "password_hash": "x", "is_active": True, "is_admin": False, "is_verified": False,
        "onboarding_complete": False,
        "created_at": datetime.now(timezone.utc), "updated_at": datetime.now(timezone.utc)}


def _client():
    return TestClient(app, client=("198.51.100.220", 50000))


def test_the_first_click_verifies_and_signs_in(mock_db):
    mock_db.users.find_one = AsyncMock(return_value=dict(USER))
    mock_db.users.update_one = AsyncMock(return_value=SimpleNamespace(modified_count=1))
    resp = _client().post("/api/auth/verify-email", json={"token": create_verification_token("new@example.com")})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["signed_in"] is True and body["onboarding_complete"] is False
    assert "ayura_access" in resp.cookies and "ayura_refresh" in resp.cookies
    # Tokens travel only as HTTP-only cookies, never in the body.
    assert "access_token" not in body
    filt = mock_db.users.update_one.await_args.args[0]
    assert filt["is_verified"] == {"$ne": True}


def test_an_already_verified_account_is_not_signed_in_by_an_old_link(mock_db):
    mock_db.users.find_one = AsyncMock(return_value={**USER, "is_verified": True})
    mock_db.users.update_one = AsyncMock()
    resp = _client().post("/api/auth/verify-email", json={"token": create_verification_token("new@example.com")})
    assert resp.status_code == 200 and resp.json()["signed_in"] is False
    assert "ayura_access" not in resp.cookies
    mock_db.users.update_one.assert_not_awaited()


def test_a_click_that_loses_the_race_does_not_sign_in(mock_db):
    mock_db.users.find_one = AsyncMock(return_value=dict(USER))
    mock_db.users.update_one = AsyncMock(return_value=SimpleNamespace(modified_count=0))
    resp = _client().post("/api/auth/verify-email", json={"token": create_verification_token("new@example.com")})
    assert resp.json()["signed_in"] is False and "ayura_access" not in resp.cookies


def test_a_bad_token_is_refused(mock_db):
    assert _client().post("/api/auth/verify-email", json={"token": "nope"}).status_code == 400
