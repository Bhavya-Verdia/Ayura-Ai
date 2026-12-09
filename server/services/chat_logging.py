"""
Ayura AI — Logging from chat

The chat agent can log today's meal or exercise and read the user's lab results.
Every write goes into the same document, under the same key, that the diet and
gym screens write (`diet_log.log_key`, `workout_log.log_key`), so a meal logged in
chat is the meal the plan shows as eaten, and the next plan reads it the same way.

"Today" is the user's own day in their timezone, counted the way `DietView` counts
it: weeks in sevens from the plan's `generated_at`, the day by real weekday. A plan
past its 28 days has no today, and the tool says so rather than logging into week 4
forever.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from services.diet_log import SLOTS, log_key as meal_log_key
from services.rewards import record_activity
from services.workout_log import log_key as workout_log_key

PLAN_DAYS = 28
MEAL_STATUSES = ("eaten", "partly", "skipped", "swapped")
EFFORTS = ("easy", "right", "hard")
_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def user_now(tz_name: Optional[str], now: Optional[datetime] = None) -> datetime:
    now = now or datetime.now(timezone.utc)
    try:
        return now.astimezone(ZoneInfo(tz_name or "UTC"))
    except Exception:
        return now.astimezone(timezone.utc)


def plan_today(generated_at, tz_name: Optional[str], now: Optional[datetime] = None) -> Optional[dict]:
    """{week, weekday, days} for a plan, or None before it starts / after day 28."""
    if not isinstance(generated_at, datetime):
        return None
    if generated_at.tzinfo is None:
        generated_at = generated_at.replace(tzinfo=timezone.utc)
    local_now = user_now(tz_name, now)
    start = generated_at.astimezone(local_now.tzinfo).date()
    days = (local_now.date() - start).days
    if days < 0 or days >= PLAN_DAYS:
        return None
    return {"week": min(4, days // 7 + 1), "weekday": _WEEKDAYS[local_now.weekday()], "days": days}


async def _latest_plan(db, user_id: str, plan_type: str) -> Optional[dict]:
    return await db.plan_history.find_one(
        {"user_id": user_id, "plan_type": plan_type}, sort=[("generated_at", -1)])


def _section(doc: dict, key: str) -> dict:
    data = (doc or {}).get("plan_data") or {}
    inner = data.get(key)
    return inner if isinstance(inner, dict) else data


def _norm(text: str) -> str:
    """Lower-case words, plurals folded ("squats" is "squat", "presses" is "press")."""
    words = re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split()
    out = []
    for w in words:
        if len(w) > 4 and w.endswith("es") and w[-3] in "sxz":
            w = w[:-2]
        elif len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return " ".join(out)


# ── Meals ────────────────────────────────────────────────────────────────────

async def log_meal_today(db, user, slot: str, status: str, swapped_with: str = "",
                         now: Optional[datetime] = None) -> str:
    slot = (slot or "").strip().lower().replace(" ", "_")
    if slot in ("drink", "special drink"):
        slot = "special_drink"
    if slot not in SLOTS:
        return f"Unknown meal '{slot}'. Use one of: {', '.join(SLOTS)}."
    status = (status or "").strip().lower()
    if status not in MEAL_STATUSES:
        return f"Unknown status '{status}'. Use one of: {', '.join(MEAL_STATUSES)}."

    doc = await _latest_plan(db, user.id, "diet")
    if not doc:
        return "The user has no diet plan, so there is no meal to log."
    plan = _section(doc, "diet_plan")
    plan_id = plan.get("plan_id") or doc.get("_id")
    today = plan_today(doc.get("generated_at"), user.timezone, now)
    if not today:
        return ("Their diet plan's four weeks are over (or it has not started), so today has no "
                "planned meal to log. Suggest they generate their next plan.")
    week = next((w for w in plan.get("diet_weeks") or []
                 if isinstance(w, dict) and w.get("week_number") == today["week"]), None)
    meal = (((week or {}).get("daily_plan") or {}).get(today["weekday"]) or {}).get(slot)
    if not isinstance(meal, dict):
        return f"Their plan has no {slot.replace('_', ' ')} on {today['weekday']} of week {today['week']}."

    key = meal_log_key(user.id, plan_id, today["week"], today["weekday"], slot)
    name = meal.get("meal_name") or meal.get("name") or slot
    record = {
        "_id": key, "user_id": user.id, "plan_id": plan_id,
        "week": today["week"], "day": today["weekday"], "slot": slot, "status": status,
        "meal_name": name,
        "foods": [c.get("food") for c in meal.get("components") or [] if c.get("food")],
        "updated_at": datetime.now(timezone.utc),
        "source": "chat",
    }
    swapped = (swapped_with or "").strip()[:120]
    if status == "swapped" and swapped:
        record["swapped_with"] = swapped
    await db.meal_logs.replace_one({"_id": key, "user_id": user.id}, record, upsert=True)
    await record_activity(db, user.id, user.timezone, "meal")
    said = {"eaten": "eaten", "partly": "partly eaten", "skipped": "skipped",
            "swapped": f"swapped{' for ' + swapped if swapped else ''}"}[status]
    return f"Logged {today['weekday']}'s {slot.replace('_', ' ')} ({name}) as {said}."


# ── Workouts ─────────────────────────────────────────────────────────────────

def _day_exercises(day: dict) -> list[dict]:
    out = []
    for key in ("main_workout", "conditioning", "cardio"):
        block = day.get(key)
        items = block if isinstance(block, list) else (block or {}).get("exercises") if isinstance(block, dict) else []
        out += [e for e in items or [] if isinstance(e, dict) and e.get("exercise_id")]
    return out


def match_exercise(exercises: list[dict], asked: str) -> Optional[dict]:
    """The exercise in today's session the user meant. Exact name first, then the
    one whose name contains every word they used; ambiguous means no match."""
    want = _norm(asked)
    if not want:
        return None
    for e in exercises:
        if _norm(e.get("exercise_name")) == want or e.get("exercise_id") == asked:
            return e
    words = set(want.split())
    hits = [e for e in exercises if words <= set(_norm(e.get("exercise_name")).split())]
    if len(hits) == 1:
        return hits[0]
    hits = [e for e in exercises if want in _norm(e.get("exercise_name"))]
    return hits[0] if len(hits) == 1 else None


async def log_workout_today(db, user, exercise: str, sets: list[dict] | None = None,
                            minutes: float | None = None, effort: str = "",
                            now: Optional[datetime] = None) -> str:
    doc = await _latest_plan(db, user.id, "gym")
    if not doc:
        return "The user has no gym plan, so there is no workout to log."
    plan = _section(doc, "gym_plan")
    plan_id = doc.get("_id")
    today = plan_today(doc.get("generated_at"), user.timezone, now)
    if not today:
        return "Their gym block is over (or has not started). Suggest they start the next block."
    weeks = plan.get("four_week_plan") or []
    week = weeks[today["week"] - 1] if len(weeks) >= today["week"] else None
    day = next((d for d in (week or {}).get("days") or []
                if isinstance(d, dict) and str(d.get("day_name", "")).lower() == today["weekday"].lower()), None)
    if not day:
        return f"{today['weekday']} is not a training day in week {today['week']} of their plan."
    exercises = _day_exercises(day)
    ex = match_exercise(exercises, exercise)
    if not ex:
        names = ", ".join(e.get("exercise_name") for e in exercises[:10])
        return f"Could not tell which exercise '{exercise}' is. Today's session has: {names}. Ask which one."

    clean = []
    for s in (sets or [])[:12]:
        try:
            kg, reps = float(s.get("kg") or 0), int(s.get("reps") or 0)
        except (TypeError, ValueError, AttributeError):
            continue
        if 0 <= kg <= 500 and 0 < reps <= 100:
            clean.append({"kg": round(kg, 2), "reps": reps})
    mins = None
    try:
        mins = round(float(minutes), 1) if minutes else None
    except (TypeError, ValueError):
        mins = None
    if mins is not None and not 0 < mins <= 240:
        mins = None
    if not clean and not mins:
        return "Nothing to log: give the sets (weight in kg and reps, 0 kg for bodyweight) or the minutes."
    effort = (effort or "").strip().lower()

    key = workout_log_key(user.id, plan_id, today["week"], day.get("day"), ex["exercise_id"])
    record = {
        "_id": key, "user_id": user.id, "plan_id": plan_id,
        "week": today["week"], "day": day.get("day"),
        "exercise_id": ex["exercise_id"], "exercise_name": ex.get("exercise_name"),
        "sets": clean, "effort": effort if effort in EFFORTS else None,
        "updated_at": datetime.now(timezone.utc), "source": "chat",
    }
    if mins:
        record["minutes"] = mins
    await db.workout_logs.replace_one({"_id": key, "user_id": user.id}, record, upsert=True)
    await record_activity(db, user.id, user.timezone, "workout")
    what = ", ".join(f"{s['kg']:g} kg x {s['reps']}" if s["kg"] else f"{s['reps']} reps" for s in clean)
    if mins:
        what = (what + ", " if what else "") + f"{mins:g} min"
    return f"Logged {ex.get('exercise_name')} for {today['weekday']} (week {today['week']}): {what}."


# ── Lab results ──────────────────────────────────────────────────────────────

async def lab_summary(db, user) -> str:
    from routes.labs import user_results
    from services.lab_results import latest_by_test
    results = await user_results(db, user)
    if not results:
        return "The user has not recorded any lab results. They can add them (or upload a report) on the Progress page."
    lines = []
    for r in latest_by_test(results):
        line = f"- {r['label']}: {r['value']:g} {r['unit']} on {r['taken_on']} — {r['reading']}"
        if r.get("urgent"):
            line += " [URGENT: tell them to contact a doctor today]"
        lines.append(line)
    return ("Latest result per test, read against published ranges (a reading, not a diagnosis; "
            "never say they have a disease):\n" + "\n".join(lines))
