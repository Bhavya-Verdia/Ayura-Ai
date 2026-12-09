"""Thumbs up / down on an assistant reply."""
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from main import app
from services.auth_service import create_access_token


@pytest.fixture
def auth_client(mock_db, monkeypatch):
    import routes.chat as chat
    mock_db.users.find_one = AsyncMock(return_value={
        "_id": "test-uuid-1234", "name": "Test User", "email": "test@ayura.com",
        "auth_provider": "local", "is_active": True, "is_admin": False,
        "is_verified": True, "onboarding_complete": True,
        "created_at": datetime.now(timezone.utc), "updated_at": datetime.now(timezone.utc),
    })
    monkeypatch.setattr(chat, "get_mongodb", lambda: mock_db)
    client = TestClient(app)
    client.cookies.set("ayura_access", create_access_token("test-uuid-1234", "test@ayura.com"))
    return client


def test_a_rating_is_kept_on_the_users_own_ai_message(auth_client, mock_db):
    mock_db.chat_messages.update_one = AsyncMock(return_value=SimpleNamespace(matched_count=1))
    resp = auth_client.post("/api/chat/messages/m1/feedback", json={"rating": "down", "comment": " wrong dose "})
    assert resp.status_code == 200, resp.text
    filt, update = mock_db.chat_messages.update_one.await_args.args
    # Scoped to the caller and to replies: nobody rates someone else's chat, or their own question.
    assert filt == {"_id": "m1", "user_id": "test-uuid-1234", "role": "ai"}
    assert update["$set"]["feedback"]["rating"] == "down"
    assert update["$set"]["feedback"]["comment"] == "wrong dose"


def test_a_null_rating_clears_it(auth_client, mock_db):
    mock_db.chat_messages.update_one = AsyncMock(return_value=SimpleNamespace(matched_count=1))
    auth_client.post("/api/chat/messages/m1/feedback", json={"rating": None})
    assert mock_db.chat_messages.update_one.await_args.args[1] == {"$unset": {"feedback": ""}}


def test_rating_a_message_that_is_not_yours_is_404(auth_client, mock_db):
    mock_db.chat_messages.update_one = AsyncMock(return_value=SimpleNamespace(matched_count=0))
    assert auth_client.post("/api/chat/messages/x/feedback", json={"rating": "up"}).status_code == 404


def test_only_up_or_down(auth_client):
    assert auth_client.post("/api/chat/messages/m1/feedback", json={"rating": "meh"}).status_code == 422
