"""'What should I do today?' has one answer across every plan, at today's week."""
from datetime import datetime, timedelta, timezone

import pytest

from services.chat_service import build_today_detail


@pytest.fixture(scope="module")
def plans():
    from services.gym_plan_engine import generate_gym_plan
    from services.routine_engine import generate_routine_plan
    from services.yoga_plan_engine import generate_yoga_plan
    prof = {"age": 30, "gender": "male", "weight_kg": 75, "height_cm": 178, "dominant_dosha": "vata",
            "vikriti_dominant": "vata", "medical_history": []}
    gym = generate_gym_plan(prof, {"workout_days_per_week": 6, "gym_goal": "muscle_gain",
                                   "strength_level": "intermediate", "equipment": ["full_gym"],
                                   "session_minutes": 60})
    yoga = generate_yoga_plan(prof, {"yoga_experience": "beginner", "time_available_minutes": 30,
                                     "yoga_goal": "stress_relief"})
    routine = generate_routine_plan(prof, {})
    day = {s: {"meal_name": f"{s} meal"} for s in ("breakfast", "lunch", "snack", "dinner")}
    weekdays = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    diet = {"diet_weeks": [{"week_number": w, "daily_plan": {d: {k: {"meal_name": f"w{w} {k}"} for k in day}
                                                             for d in weekdays}} for w in (1, 2, 3, 4)]}
    return {"gym": {"gym_plan": gym}, "yoga": {"yoga_plan": yoga},
            "routine": {"routine_plan": routine}, "diet": {"diet_plan": diet}}


def _started(days_ago):
    return datetime.now(timezone.utc) - timedelta(days=days_ago)


def test_every_plan_has_a_line_for_today(plans):
    active = {k: {**v, "_generated_at": _started(2)} for k, v in plans.items()}
    text = build_today_detail(active, "UTC")
    for prefix in ("Routine: wake", "Diet, week 1:", "Yoga:"):
        assert prefix in text, (prefix, text)
    assert "Gym" in text


def test_the_diet_is_read_at_the_week_it_is_on(plans):
    active = {"diet": {**plans["diet"], "_generated_at": _started(9)}}
    text = build_today_detail(active, "UTC")
    assert "Diet, week 2:" in text and "w2 breakfast" in text


def test_a_plan_without_a_start_date_reads_week_one(plans):
    assert "Diet, week 1:" in build_today_detail({"diet": plans["diet"]}, "UTC")


def test_nothing_planned_says_nothing():
    assert build_today_detail({}, "UTC") == ""
