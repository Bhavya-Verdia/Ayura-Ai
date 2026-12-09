"""Logging a meal or a workout from chat, and reading lab results there."""
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services import chat_logging as cl
from services.diet_log import log_key as meal_key
from services.workout_log import log_key as workout_key

# 2026-12-07 is a Monday.
GEN = datetime(2026, 12, 7, 6, 0, tzinfo=timezone.utc)


def _user(tz="Asia/Kolkata"):
    return SimpleNamespace(id="u1", timezone=tz, gender="female", pregnancy_status=None)


def _db(plan_doc):
    db = SimpleNamespace()
    db.plan_history = SimpleNamespace(find_one=AsyncMock(return_value=plan_doc))
    db.meal_logs = SimpleNamespace(replace_one=AsyncMock())
    db.workout_logs = SimpleNamespace(replace_one=AsyncMock())
    db.activity_days = SimpleNamespace(update_one=AsyncMock())
    return db


def _diet_doc():
    week = lambda n: {"week_number": n, "daily_plan": {
        "Tuesday": {"lunch": {"meal_name": f"Moong khichdi w{n}",
                              "components": [{"food": "moong_dal_yellow", "g": 60}]}}}}
    return {"_id": "hist-1", "generated_at": GEN, "plan_type": "diet",
            "plan_data": {"diet_plan": {"plan_id": "diet-abc", "diet_weeks": [week(1), week(2)]}}}


def _gym_doc():
    day = {"day": 2, "day_name": "Tuesday", "main_workout": [
        {"exercise_id": "goblet_squat", "exercise_name": "Goblet Squat"},
        {"exercise_id": "db_bench_press", "exercise_name": "Dumbbell Bench Press"},
        {"exercise_id": "bike_intervals", "exercise_name": "Bike Intervals", "role": "conditioning"},
    ]}
    return {"_id": "gym-1", "generated_at": GEN, "plan_type": "gym",
            "plan_data": {"gym_plan": {"four_week_plan": [{"days": [day]}, {"days": [day]}]}}}


# ── today ────────────────────────────────────────────────────────────────────

def test_today_is_the_users_day_not_the_servers():
    # 20:00 UTC Monday is 01:30 Tuesday in India.
    now = datetime(2026, 12, 7, 20, 0, tzinfo=timezone.utc)
    assert cl.plan_today(GEN, "Asia/Kolkata", now)["weekday"] == "Tuesday"
    assert cl.plan_today(GEN, "UTC", now)["weekday"] == "Monday"


def test_week_counts_in_sevens_and_the_plan_ends_on_day_28():
    assert cl.plan_today(GEN, "UTC", datetime(2026, 12, 15, 9, tzinfo=timezone.utc))["week"] == 2
    assert cl.plan_today(GEN, "UTC", datetime(2027, 1, 4, 9, tzinfo=timezone.utc)) is None
    assert cl.plan_today(GEN, "UTC", datetime(2026, 12, 6, 9, tzinfo=timezone.utc)) is None


def test_a_bad_timezone_falls_back_to_utc():
    assert cl.plan_today(GEN, "Asia/Calcutta-ish", datetime(2026, 12, 8, 9, tzinfo=timezone.utc))


# ── meals ────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_a_meal_logged_in_chat_is_the_one_the_diet_screen_shows():
    db = _db(_diet_doc())
    now = datetime(2026, 12, 8, 8, 0, tzinfo=timezone.utc)  # Tuesday, week 1
    msg = await cl.log_meal_today(db, _user(), "Lunch", "eaten", now=now)
    assert msg.startswith("Logged Tuesday's lunch (Moong khichdi w1)")
    record = db.meal_logs.replace_one.await_args.args[1]
    # Same key and plan id DietView writes, so the plan shows it as eaten.
    assert record["_id"] == meal_key("u1", "diet-abc", 1, "Tuesday", "lunch")
    assert record["foods"] == ["moong_dal_yellow"] and record["status"] == "eaten"
    db.activity_days.update_one.assert_awaited()


@pytest.mark.asyncio
async def test_a_meal_that_is_not_in_todays_plan_is_not_logged():
    db = _db(_diet_doc())
    msg = await cl.log_meal_today(db, _user(), "dinner", "eaten",
                                  now=datetime(2026, 12, 8, 8, tzinfo=timezone.utc))
    assert "no dinner" in msg
    db.meal_logs.replace_one.assert_not_awaited()


@pytest.mark.asyncio
async def test_unknown_slot_or_status_is_refused():
    db = _db(_diet_doc())
    assert "Unknown meal" in await cl.log_meal_today(db, _user(), "brunch", "eaten")
    assert "Unknown status" in await cl.log_meal_today(db, _user(), "lunch", "devoured")
    db.meal_logs.replace_one.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_finished_plan_is_not_logged_into():
    db = _db(_diet_doc())
    msg = await cl.log_meal_today(db, _user(), "lunch", "eaten",
                                  now=datetime(2027, 2, 1, tzinfo=timezone.utc))
    assert "over" in msg
    db.meal_logs.replace_one.assert_not_awaited()


# ── workouts ─────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_a_workout_logged_in_chat_uses_the_gym_screens_key():
    db = _db(_gym_doc())
    msg = await cl.log_workout_today(db, _user(), "squats", [{"kg": 16, "reps": 10}] * 3,
                                     effort="right", now=datetime(2026, 12, 8, 8, tzinfo=timezone.utc))
    assert msg.startswith("Logged Goblet Squat")
    record = db.workout_logs.replace_one.await_args.args[1]
    assert record["_id"] == workout_key("u1", "gym-1", 1, 2, "goblet_squat")
    assert record["sets"] == [{"kg": 16.0, "reps": 10}] * 3 and record["effort"] == "right"


@pytest.mark.asyncio
async def test_conditioning_is_logged_as_minutes():
    db = _db(_gym_doc())
    msg = await cl.log_workout_today(db, _user(), "bike", minutes=12,
                                     now=datetime(2026, 12, 8, 8, tzinfo=timezone.utc))
    assert "12 min" in msg
    assert db.workout_logs.replace_one.await_args.args[1]["minutes"] == 12


@pytest.mark.asyncio
async def test_an_ambiguous_or_unknown_exercise_asks_instead_of_guessing():
    db = _db(_gym_doc())
    now = datetime(2026, 12, 8, 8, tzinfo=timezone.utc)
    msg = await cl.log_workout_today(db, _user(), "deadlift", [{"kg": 60, "reps": 5}], now=now)
    assert "Could not tell" in msg and "Goblet Squat" in msg
    db.workout_logs.replace_one.assert_not_awaited()


@pytest.mark.asyncio
async def test_nothing_is_logged_without_sets_or_minutes_and_bad_sets_are_dropped():
    db = _db(_gym_doc())
    now = datetime(2026, 12, 8, 8, tzinfo=timezone.utc)
    msg = await cl.log_workout_today(db, _user(), "goblet squat",
                                     [{"kg": -5, "reps": 8}, {"kg": "x", "reps": 8}, {"kg": 10, "reps": 0}], now=now)
    assert msg.startswith("Nothing to log")
    db.workout_logs.replace_one.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_rest_day_has_nothing_to_log():
    db = _db(_gym_doc())
    msg = await cl.log_workout_today(db, _user(), "squat", [{"kg": 10, "reps": 8}],
                                     now=datetime(2026, 12, 9, 8, tzinfo=timezone.utc))  # Wednesday
    assert "not a training day" in msg


# ── lab results ──────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_lab_results_are_readings_not_diagnoses(monkeypatch):
    import routes.labs as labs
    from services.lab_results import classify

    async def fake_results(db, user):
        return [
            {"test": "hba1c", "label": "HbA1c", "unit": "%", "value": 7.1, "taken_on": "2026-11-01",
             **classify("hba1c", 7.1, "female")},
        ]
    monkeypatch.setattr(labs, "user_results", fake_results)
    out = await cl.lab_summary(None, _user())
    assert "HbA1c: 7.1 %" in out and "never say they have a disease" in out
    assert "you have" not in out.lower().split("never say")[0]


@pytest.mark.asyncio
async def test_no_lab_results_says_where_to_add_them(monkeypatch):
    import routes.labs as labs
    monkeypatch.setattr(labs, "user_results", AsyncMock(return_value=[]))
    assert "Progress page" in await cl.lab_summary(None, _user())


def test_the_agent_offers_the_new_tools():
    from ai.agents.health_agent import build_tools
    names = {t.name for t in build_tools(None, SimpleNamespace(id="u1"), {}, {})}
    assert {"log_meal", "log_workout", "get_lab_results"} <= names
