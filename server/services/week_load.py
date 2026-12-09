"""
Ayura AI — Gym and yoga in the same week.

The gym and yoga plans are built separately, and both are scheduled by weekday. Each
spreads its own hard days sensibly, but nothing compared the two: a Full Body
strength day and the yoga plan's "Strong" session could land on the same Monday,
while Tuesday was a recovery day in one and a strong day in the other was empty.

This reads both plans as they are and names the days where a gym strength session
and a strong yoga session coincide, with the gym's recovery days as the place to
move the yoga to. It changes neither plan: the person decides, and either plan can
be regenerated. Conditioning days are not counted as a clash, and neither is a
gentle or restorative yoga day.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

HARD_YOGA = {"strong", "peak", "vigorous"}
CURRENT_FOR = timedelta(days=42)


def _gym_days(gym: dict) -> list[dict]:
    weeks = (gym or {}).get("four_week_plan") or []
    days = (weeks[0].get("days") if weeks and isinstance(weeks[0], dict) else None) or (gym or {}).get("weekly_schedule") or []
    return [d for d in days if isinstance(d, dict)]


def _yoga_days(yoga: dict) -> list[dict]:
    days = (yoga or {}).get("weekly_schedule") or []
    if not days:
        weeks = (yoga or {}).get("four_week_plan") or []
        days = (weeks[0].get("days") if weeks and isinstance(weeks[0], dict) else None) or []
    return [d for d in days if isinstance(d, dict)]


def clashes(gym: dict, yoga: dict) -> dict:
    """{"clashes": [{day_name, gym_focus, yoga_label}], "easier_days": [day_name]}."""
    gym_by_day = {str(d.get("day_name")): d for d in _gym_days(gym)}
    out, easier = [], []
    for y in _yoga_days(yoga):
        name = str(y.get("day_name"))
        g = gym_by_day.get(name)
        if not g:
            continue
        hard_yoga = str(y.get("intensity") or "").lower() in HARD_YOGA and not y.get("rest")
        strength = str(g.get("type") or "").lower() == "strength" and g.get("main_workout")
        if hard_yoga and strength:
            out.append({"day_name": name, "gym_focus": g.get("focus"),
                         "yoga_label": y.get("intensity_label") or "Strong"})
    for g in _gym_days(gym):
        if str(g.get("type") or "").lower() in ("recovery", "rest"):
            easier.append(str(g.get("day_name")))
    return {"clashes": out, "easier_days": easier}


async def latest_pair(db, user_id: str, now: Optional[datetime] = None) -> tuple[dict, dict]:
    now = now or datetime.now(timezone.utc)
    found = {}
    for kind, key in (("gym", "gym_plan"), ("yoga", "yoga_plan")):
        doc = await db.plan_history.find_one(
            {"user_id": user_id, "plan_type": kind, "generated_at": {"$gte": now - CURRENT_FOR}},
            {"plan_data": 1}, sort=[("generated_at", -1)])
        data = (doc or {}).get("plan_data") or {}
        found[kind] = data.get(key) or data
    return found["gym"], found["yoga"]
