"""Signing in with an emailed six-digit code."""
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import itertools

import pytest
from fastapi.testclient import TestClient

import routes.auth as auth
from main import app


class FakeCodes:
    """Just enough of a collection for one row per address."""
    def __init__(self):
        self.rows = {}

    async def find_one(self, q):
        return dict(self.rows[q["_id"]]) if q["_id"] in self.rows else None

    async def replace_one(self, q, doc, upsert=False):
        self.rows[q["_id"]] = dict(doc)

    async def update_one(self, q, update):
        row = self.rows.get(q["_id"])
        if row is None:
            return
        row.update(update.get("$set", {}))
        for k in update.get("$unset", {}):
            row.pop(k, None)


# Each test its own address, so these requests never spend the per-IP auth
# allowance the rest of the suite's auth tests run on.
_ip = itertools.count(1)


def _client():
    return TestClient(app, client=(f"198.51.100.{next(_ip)}", 50000))


USER = {"_id": "u1", "name": "Asha", "email": "asha@example.com", "auth_provider": "local",
        "is_active": True, "is_admin": False, "is_verified": True, "password_hash": "x",
        "created_at": datetime.now(timezone.utc), "updated_at": datetime.now(timezone.utc)}


@pytest.fixture
def env(mock_db, monkeypatch):
    sent = []
    codes = FakeCodes()
    mock_db.login_codes = codes
    mock_db.users.find_one = AsyncMock(return_value=dict(USER))
    mock_db.users.update_one = AsyncMock()
    mock_db.refresh_tokens.insert_one = AsyncMock()

    async def fake_send(to, code):
        sent.append((to, code))
    monkeypatch.setattr(auth, "send_login_code_email", fake_send)
    return _client(), mock_db, codes, sent


def _request(client, email="asha@example.com"):
    return client.post("/api/auth/email-code/request", json={"email": email})


def test_a_code_is_sent_and_signs_in_once(env):
    client, db, codes, sent = env
    assert _request(client).status_code == 200
    (to, code), = sent
    assert to == "asha@example.com" and len(code) == 6
    # Never stored in the clear.
    assert code not in str(codes.rows)
    resp = client.post("/api/auth/email-code/verify", json={"email": "ASHA@example.com", "code": code})
    assert resp.status_code == 200, resp.text
    assert "ayura_access" in resp.cookies
    again = client.post("/api/auth/email-code/verify", json={"email": "asha@example.com", "code": code})
    assert again.status_code == 400


def test_an_unknown_address_gets_the_same_answer_and_no_email(env):
    client, db, codes, sent = env
    db.users.find_one = AsyncMock(return_value=None)
    resp = _request(client, "nobody@example.com")
    assert resp.status_code == 200 and "If an account exists" in resp.json()["message"]
    assert sent == [] and codes.rows == {}


def test_five_wrong_codes_burn_the_real_one(env):
    client, db, codes, sent = env
    _request(client)
    (_, code), = sent
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(auth.LOGIN_CODE_MAX_ATTEMPTS):
        assert client.post("/api/auth/email-code/verify",
                           json={"email": "asha@example.com", "code": wrong}).status_code == 400
    assert client.post("/api/auth/email-code/verify",
                       json={"email": "asha@example.com", "code": code}).status_code == 400


def test_an_expired_code_fails(env):
    client, db, codes, sent = env
    _request(client)
    (_, code), = sent
    codes.rows["asha@example.com"]["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)
    assert client.post("/api/auth/email-code/verify",
                       json={"email": "asha@example.com", "code": code}).status_code == 400


def test_one_email_a_minute_and_five_a_day(env):
    client, db, codes, sent = env
    _request(client)
    assert _request(client).status_code == 429
    row = codes.rows["asha@example.com"]
    row["sent_at"] = datetime.now(timezone.utc) - timedelta(minutes=2)
    row["sent_today"] = auth.LOGIN_CODE_PER_DAY
    assert _request(client).status_code == 429
    assert len(sent) == 1


def test_an_unverified_password_is_dropped_when_the_mailbox_is_proved(env):
    """Someone may have registered this address first with a password of their own.
    The code proves the owner; that password was never theirs."""
    client, db, codes, sent = env
    db.users.find_one = AsyncMock(return_value={**USER, "is_verified": False})
    _request(client)
    (_, code), = sent
    assert client.post("/api/auth/email-code/verify",
                       json={"email": "asha@example.com", "code": code}).status_code == 200
    update = db.users.update_one.await_args.args[1]["$set"]
    assert update["is_verified"] is True and update["password_hash"] is None


def test_the_code_must_be_six_digits(env):
    client, *_ = env
    assert client.post("/api/auth/email-code/verify",
                       json={"email": "asha@example.com", "code": "12ab56"}).status_code == 422


def test_phone_otp_is_attempt_limited(mock_db):
    client = _client()
    row = {"_id": "o1", "phone_number": "+919999999999", "code_hash": "nope", "attempts": 4,
           "expires_at": datetime.now(timezone.utc) + timedelta(minutes=5)}
    mock_db.otps.find_one = AsyncMock(return_value=row)
    mock_db.otps.delete_one = AsyncMock()
    resp = client.post("/api/auth/verify-otp", json={"phone_number": "+919999999999", "code": "123456"})
    assert resp.status_code == 400
    mock_db.otps.delete_one.assert_awaited()
