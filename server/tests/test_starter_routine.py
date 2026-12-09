"""The first assessment makes a first plan: a starter routine, once."""
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

import routes.plans as plans
from schemas.user_schema import UserDocument


def _user():
    return UserDocument(_id="u1", email="a@b.c", name="n", dominant_dosha="vata",
                        created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc))


@pytest.mark.asyncio
async def test_a_starter_is_made_when_there_is_no_routine(monkeypatch):
    calls = []

    async def fake_build(db, user, **kw):
        calls.append(kw)
        return {"plan_id": "r1", "starter": True}
    monkeypatch.setattr(plans, "_build_routine", fake_build)
    db = MagicMock()
    db.plan_history.find_one = AsyncMock(return_value=None)
    out = await plans.starter_routine(user=_user(), db=db)
    assert out["created"] is True and calls == [{"starter": True}]


@pytest.mark.asyncio
async def test_an_existing_routine_is_left_alone(monkeypatch):
    monkeypatch.setattr(plans, "_build_routine", AsyncMock(side_effect=AssertionError("must not build")))
    db = MagicMock()
    db.plan_history.find_one = AsyncMock(return_value={"_id": "old"})
    assert await plans.starter_routine(user=_user(), db=db) == {"created": False}


@pytest.mark.asyncio
async def test_without_starter_missing_preferences_still_ask_for_the_form():
    from fastapi import HTTPException
    db = MagicMock()
    db.user_preferences.find_one = AsyncMock(return_value=None)
    db.lab_results.find.return_value.sort.return_value.limit.return_value.to_list = AsyncMock(return_value=[])
    with pytest.raises(HTTPException) as exc:
        await plans._build_routine(db, _user())
    assert exc.value.status_code == 422


def test_the_routine_form_defaults_are_neutral():
    """A starter is built on these, so none of them may assume anything about the
    person: no fasting, the assessed Agni, the Dosha's own wake time."""
    from schemas.preferences_schema import RoutinePreferences
    d = RoutinePreferences().model_dump()
    assert d["wake_preference"] == "natural" and d["agni_type_self_report"] == "assessed"
    assert d["intermittent_fasting"] == "no" and d["fasting_days"] == []


def test_a_starter_never_saves_preferences():
    import inspect
    src = inspect.getsource(plans._build_routine)
    assert "user_preferences.update_one" not in src and "user_preferences.insert_one" not in src
