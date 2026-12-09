"""Avatars are stored in MongoDB, not on the server's disk."""
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

import main
from main import app
from services.auth_service import create_access_token

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


@pytest.fixture
def client(mock_db, monkeypatch, tmp_path):
    mock_db.users.find_one = AsyncMock(return_value={
        "_id": "test-uuid-1234", "name": "T", "email": "t@ayura.com", "auth_provider": "local",
        "is_active": True, "is_admin": False, "is_verified": True, "onboarding_complete": True,
        "avatar_url": "/uploads/test-uuid-1234_old.png",
        "created_at": datetime.now(timezone.utc), "updated_at": datetime.now(timezone.utc)})
    mock_db.users.update_one = AsyncMock()
    mock_db.avatars.replace_one = AsyncMock()
    mock_db.avatars.delete_one = AsyncMock()
    monkeypatch.setattr(main, "get_mongodb", lambda: mock_db)
    monkeypatch.setattr(main, "uploads_dir", str(tmp_path))
    c = TestClient(app, client=("198.51.100.200", 50000))
    c.cookies.set("ayura_access", create_access_token("test-uuid-1234", "t@ayura.com"))
    return c


def test_an_upload_goes_to_mongo_and_the_old_one_is_removed(client, mock_db, monkeypatch):
    from config import settings
    monkeypatch.setattr(settings, "S3_BUCKET_NAME", None)
    resp = client.post("/api/profile/avatar", files={"file": ("me.png", PNG, "image/png")})
    assert resp.status_code == 200, resp.text
    name = resp.json()["avatar_url"].removeprefix("/uploads/")
    doc = mock_db.avatars.replace_one.await_args.args[1]
    assert doc["_id"] == name and doc["user_id"] == "test-uuid-1234"
    assert bytes(doc["data"]) == PNG and doc["content_type"] == "image/png"
    assert mock_db.avatars.delete_one.await_args.args[0] == {"_id": "test-uuid-1234_old.png", "user_id": "test-uuid-1234"}


def test_a_stored_avatar_is_served_at_its_old_url(client, mock_db):
    mock_db.avatars.find_one = AsyncMock(return_value={"data": PNG, "content_type": "image/png"})
    resp = client.get("/uploads/test-uuid-1234_ab12.png")
    assert resp.status_code == 200 and resp.content == PNG
    assert resp.headers["content-type"] == "image/png"


def test_a_legacy_disk_avatar_still_loads(client, mock_db, tmp_path):
    mock_db.avatars.find_one = AsyncMock(return_value=None)
    (tmp_path / "u_legacy.jpg").write_bytes(b"\xff\xd8\xffjpeg")
    resp = client.get("/uploads/u_legacy.jpg")
    assert resp.status_code == 200 and resp.content.startswith(b"\xff\xd8\xff")


def test_nothing_outside_the_avatar_names_is_served(client, mock_db):
    mock_db.avatars.find_one = AsyncMock(return_value=None)
    for path in ("/uploads/..%2Fconfig.py", "/uploads/x.html", "/uploads/missing.png"):
        assert client.get(path).status_code == 404, path
