"""A current gym plan's training days raise the diet's activity level, never lower it."""
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from services.diet_energy import energy_target
from services.diet_training_load import effective_activity, gym_training_days, training_days_in


@pytest.mark.parametrize("stated,days,expected", [
    ("sedentary", 5, "active"), ("sedentary", 3, "moderate"), ("sedentary", 2, "light"),
    ("light", 4, "moderate"),
    ("active", 2, "active"),          # never lowered
    ("very_active", 6, "very_active"),
    ("sedentary", None, "sedentary"),
    (None, 7, "active"),              # very active is not reachable from gym days alone
])
def test_effective_activity(stated, days, expected):
    assert effective_activity(stated, days)[0] == expected


def test_the_plan_says_when_it_raised_the_level():
    level, note = effective_activity("sedentary", 5)
    assert level == "active" and "5 days a week" in note and "mostly sitting" in note
    assert effective_activity("active", 5)[1] is None


def test_a_desk_worker_on_a_five_day_gym_plan_is_fed_for_it():
    base = {"age": 30, "gender": "male", "height_cm": 178, "weight_kg": 75,
            "activity_level": "sedentary", "medical_history": []}
    desk = energy_target(base, {})
    training = energy_target({**base, "gym_training_days": 5}, {})
    assert training["target_calories"] > desk["target_calories"] + 300
    assert any("gym plan trains 5 days" in n for n in training["notes"])


def _gym_plan(days):
    week = [{"day": i, "day_name": n, "type": t, "main_workout": [{"exercise_id": "x"}] if t != "rest" else []}
            for i, (n, t) in enumerate(days, 1)]
    return {"gym_plan": {"four_week_plan": [{"days": week}]}}


def test_training_days_are_counted_from_the_plan_not_the_week():
    plan = _gym_plan([("Monday", "strength"), ("Tuesday", "rest"), ("Wednesday", "cardio"),
                      ("Thursday", "rest"), ("Friday", "strength")])
    assert training_days_in(plan) == 3
    assert training_days_in({}) is None


@pytest.mark.asyncio
async def test_only_a_current_gym_plan_counts():
    db = MagicMock()
    db.plan_history.find_one = AsyncMock(return_value=None)
    assert await gym_training_days(db, "u1") is None
    q = db.plan_history.find_one.await_args.args[0]
    assert q["plan_type"] == "gym" and "$gte" in q["generated_at"]
    db.plan_history.find_one = AsyncMock(return_value={"plan_data": _gym_plan(
        [("Monday", "strength"), ("Wednesday", "strength"), ("Friday", "strength"), ("Saturday", "strength")])})
    assert await gym_training_days(db, "u1") == 4
    assert await gym_training_days(None, "u1") is None


def test_no_gym_plan_leaves_the_diet_cache_key_alone():
    import asyncio
    from routes.plan_runner import _check_plan_cache
    db = MagicMock()
    db.plan_history.find_one = AsyncMock(return_value=None)

    def key(p):
        return asyncio.run(_check_plan_cache(db, "u", "diet", p, {}, False))[1]
    base = {"age": 30}
    assert key(base) == key({**base, "gym_training_days": None})
    assert key(base) != key({**base, "gym_training_days": 5})
