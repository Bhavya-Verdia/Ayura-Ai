"""
Ayura AI — The gym plan's training days, as the diet's activity level.

The diet's energy target multiplies BMR by `activity_level`, the answer given once at
onboarding. Someone who said "mostly sitting" and then started a five-day gym plan was
fed for a desk job, which is the user most likely to notice: under-fuelled training
stalls, and recovery is where the plan's progress is made.

So a current gym plan raises the activity level to what its training days imply, and
only raises it: a stated "active" is not lowered because the gym plan is two days (the
person may run, walk to work or do manual labour). The plan says when it did this.

Training days map onto the standard multiplier bands (FAO/WHO/UNU 2004 activity
levels, as the calculator's own table uses them): 1-2 days light, 3-4 moderate, 5 or
more active. "Very active" is not reachable from gym days alone, since it describes a
physical job as well as training.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

ORDER = ["sedentary", "light", "moderate", "active", "very_active"]
WORDS = {"sedentary": "mostly sitting", "light": "lightly active", "moderate": "moderately active",
         "active": "active", "very_active": "very active"}

# A block is four weeks; a plan more than six weeks old is not what they are doing now.
CURRENT_FOR = timedelta(days=42)


def implied_level(training_days: int) -> str:
    if training_days >= 5:
        return "active"
    if training_days >= 3:
        return "moderate"
    return "light" if training_days >= 1 else "sedentary"


def effective_activity(stated: Optional[str], training_days: Optional[int]) -> tuple[str, Optional[str]]:
    """(activity level to use, note for the user or None)."""
    stated = (stated or "moderate").lower()
    if stated not in ORDER:
        stated = "moderate"
    if not training_days:
        return stated, None
    implied = implied_level(int(training_days))
    if ORDER.index(implied) <= ORDER.index(stated):
        return stated, None
    article = "an" if WORDS[implied][0] in "aeiou" else "a"
    return implied, (f"Your gym plan trains {training_days} days a week, so this energy target is "
                     f"set for {article} {WORDS[implied]} week rather than the \"{WORDS[stated]}\" "
                     "you chose when you signed up.")


def training_days_in(plan_data: dict) -> Optional[int]:
    """Training days in the first week of a stored gym plan."""
    gym = (plan_data or {}).get("gym_plan") or plan_data or {}
    weeks = gym.get("four_week_plan") or []
    days = (weeks[0].get("days") if weeks and isinstance(weeks[0], dict) else None) or gym.get("weekly_schedule") or []
    n = sum(1 for d in days if isinstance(d, dict)
            and str(d.get("type", "")).lower() != "rest" and d.get("main_workout"))
    return n or None


async def gym_training_days(db, user_id: str, now: Optional[datetime] = None) -> Optional[int]:
    if db is None or not user_id:
        return None
    now = now or datetime.now(timezone.utc)
    try:
        doc = await db.plan_history.find_one(
            {"user_id": user_id, "plan_type": "gym", "generated_at": {"$gte": now - CURRENT_FOR}},
            {"plan_data": 1}, sort=[("generated_at", -1)])
    except Exception:
        return None
    return training_days_in((doc or {}).get("plan_data")) if doc else None
