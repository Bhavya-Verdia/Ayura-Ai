"""Gym strength days and strong yoga days on the same weekday are named."""
from unittest.mock import AsyncMock, MagicMock

import pytest

from services.week_load import clashes, latest_pair


def _gym(*days):
    return {"four_week_plan": [{"days": [
        {"day_name": n, "type": t, "focus": f, "main_workout": [{}] if t != "recovery" else []}
        for n, t, f in days]}]}


def _yoga(*days):
    return {"weekly_schedule": [{"day_name": n, "intensity": i, "intensity_label": i.title(), "rest": False}
                                for n, i in days]}


GYM = _gym(("Monday", "strength", "Full Body"), ("Tuesday", "recovery", "Rest & Recovery"),
           ("Wednesday", "strength", "Full Body"), ("Saturday", "cardio", "Conditioning & Core"))


def test_a_strength_day_and_a_strong_yoga_day_together_is_a_clash():
    out = clashes(GYM, _yoga(("Monday", "strong"), ("Tuesday", "strong"), ("Wednesday", "gentle")))
    assert [c["day_name"] for c in out["clashes"]] == ["Monday"]
    assert out["clashes"][0]["gym_focus"] == "Full Body"
    assert out["easier_days"] == ["Tuesday"]


def test_conditioning_and_gentle_yoga_are_not_clashes():
    out = clashes(GYM, _yoga(("Saturday", "strong"), ("Monday", "restorative")))
    assert out["clashes"] == []


def test_a_yoga_rest_day_is_never_a_clash():
    yoga = {"weekly_schedule": [{"day_name": "Monday", "intensity": "strong", "rest": True}]}
    assert clashes(GYM, yoga)["clashes"] == []


def test_real_plans_can_be_compared():
    from services.gym_plan_engine import generate_gym_plan
    from services.yoga_plan_engine import generate_yoga_plan
    gym = generate_gym_plan({"age": 30, "gender": "male", "weight_kg": 75, "height_cm": 178,
                             "dominant_dosha": "pitta", "medical_history": []},
                            {"workout_days_per_week": 4, "gym_goal": "muscle_gain",
                             "strength_level": "intermediate", "equipment": ["full_gym"], "session_minutes": 60})
    yoga = generate_yoga_plan({"age": 30, "gender": "male", "dominant_dosha": "pitta",
                               "vikriti_dominant": "pitta", "medical_history": []},
                              {"yoga_experience": "intermediate", "time_available_minutes": 45,
                               "yoga_goal": "strength"})
    out = clashes(gym, yoga)
    assert isinstance(out["clashes"], list) and out["easier_days"]
    for c in out["clashes"]:
        assert c["day_name"] in {d["day_name"] for d in gym["four_week_plan"][0]["days"]}


@pytest.mark.asyncio
async def test_only_current_plans_are_read():
    db = MagicMock()
    db.plan_history.find_one = AsyncMock(return_value=None)
    gym, yoga = await latest_pair(db, "u1")
    assert gym == {} and yoga == {}
    q = db.plan_history.find_one.await_args.args[0]
    assert "$gte" in q["generated_at"]
