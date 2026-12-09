"""
Ayura AI - Plan Generation Routes (Full 4-tier AI pipeline wired)

Orchestration helpers (engine generation, locking, ARQ job runner, enqueue)
live in routes/plan_runner.py; this module holds the FastAPI route handlers.
"""

from datetime import datetime, timedelta, timezone
import uuid
import asyncio
from fastapi import APIRouter, Depends, HTTPException, Body
from pydantic import BaseModel, Field
from typing import Literal, Optional
from motor.motor_asyncio import AsyncIOMotorDatabase
from fastapi import BackgroundTasks

from database.mongodb import get_mongodb
from core.logger import logger
from schemas.user_schema import UserDocument, PlanHistoryDocument
from schemas.plan_schema import PlanGenerationRequest, PlanRatingRequest, PlanResponse
from routes.profile import get_current_user
from services.audit_service import log_plan_generated
from core.quota import consume_plan_quota

from routes.plan_runner import (
    declared_profile,
    _sanitize_prompt_input,
    _check_plan_cache,
    _generate_feature_via_engine,
    _enqueue_plan,
    _plan_guard,
    PREGNANCY_BLOCKED_FEATURES,
    assert_not_pregnancy_blocked,
    assert_not_lab_blocked,
    assert_dosha_known,
)

import json
import re

router = APIRouter()

# A holistic generation runs one engine + enricher per feature, so it costs the
# daily allowance roughly what generating each feature by hand would.
HOLISTIC_QUOTA_COST = 6

# --- Route Handlers (return job_id instantly) ---

@router.post("/yoga")
async def generate_yoga_plan(
    req: dict = Body(default={}),
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb)
):
    from services.yoga_plan_engine import generate_yoga_plan as engine_generate
    from services.yoga_plan_enricher import enrich_yoga_plan

    force_regenerate = req.get("force_regenerate", False)
    prefs_doc = await db.user_preferences.find_one({"user_id": user.id})
    user_profile = await declared_profile(db, user, prefs_doc or {})
    assert_not_lab_blocked(user_profile, "yoga")

    if not prefs_doc or not prefs_doc.get("yoga"):
        raise HTTPException(status_code=422, detail="Complete yoga preferences first")

    # Injuries are asked on the gym form too; either answer reaches this plan.
    from engine.movement_risk import with_declared_injuries
    yoga_prefs = with_declared_injuries("yoga", prefs_doc.get("yoga"), prefs_doc)

    # Inject current Ayurvedic season so engine can apply Ritucharya pose boosts
    from engine.seasonal import get_current_season
    season_info = get_current_season()
    user_profile["current_season"] = season_info.name.lower()

    # 1. Check Cache
    assert_dosha_known(user_profile, "yoga")
    cached_plan, pref_hash = await _check_plan_cache(db, user.id, "yoga", user_profile, yoga_prefs, force_regenerate)
    if cached_plan:
        return cached_plan

    # 2. Generate new plan (per-user lock + global LLM semaphore)
    # Cache miss — this run hits the LLM, so it bills the daily allowance.
    await consume_plan_quota(db, user)
    async with _plan_guard(user.id, "yoga"):
        # None hands the engine its bundled KB, which it filters for pregnancy itself.
        yoga_poses = None
        pranayama_list = None

        # Dynamic protocol fallback: generate LLM mini-protocols for conditions not in the 30-protocol DB
        from services.yoga_plan_engine import _PROTOCOL_MAP as _engine_proto_map
        from services.yoga_plan_engine import yoga_poses as _engine_poses, pranayama_list as _engine_prana
        user_conditions = user_profile.get("medical_history") or []
        unknown_conds = [
            c for c in user_conditions
            if c.lower() not in _engine_proto_map
            and c.lower().replace(" ", "_") not in _engine_proto_map
        ]
        extra_protocols: dict = {}
        if unknown_conds:
            try:
                from services.yoga_condition_fallback import generate_dynamic_protocols
                pose_ids = [p["id"] for p in (yoga_poses or _engine_poses)]
                prana_ids = [p["id"] for p in (pranayama_list or _engine_prana)]
                extra_protocols = await generate_dynamic_protocols(unknown_conds, pose_ids, prana_ids)
            except Exception as _dyn_err:
                from core.logger import logger
                logger.warning(f"Dynamic protocol generation skipped: {_dyn_err}")

        raw_plan = engine_generate(user_profile, yoga_prefs, yoga_poses or None, pranayama_list,
                                   extra_protocols=extra_protocols)
        enriched_plan = await enrich_yoga_plan(raw_plan, user_profile, yoga_prefs)

        plan_id = enriched_plan.get("plan_id")
        model_used = enriched_plan.get("enrichment_model", "services.yoga_plan_engine")

        history = PlanHistoryDocument(
            health_snapshot=_health_snapshot(user_profile),
            _id=plan_id,
            user_id=user.id,
            plan_type="yoga",
            generation_method="agentic" if enriched_plan.get("enriched") else "rule_based",
            model_used=model_used,
            preference_hash=pref_hash,
            plan_data={
                "yoga_plan": enriched_plan,
                "generated_at": datetime.now(timezone.utc).isoformat()
            },
            generated_at=datetime.now(timezone.utc)
        )
        await db.plan_history.insert_one(history.model_dump(by_alias=True))
        await log_plan_generated(
            db=db,
            user_id=user.id,
            plan_id=plan_id,
            plan_type="yoga",
            model_used=model_used,
            is_adaptation=False,
        )

    return enriched_plan


# ── Week-by-week progression ─────────────────────────────────────────────────
# A four-week plan built up front has to guess how week 3 should go before the
# user has practised week 1. Weeks are generated one at a time instead, each
# shaped by what the user reported about the last.

class YogaWeekFeedback(BaseModel):
    """What the user reports after finishing a week.

    Every field is optional: someone who wants to keep practising should never be
    blocked by a form. An empty submission generates the next week on the default
    progression, which is exactly what the old behaviour did for all four weeks.
    """
    difficulty: Optional[Literal["too_easy", "just_right", "too_hard"]] = None
    session_length: Optional[Literal["too_short", "just_right", "too_long"]] = None
    energy_after: Optional[Literal["drained", "neutral", "energised"]] = None
    days_practised: Optional[int] = Field(None, ge=0, le=7)
    dropped_pose_ids: list[str] = Field(default_factory=list, max_length=40)
    note: Optional[str] = Field(None, max_length=500)


class YogaNextWeekRequest(BaseModel):
    plan_id: str
    # The week just completed. Defaults to the latest generated week.
    week: Optional[int] = Field(None, ge=1, le=4)
    feedback: YogaWeekFeedback = Field(default_factory=YogaWeekFeedback)


@router.post("/yoga/next-week")
async def generate_next_yoga_week(
    req: YogaNextWeekRequest,
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """Record feedback on the week just finished and build the next one."""
    from services.yoga_plan_engine import generate_yoga_plan as engine_generate
    from services.yoga_plan_enricher import enrich_yoga_plan

    record = await db.plan_history.find_one({"_id": req.plan_id, "user_id": user.id})
    if not record:
        raise HTTPException(status_code=404, detail="Yoga plan not found")

    plan = (record.get("plan_data") or {}).get("yoga_plan") or {}
    existing_weeks = plan.get("four_week_plan") or []
    if not existing_weeks:
        raise HTTPException(status_code=409, detail="This plan has no weeks to continue from")

    latest_week = max(w.get("week", 0) for w in existing_weeks)
    next_week = latest_week + 1
    if next_week > plan.get("total_weeks", 4):
        raise HTTPException(status_code=409, detail="This plan is already complete")

    reviewed_week = req.week or latest_week

    # Feedback lives with the plan it describes, keyed by week so re-submitting
    # corrects the entry rather than compounding it.
    history = {int(f["week"]): f for f in (plan.get("week_feedback") or []) if f.get("week")}
    history[reviewed_week] = {"week": reviewed_week, **req.feedback.model_dump()}
    feedback_history = [history[w] for w in sorted(history)]

    prefs_doc = await db.user_preferences.find_one({"user_id": user.id})
    if not prefs_doc or not prefs_doc.get("yoga"):
        raise HTTPException(status_code=422, detail="Complete yoga preferences first")
    # Injuries are asked on the gym form too; either answer reaches this plan.
    from engine.movement_risk import with_declared_injuries
    yoga_prefs = with_declared_injuries("yoga", prefs_doc.get("yoga"), prefs_doc)

    user_profile = await declared_profile(db, user)
    assert_not_lab_blocked(user_profile, "yoga")
    from engine.seasonal import get_current_season
    user_profile["current_season"] = get_current_season().name.lower()

    # Poses already used, so the next week reaches for something new where the
    # safe pool allows it.
    recent_pose_ids = {
        p.get("pose_id")
        for w in existing_weeks for d in w.get("days", [])
        if d.get("session")
        for section in ("warmup", "main_sequence", "cooldown")
        for p in (d["session"].get(section) or [])
        if p.get("pose_id")
    }

    await consume_plan_quota(db, user)
    async with _plan_guard(user.id, "yoga"):
        raw_week = engine_generate(
            user_profile, yoga_prefs, None, None,
            weeks=[next_week], feedback_history=feedback_history,
            recent_pose_ids=recent_pose_ids,
        )
        enriched = await enrich_yoga_plan(raw_week, user_profile, yoga_prefs)

    # Append the new week to the stored plan rather than replacing it — the
    # earlier weeks are the user's practice history now, not disposable output.
    merged_weeks = existing_weeks + [w for w in (enriched.get("four_week_plan") or [])
                                     if w.get("week") == next_week]
    merged_weeks.sort(key=lambda w: w.get("week", 0))

    plan["four_week_plan"] = merged_weeks
    plan["week_feedback"] = feedback_history
    plan["weeks_generated"] = [w["week"] for w in merged_weeks]
    plan["next_week"] = next_week + 1 if next_week < plan.get("total_weeks", 4) else None
    plan["progression_adjustment"] = enriched.get("progression_adjustment")
    # Carry forward the narrative the enricher wrote for the new week.
    for key in ("breathing_guidance", "lifestyle_sync", "motivational_note",
                "daily_intention", "age_coaching", "condition_coaching"):
        if enriched.get(key):
            plan[key] = enriched[key]

    await db.plan_history.update_one(
        {"_id": req.plan_id, "user_id": user.id},
        {"$set": {
            "plan_data.yoga_plan": plan,
            "updated_at": datetime.now(timezone.utc),
        }},
    )

    await db.timeline.insert_one({
        "user_id": user.id,
        "event_type": "yoga_week_generated",
        "source": "yoga",
        "details": {
            "week": next_week,
            "reviewed_week": reviewed_week,
            "adjusted": bool(enriched.get("progression_adjustment")),
        },
        "timestamp": datetime.now(timezone.utc),
    })

    return plan


@router.post("/diet")
async def generate_diet_plan(
    req: dict = Body(default={}),
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb)
):
    force_regenerate = req.get("force_regenerate", False)
    prefs_doc = await db.user_preferences.find_one({"user_id": user.id})
    user_profile = await declared_profile(db, user, prefs_doc or {})

    if not prefs_doc or not prefs_doc.get("diet"):
        raise HTTPException(status_code=422, detail="Complete diet preferences first")

    diet_prefs = prefs_doc.get("diet")

    # What the meal log and weigh-ins say about the last plan. Its adaptation (not
    # the raw log) is part of the cache key, through `diet_log`.
    from services.diet_log import diet_history
    history = await diet_history(db, user.id, goal=diet_prefs.get("diet_goal"),
                                 bmi_category=user_profile.get("bmi_category"),
                                 profile=user_profile)
    user_profile["diet_log"] = history["adaptation"]
    from services.diet_training_load import gym_training_days
    user_profile["gym_training_days"] = await gym_training_days(db, user.id)

    # 1. Check Cache
    assert_dosha_known(user_profile, "diet")
    cached_plan, pref_hash = await _check_plan_cache(db, user.id, "diet", user_profile, diet_prefs, force_regenerate)
    if cached_plan:
        return cached_plan

    # 2. Generate new plan (per-user lock + global LLM semaphore)
    # Cache miss — this run hits the LLM, so it bills the daily allowance.
    await consume_plan_quota(db, user)
    async with _plan_guard(user.id, "diet"):
        from services.diet_llm_generator import build_diet_plan

        # Inject season (same as yoga route) so Ritucharya block is populated
        from engine.seasonal import get_current_season
        season_info = get_current_season()
        user_profile["current_season"] = season_info.name.lower()

        # Inject pregnancy flag so LLM brief adds hard constraints
        user_profile["pregnancy_or_nursing"] = user.pregnancy_or_nursing or False

        # LLM primary, rule engine fallback, and the same safety and energy layers
        # on both — see `build_diet_plan`, which exists because this sequence had
        # been copied into the holistic worker and the two had drifted apart.
        enriched_plan = await build_diet_plan(
            user_profile, diet_prefs, None)

        plan_id = enriched_plan.get("plan_id")
        model_used = enriched_plan.get("enrichment_model", "services.diet_plan_engine")

        history = PlanHistoryDocument(
            health_snapshot=_health_snapshot(user_profile),
            _id=plan_id,
            user_id=user.id,
            plan_type="diet",
            generation_method="agentic" if enriched_plan.get("enriched") else "rule_based",
            model_used=model_used,
            preference_hash=pref_hash,
            plan_data={
                "diet_plan": enriched_plan,
                "generated_at": datetime.now(timezone.utc).isoformat()
            },
            generated_at=datetime.now(timezone.utc)
        )
        await db.plan_history.insert_one(history.model_dump(by_alias=True))
        await log_plan_generated(
            db=db,
            user_id=user.id,
            plan_id=plan_id,
            plan_type="diet",
            model_used=model_used,
            is_adaptation=False,
        )

    return enriched_plan


class DietRebuildRequest(BaseModel):
    plan_id: str = Field(..., min_length=1, max_length=120)


@router.post("/diet/rebuild")
async def rebuild_diet_weeks_route(
    req: DietRebuildRequest,
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """Write the weeks after the latest check-in again, around what it reported.

    Only on the patient's request: the check-in proposes, this disposes. The weeks
    already eaten are kept exactly, the plan keeps its id (so its meal logs and
    check-ins still belong to it), and the replaced weeks are kept on the history
    document. Bills one plan generation."""
    from services.diet_checkin import proposal
    from services.diet_llm_generator import rebuild_diet_weeks
    from services.diet_log import diet_history

    doc = await db.plan_history.find_one(
        {"user_id": user.id,
         "$or": [{"_id": req.plan_id}, {"plan_data.diet_plan.plan_id": req.plan_id}]},
        sort=[("generated_at", -1)])
    plan = ((doc or {}).get("plan_data") or {}).get("diet_plan")
    if not plan or not plan.get("diet_weeks"):
        raise HTTPException(status_code=404, detail="Diet plan not found")
    checkin = await db.diet_checkins.find_one(
        {"user_id": user.id, "plan_id": req.plan_id}, sort=[("week", -1)])
    prop = proposal(checkin, {"age": user.age, "bmi_category": user.bmi_category,
                              "pregnancy_or_nursing": bool(user.pregnancy_or_nursing)})
    if not prop.get("rebuild_available"):
        raise HTTPException(status_code=409, detail="Nothing to rebuild from the latest check-in")
    prefs_doc = await db.user_preferences.find_one({"user_id": user.id}) or {}
    diet_prefs = prefs_doc.get("diet")
    if not diet_prefs:
        raise HTTPException(status_code=422, detail="Complete diet preferences first")

    user_profile = await declared_profile(db, user)
    history = await diet_history(db, user.id, goal=diet_prefs.get("diet_goal"),
                                 bmi_category=user_profile.get("bmi_category"),
                                 profile=user_profile)
    user_profile["diet_log"] = history["adaptation"]
    from services.diet_training_load import gym_training_days
    user_profile["gym_training_days"] = await gym_training_days(db, user.id)
    # The hash /diet would compute for this profile now, computed the same way and at
    # the same point, so the next visit serves the rebuilt plan instead of billing a
    # whole new one.
    _, pref_hash = await _check_plan_cache(db, user.id, "diet", user_profile, diet_prefs, False)

    await consume_plan_quota(db, user)
    async with _plan_guard(user.id, "diet"):
        from engine.seasonal import get_current_season
        user_profile["current_season"] = get_current_season().name.lower()
        user_profile["pregnancy_or_nursing"] = user.pregnancy_or_nursing or False
        try:
            rebuilt = await rebuild_diet_weeks(plan, user_profile, diet_prefs, prop["from_week"])
        except Exception as e:  # noqa: BLE001 — the stored plan is untouched
            logger.error(f"diet rebuild failed: {e}")
            raise HTTPException(status_code=502, detail="Could not rebuild the plan — it is unchanged. Please try again.")
        now = datetime.now(timezone.utc)
        rebuilt["rebuilt_from_week"] = prop["from_week"]
        rebuilt["rebuilt_at"] = now.isoformat()
        replaced = [w for w in plan["diet_weeks"] if (w.get("week_number") or 0) >= prop["from_week"]]
        await db.plan_history.update_one(
            {"_id": doc["_id"], "user_id": user.id},
            # The translations stay: they are reused line by line for the weeks kept.
            {"$set": {"plan_data.diet_plan": rebuilt, "preference_hash": pref_hash},
             "$push": {"rebuilds": {"from_week": prop["from_week"], "at": now,
                                    "changes": prop["changes"]},
                       # The weeks as they were, for the Vaidya and for an audit; the
                       # last three rebuilds only, so the document cannot grow unbounded.
                       "superseded_weeks": {"$each": [{"at": now, "weeks": replaced}],
                                            "$slice": -3}}})
        await db.diet_checkins.update_one({"_id": checkin["_id"], "user_id": user.id},
                                          {"$set": {"rebuilt_at": now}})
        await log_plan_generated(db=db, user_id=user.id, plan_id=str(doc["_id"]),
                                 plan_type="diet",
                                 model_used=rebuilt.get("enrichment_model", "diet_rebuild"),
                                 is_adaptation=True)
    return rebuilt


# A swapped meal changes four lines; a rebuilt week several hundred.
_FREE_RETRANSLATE_LINES = 40


class DietTranslateRequest(BaseModel):
    plan_id: str
    lang: str = Field(..., max_length=5)


@router.post("/diet/translate")
async def translate_diet_plan(
    req: DietTranslateRequest,
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """The diet plan's display text in the reader's language, as an overlay.

    The plan itself stays English: it is the version every food-safety gate checked,
    and those gates cannot read other scripts (see `services.diet_translate`). The
    overlay is stored on the history document, beside `plan_data`, keyed by the
    English it was made from, so a regenerated plan is never shown an old one."""
    from services.diet_translate import LANGUAGES, display_strings, reusable, source_hash
    from services.diet_translate import translate_diet_plan as _translate

    if req.lang not in LANGUAGES:
        raise HTTPException(status_code=422, detail="Unsupported language")
    # The diet payload's own `plan_id` names it on both paths; the per-feature
    # endpoint also uses it as the history `_id`, the holistic worker does not.
    doc = await db.plan_history.find_one(
        {"user_id": user.id,
         "$or": [{"_id": req.plan_id}, {"plan_data.diet_plan.plan_id": req.plan_id}]},
        sort=[("generated_at", -1)])
    diet = ((doc or {}).get("plan_data") or {}).get("diet_plan")
    if not diet:
        raise HTTPException(status_code=404, detail="Diet plan not found")
    cached = ((doc.get("translations") or {}).get(req.lang)) or {}
    english = display_strings(diet)
    if cached.get("source_hash") == source_hash(english):
        return cached
    # A billed LLM call, like a generation — unless only a few lines changed since the
    # last translation (a swapped meal), which is translated without a charge.
    new_lines = len(english) - len(reusable(english, cached))
    if new_lines > _FREE_RETRANSLATE_LINES:
        await consume_plan_quota(db, user)
    overlay = await _translate(diet, req.lang, previous=cached)
    if overlay["strings"]:
        await db.plan_history.update_one(
            {"_id": doc["_id"], "user_id": user.id},
            {"$set": {f"translations.{req.lang}": overlay}})
    return overlay


class RoutineTimeEdit(BaseModel):
    slot_id: str | None = None
    time: str | None = Field(None, max_length=5)
    day: str | None = Field(None, pattern="^(monday|tuesday|wednesday|thursday|friday|saturday|sunday)$")
    reset_all: bool = False


@router.post("/routine/starter")
async def starter_routine(
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """The first plan, made straight after the first assessment so the Dashboard does
    not open empty. Only when there is no routine yet; otherwise the existing one is
    returned untouched. Built on the routine form's defaults, which are not saved."""
    existing = await db.plan_history.find_one(
        {"user_id": user.id, "plan_type": "routine"}, {"_id": 1})
    if existing:
        return {"created": False}
    plan = await _build_routine(db, user, starter=True)
    return {"created": True, "plan": plan}


@router.post("/routine")
async def generate_routine_plan(
    req: dict = Body(default={}),
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb)
):
    return await _build_routine(db, user, force_regenerate=req.get("force_regenerate", False))


async def _build_routine(db, user, force_regenerate: bool = False, carry_coaching: bool = False,
                         starter: bool = False):
    """Build (or serve from cache) the routine.

    `carry_coaching` is the path a time edit takes: the engine rebuilds the day
    and the previous plan's coaching is carried over, so moving lunch does not
    bill an LLM call or a plan from the daily quota.
    """
    from services.routine_engine import generate_routine_plan as engine_generate

    prefs_doc = await db.user_preferences.find_one({"user_id": user.id})
    user_profile = await declared_profile(db, user, prefs_doc or {})

    # Routine-specific prefs (Tier C) — fall back to diet prefs for backward compat
    routine_prefs = (prefs_doc or {}).get("routine") or (prefs_doc or {}).get("diet")
    # A starter routine (straight after the first assessment) uses the form's own
    # defaults, which are all neutral ("natural" wake, assessed Agni, no fasting). They
    # are not saved: a partial preferences document reads as the form answered.
    is_starter = starter and not routine_prefs
    if is_starter:
        from schemas.preferences_schema import RoutinePreferences
        routine_prefs = RoutinePreferences().model_dump()
    if not routine_prefs:
        raise HTTPException(status_code=422, detail="Complete daily routine preferences first")

    # The user's own times live beside the form's answers, not inside them: saving
    # the form replaces the whole `routine` document.
    schedule = (prefs_doc or {}).get("routine_schedule") or {}
    routine_prefs = {**routine_prefs,
                     "custom_times": schedule.get("custom_times") or {},
                     "custom_times_by_day": schedule.get("custom_times_by_day") or {},
                     "custom_items": schedule.get("custom_items") or []}
    prefs_to_pass = {"routine": routine_prefs, "diet": (prefs_doc or {}).get("diet") or {}}

    # The latest gym and yoga plans are part of the day unless the form leaves one
    # out. They were opt-in, and the chips started off, so a user with both plans
    # got a routine with neither.
    integrate_gym  = not routine_prefs.get("exclude_gym_plan", False)
    integrate_yoga = not routine_prefs.get("exclude_yoga_plan", False)
    gym_plan_data  = None
    yoga_plan_data = None

    linked: dict = {}
    if integrate_gym:
        gym_hist = await db.plan_history.find_one(
            {"user_id": user.id, "plan_type": "gym"},
            sort=[("generated_at", -1)]
        )
        if gym_hist:
            gym_plan_data = gym_hist.get("plan_data", {}).get("gym_plan") or gym_hist.get("plan_data", {})
            linked["gym_plan"] = str(gym_hist.get("_id"))

    if integrate_yoga:
        yoga_hist = await db.plan_history.find_one(
            {"user_id": user.id, "plan_type": "yoga"},
            sort=[("generated_at", -1)]
        )
        if yoga_hist:
            yoga_plan_data = yoga_hist.get("plan_data", {}).get("yoga_plan") or yoga_hist.get("plan_data", {})
            linked["yoga_plan"] = str(yoga_hist.get("_id"))
            # The yoga form's time of day places the session in the routine.
            linked["yoga_time_of_day"] = ((prefs_doc or {}).get("yoga") or {}).get("time_of_day_preference")

    # Injuries are collected on the gym and yoga forms; the routine's exercise
    # limits read them too.
    from engine.movement_risk import declared_injuries
    injuries, typed_injury = declared_injuries(prefs_doc)
    injuries = injuries + ([typed_injury] if typed_injury else [])
    prefs_to_pass["routine"] = {**routine_prefs, **{k: v for k, v in linked.items() if k == "yoga_time_of_day"},
                                "injuries": injuries}
    # Which gym and yoga plan the routine was built from is part of what it is.
    # Without it a new gym plan left the routine showing the old one's days.
    prefs_to_pass["linked_plans"] = linked

    # The season the plan is built for. This was set AFTER the cache lookup, so the
    # key held the profile's stored season (usually none) and a routine written in
    # Grishma was served unchanged through the monsoon.
    from engine.seasonal import get_current_season
    user_profile["current_season"] = get_current_season().name.lower()

    # 1. Check Cache
    assert_dosha_known(user_profile, "routine")
    cached_plan, pref_hash = await _check_plan_cache(db, user.id, "routine", user_profile, prefs_to_pass, force_regenerate)
    if cached_plan:
        return cached_plan

    # 2. Generate new plan (engine first, then LLM enrichment for coaching rationale)
    # Cache miss — this run hits the LLM, so it bills the daily allowance.
    previous = None
    if carry_coaching:
        prev_doc = await db.plan_history.find_one({"user_id": user.id, "plan_type": "routine"},
                                                  sort=[("generated_at", -1)])
        previous = ((prev_doc or {}).get("plan_data") or {}).get("routine_plan")
    if previous is None:
        await consume_plan_quota(db, user)
    async with _plan_guard(user.id, "routine"):
        raw_plan = engine_generate(
            user_profile,
            prefs_to_pass,
            gym_plan_data=gym_plan_data,
            yoga_plan_data=yoga_plan_data,
        )

        # Which plans the day was built around, and which could not be: a routine
        # with no gym slot reads the same whether gym was left out or never made.
        raw_plan["linked_plans"] = {
            kind: ("excluded" if not wanted else "included" if data else "none")
            for kind, wanted, data in (("gym", integrate_gym, gym_plan_data),
                                       ("yoga", integrate_yoga, yoga_plan_data))
        }

        from services.routine_enricher import carry_routine_enrichment, enrich_routine_plan
        if previous is not None:
            enriched_plan = carry_routine_enrichment(previous, raw_plan, user_profile)
        else:
            enriched_plan = await enrich_routine_plan(raw_plan, user_profile, prefs_to_pass)
        if is_starter and isinstance(enriched_plan, dict):
            # Said on the plan, so the view can offer the form that tailors it.
            enriched_plan["starter"] = True

        plan_id = enriched_plan.get("plan_id")
        model_used = enriched_plan.get("enrichment_model", "services.routine_engine")

        history = PlanHistoryDocument(
            health_snapshot=_health_snapshot(user_profile),
            _id=plan_id,
            user_id=user.id,
            plan_type="routine",
            generation_method="agentic" if enriched_plan.get("enriched") else "rule_based",
            model_used=model_used,
            preference_hash=pref_hash,
            plan_data={
                "routine_plan": enriched_plan,
                "generated_at": datetime.now(timezone.utc).isoformat()
            },
            generated_at=datetime.now(timezone.utc)
        )
        await db.plan_history.insert_one(history.model_dump(by_alias=True))
        await log_plan_generated(
            db=db,
            user_id=user.id,
            plan_id=plan_id,
            plan_type="routine",
            model_used=model_used,
            is_adaptation=False,
        )

    return enriched_plan

class RoutineItemIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=60)
    time: str = Field(..., pattern=r"^\d{1,2}:\d{2}$")
    duration_minutes: int = Field(30, ge=5, le=600)
    category: str = Field("activity", pattern="^(activity|work|exercise|meal|self_care|rest)$")
    days: list[str] = Field(default_factory=list, max_length=7)
    note: str = Field("", max_length=200)


async def _save_routine_items(db, user, change) -> dict:
    """Load the user's own items, apply `change` to the list, save, rebuild."""
    from services.routine_engine import clean_custom_items

    prefs_doc = await db.user_preferences.find_one({"user_id": user.id}) or {}
    if not (prefs_doc.get("routine") or prefs_doc.get("diet")):
        raise HTTPException(status_code=422, detail="Complete daily routine preferences first")
    schedule = dict(prefs_doc.get("routine_schedule") or {})
    items = change(clean_custom_items(schedule.get("custom_items")))
    schedule["custom_items"] = clean_custom_items(items)
    await db.user_preferences.update_one(
        {"user_id": user.id},
        {"$set": {"routine_schedule": schedule, "updated_at": datetime.now(timezone.utc)}},
    )
    return await _build_routine(db, user, carry_coaching=True)


def _item_doc(req: RoutineItemIn, item_id: str) -> dict:
    from services.routine_engine import parse_hhmm
    if parse_hhmm(req.time) is None:
        raise HTTPException(status_code=422, detail="Time must be HH:MM (24-hour)")
    days = [d.lower() for d in req.days]
    if any(d not in ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday") for d in days):
        raise HTTPException(status_code=422, detail="Days must be weekday names")
    return {"id": item_id, **req.model_dump(), "days": days}


@router.post("/routine/items")
async def add_routine_item(
    req: RoutineItemIn,
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """Add something of the user's own to their routine. Returns the rebuilt routine."""
    from services.routine_engine import MAX_ITEMS
    doc = _item_doc(req, f"custom_{uuid.uuid4().hex[:10]}")

    def add(items):
        if len(items) >= MAX_ITEMS:
            raise HTTPException(status_code=422, detail=f"A routine can hold {MAX_ITEMS} of your own items")
        return items + [doc]
    return await _save_routine_items(db, user, add)


@router.put("/routine/items/{item_id}")
async def update_routine_item(
    item_id: str,
    req: RoutineItemIn,
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    doc = _item_doc(req, item_id)

    def update(items):
        if not any(i["id"] == item_id for i in items):
            raise HTTPException(status_code=404, detail="No such item in your routine")
        return [doc if i["id"] == item_id else i for i in items]
    return await _save_routine_items(db, user, update)


@router.delete("/routine/items/{item_id}")
async def delete_routine_item(
    item_id: str,
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    def remove(items):
        if not any(i["id"] == item_id for i in items):
            raise HTTPException(status_code=404, detail="No such item in your routine")
        return [i for i in items if i["id"] != item_id]
    return await _save_routine_items(db, user, remove)


@router.put("/routine/schedule")
async def set_routine_time(
    req: RoutineTimeEdit,
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """Move one slot of the routine, leave it out, or put it back.

    `time` is "HH:MM", "off" to leave the slot out, or null to return it to the
    suggested time. `day` scopes the change to one weekday; without it the change
    applies to every day. `reset_all` clears every change. The day is rebuilt by
    the engine and the routine comes back in the response.
    """
    from services.routine_engine import SKIP, SLOT_IDS, UNSKIPPABLE, clean_custom_times

    prefs_doc = await db.user_preferences.find_one({"user_id": user.id}) or {}
    if not (prefs_doc.get("routine") or prefs_doc.get("diet")):
        raise HTTPException(status_code=422, detail="Complete daily routine preferences first")
    schedule = prefs_doc.get("routine_schedule") or {}
    every = dict(schedule.get("custom_times") or {})
    by_day = {d: dict(v) for d, v in (schedule.get("custom_times_by_day") or {}).items()}

    if req.reset_all:
        every, by_day = {}, {}
    else:
        slot = req.slot_id or ""
        if slot not in SLOT_IDS and not re.fullmatch(r"(morning|evening)_ex_\d", slot):
            raise HTTPException(status_code=422, detail=f"Unknown routine slot: {slot}")
        if req.time == SKIP and slot in UNSKIPPABLE:
            raise HTTPException(status_code=422, detail="Wake, sleep, lunch and dinner can be moved but not left out")
        if req.time is not None and not clean_custom_times({slot: req.time}):
            raise HTTPException(status_code=422, detail="Time must be HH:MM (24-hour) or \"off\"")
        target = by_day.setdefault(req.day, {}) if req.day else every
        if req.time is None:
            target.pop(slot, None)
            if not req.day:
                # Putting a slot back for every day puts it back on each day too.
                for times in by_day.values():
                    times.pop(slot, None)
        else:
            target[slot] = clean_custom_times({slot: req.time})[slot]
        by_day = {d: v for d, v in by_day.items() if v}

    await db.user_preferences.update_one(
        {"user_id": user.id},
        {"$set": {"routine_schedule": {**schedule, "custom_times": every, "custom_times_by_day": by_day},
                  "updated_at": datetime.now(timezone.utc)}},
    )
    return await _build_routine(db, user, carry_coaching=True)


@router.post("/gym")
async def generate_gym_plan(
    req: dict = Body(default={}),
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb)
):
    from services.gym_plan_engine import generate_gym_plan as engine_generate
    from services.gym_plan_enricher import enrich_gym_plan

    force_regenerate = req.get("force_regenerate", False)
    prefs_doc = await db.user_preferences.find_one({"user_id": user.id})
    user_profile = await declared_profile(db, user, prefs_doc or {})
    assert_not_lab_blocked(user_profile, "gym")

    if not prefs_doc or not prefs_doc.get("gym"):
        raise HTTPException(status_code=422, detail="Complete gym preferences first")

    # Injuries are asked on the yoga form too; either answer reaches this plan.
    from engine.movement_risk import with_declared_injuries
    gym_prefs = with_declared_injuries("gym", prefs_doc.get("gym"), prefs_doc)

    # What was actually lifted. Its fingerprint joins the cache key, because a
    # plan whose loads come from the log is stale the moment a set is logged.
    from services.workout_log import gym_history
    history = await gym_history(db, user.id)

    # 1. Check Cache
    assert_dosha_known(user_profile, "gym")
    cached_plan, pref_hash = await _check_plan_cache(
        db, user.id, "gym", user_profile, {**gym_prefs, "_log": history["fingerprint"]},
        force_regenerate)
    if cached_plan:
        return cached_plan

    # 2. Generate new plan (per-user lock + global LLM semaphore)
    # Cache miss — this run hits the LLM, so it bills the daily allowance.
    await consume_plan_quota(db, user)
    async with _plan_guard(user.id, "gym"):
        # None hands the engine its bundled library, which it filters for pregnancy itself.
        gym_exercises = None
        # Rare/uncovered conditions → LLM maps them to KB contraindication
        # categories (validated), giving disease-safety parity with yoga.
        from services.gym_condition_fallback import extra_avoid_tags_for
        _extra_avoid_tags = await extra_avoid_tags_for(user_profile)
        raw_plan = engine_generate(user_profile, gym_prefs, gym_exercises,
                                   extra_avoid_tags=_extra_avoid_tags,
                                   logged_lifts=history["logged_lifts"],
                                   previous_block=history["previous_block"])
        enriched_plan = await enrich_gym_plan(raw_plan, user_profile, gym_prefs)

        plan_id = enriched_plan.get("plan_id")
        model_used = enriched_plan.get("enrichment_model", "services.gym_plan_engine")

        history = PlanHistoryDocument(
            health_snapshot=_health_snapshot(user_profile),
            _id=plan_id,
            user_id=user.id,
            plan_type="gym",
            generation_method="agentic" if enriched_plan.get("enriched") else "rule_based",
            model_used=model_used,
            preference_hash=pref_hash,
            plan_data={
                "gym_plan": enriched_plan,
                "generated_at": datetime.now(timezone.utc).isoformat()
            },
            generated_at=datetime.now(timezone.utc)
        )
        await db.plan_history.insert_one(history.model_dump(by_alias=True))
        await log_plan_generated(
            db=db,
            user_id=user.id,
            plan_id=plan_id,
            plan_type="gym",
            model_used=model_used,
            is_adaptation=False,
        )

    return enriched_plan


async def _triage_unmapped_conditions(user_profile: dict) -> dict:
    """Assess the conditions the KB does not recognise, before any plan is built.

    Returns {} when there is nothing unrecognised — the overwhelmingly common case,
    since all 71 conditions the onboarding checklist offers are mapped. Only the
    free-text box reaches this, so the LLM call is not on the ordinary path.
    """
    from engine.dosha_analyzer import disease_signal
    from services.condition_triage import triage_conditions

    unmapped = [c for c in (user_profile.get("medical_history") or [])
                if disease_signal(c) is None]
    if not unmapped:
        return {}
    return await triage_conditions(unmapped)


@router.post("/panchakarma")
async def generate_panchakarma_plan(
    req: dict = Body(default={}),
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb)
):
    from services.panchakarma_engine import generate_panchakarma_plan as engine_generate
    from services.panchakarma_enricher import enrich_panchakarma_plan

    # Pregnancy gate — contraindicated; matches the holistic/worker paths (403, not a filtered plan)
    assert_not_pregnancy_blocked(user, "panchakarma")

    force_regenerate = req.get("force_regenerate", False)
    prefs_doc = await db.user_preferences.find_one({"user_id": user.id})
    user_profile = await declared_profile(db, user, prefs_doc or {})
    assert_not_lab_blocked(user_profile, "panchakarma")

    if not prefs_doc or not prefs_doc.get("panchakarma"):
        raise HTTPException(status_code=422, detail="Complete panchakarma preferences first")

    from engine.herb_overlap import declared_ayurvedic
    panchakarma_prefs = {**prefs_doc.get("panchakarma"),
                         "current_ayurvedic_medicines": declared_ayurvedic(prefs_doc)}

    # 1. Check Cache
    assert_dosha_known(user_profile, "panchakarma")
    cached_plan, pref_hash = await _check_plan_cache(db, user.id, "panchakarma", user_profile, panchakarma_prefs, force_regenerate)
    if cached_plan:
        return cached_plan

    # 2. Generate new plan (per-user lock + global LLM semaphore)
    # Cache miss — this run hits the LLM, so it bills the daily allowance.
    await consume_plan_quota(db, user)
    async with _plan_guard(user.id, "panchakarma"):
        # Diagnoses outside the engine's vocabulary are assessed before the plan is
        # built, not narrated after it. The enricher's `rare_disease_assessment` can
        # only annotate a finished plan, so it could state that Vamana was
        # contraindicated while the calendar still scheduled it on day four.
        triage = await _triage_unmapped_conditions(user_profile)
        raw_plan = engine_generate(user_profile, panchakarma_prefs, None,
                                   condition_triage=triage)
        enriched_plan = await enrich_panchakarma_plan(raw_plan, user_profile, panchakarma_prefs)

        plan_id = enriched_plan.get("plan_id")
        model_used = enriched_plan.get("enrichment_model", "services.panchakarma_engine")

        history = PlanHistoryDocument(
            health_snapshot=_health_snapshot(user_profile),
            _id=plan_id,
            user_id=user.id,
            plan_type="panchakarma",
            generation_method="agentic" if enriched_plan.get("enriched") else "rule_based",
            model_used=model_used,
            preference_hash=pref_hash,
            plan_data={
                "panchakarma_plan": enriched_plan,
                "generated_at": datetime.now(timezone.utc).isoformat()
            },
            generated_at=datetime.now(timezone.utc)
        )
        await db.plan_history.insert_one(history.model_dump(by_alias=True))
        await log_plan_generated(
            db=db,
            user_id=user.id,
            plan_id=plan_id,
            plan_type="panchakarma",
            model_used=model_used,
            is_adaptation=False,
        )

    return enriched_plan


@router.get("/remedy-symptoms")
async def list_remedy_symptoms(user: UserDocument = Depends(get_current_user)):
    """The symptom vocabulary the remedy engine can actually treat.

    `POST /plans/remedies` matches `symptoms[]` against the KB's `symptom_id`, so
    the picker has to offer these exact ids — the onboarding/check-in vocabularies
    are plain-language and only partly bridged by the engine's alias map. Served
    from the KB so the list can never drift from what the engine will match.
    """
    from services.remedy_engine import _REMEDIES_FALLBACK

    entries = _REMEDIES_FALLBACK
    seen: set[str] = set()
    items = []
    for e in entries:
        sid = e.get("symptom_id")
        if not sid or sid in seen:
            continue
        seen.add(sid)
        items.append({
            "id": sid,
            "display": e.get("symptom_display") or sid.replace("_", " ").title(),
            "category": e.get("symptom_category") or "general",
            "pregnancy_safe": bool(e.get("pregnancy_safe", False)),
        })
    items.sort(key=lambda i: (i["category"], i["display"]))
    return {"items": items}


def _internal_formulations(medicines_plan: dict | None) -> list[dict]:
    """The formulations a medicines plan has the patient take by mouth."""
    mp = (medicines_plan or {})
    mp = mp.get("medicines") if isinstance(mp.get("medicines"), dict) else mp
    return [{"name": m.get("name"), "ingredients": m.get("ingredients") or []}
            for k in ("primary_formulations", "supporting_formulations")
            for m in (mp.get(k) or []) if m.get("application_type") != "external"]


async def _current_medicines_formulations(db, user_id: str, max_age_days: int = 180) -> list[dict]:
    """The latest medicines plan's formulations, from the medicines tab or a
    holistic plan, if it is recent enough to still be followed."""
    since = datetime.now(timezone.utc) - timedelta(days=max_age_days)
    doc = await db.plan_history.find_one(
        {"user_id": user_id, "generated_at": {"$gte": since},
         "$or": [{"plan_type": "medicines"}, {"plan_data.medicines": {"$exists": True}}]},
        sort=[("generated_at", -1)],
    )
    return _internal_formulations((doc or {}).get("plan_data")) if doc else []


@router.post("/remedies")
async def generate_remedies_plan(
    req: dict = Body(default={}),
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb)
):
    from services.remedy_engine import filter_remedies, build_remedy_plan
    from services.remedy_enricher import enrich_remedies_plan
    from engine.herb_overlap import declared_ayurvedic

    # Pregnancy gate — contraindicated; matches the holistic/worker paths
    assert_not_pregnancy_blocked(user, "remedies")

    user_profile = await declared_profile(db, user)

    if "symptoms" not in req:
        raise HTTPException(status_code=422, detail="Request body must contain 'symptoms' list")

    # Remedies don't have a preference_hash cache, but still need lock + semaphore
    # Cache miss — this run hits the LLM, so it bills the daily allowance.
    await consume_plan_quota(db, user)
    # The Remedies page sends severity and duration per symptom. Anything else
    # calling this endpoint — and the stored preferences the holistic path uses —
    # would otherwise fall through to `mild` / `recent` inside `filter_remedies`,
    # silently disabling the gate that turns a severe symptom into a referral.
    prefs_doc = await db.user_preferences.find_one({"user_id": user.id}) or {}
    stored = prefs_doc.get("remedies") or {}
    symptom_input = {
        **req,
        "severity": req.get("severity") or stored.get("symptom_severity") or {},
        "duration": req.get("duration") or stored.get("symptom_duration") or {},
        "preference_taste_smell": req.get("preference_taste_smell")
                                  or stored.get("preference_taste_smell") or [],
        # So a remedy never repeats a herb the patient already takes as a medicine.
        # (Imported here as the medicines endpoint does.)
        "current_ayurvedic_formulations": await _current_medicines_formulations(db, user.id),
        "current_ayurvedic_medicines": declared_ayurvedic(prefs_doc),
    }

    async with _plan_guard(user.id, "remedies"):
        # 1. Engine Filter
        filtered_remedies = filter_remedies(user_profile, symptom_input)

        # 2. Engine Build
        raw_plan = build_remedy_plan(filtered_remedies, user_profile, symptom_input)

        # 3. LLM Enrichment
        enriched_plan = await enrich_remedies_plan(raw_plan, user_profile)

        plan_id = enriched_plan.get("plan_id")
        model_used = enriched_plan.get("enrichment_model", "rule_based")

        history = PlanHistoryDocument(
            health_snapshot=_health_snapshot(user_profile),
            _id=plan_id,
            user_id=user.id,
            plan_type="remedies",
            generation_method="agentic" if enriched_plan.get("enriched") else "rule_based",
            model_used=model_used,
            preference_hash=None,
            plan_data=enriched_plan,
            generated_at=datetime.now(timezone.utc)
        )
        await db.plan_history.insert_one(history.model_dump(by_alias=True))

        await log_plan_generated(
            db=db,
            user_id=user.id,
            plan_id=plan_id,
            plan_type="remedies",
            model_used=model_used,
            is_adaptation=False,
        )

    return enriched_plan


@router.post("/medicines")
async def generate_medicines_plan(
    req: dict = Body(default={}),
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb)
):
    from services.remedy_engine import generate_medicines_plan as engine_generate
    from services.remedy_enricher import enrich_medicines_plan

    # Pregnancy gate — contraindicated; matches the holistic/worker paths
    assert_not_pregnancy_blocked(user, "medicines")

    force_regenerate = req.get("force_regenerate", False)
    prefs_doc = await db.user_preferences.find_one({"user_id": user.id})
    user_profile = await declared_profile(db, user, prefs_doc or {})
    assert_not_lab_blocked(user_profile, "medicines")

    if not prefs_doc or not prefs_doc.get("remedies"):
        raise HTTPException(status_code=422, detail="Complete medicines preferences first")

    # The Ayurvedic medicines already being taken are asked on two forms and
    # checked by two engines; either declaration has to reach this one.
    from engine.herb_overlap import declared_ayurvedic
    medicines_prefs = {**prefs_doc.get("remedies"),
                       "current_ayurvedic_medicines": declared_ayurvedic(prefs_doc)}

    # 1. Check Cache
    assert_dosha_known(user_profile, "medicines")
    cached_plan, pref_hash = await _check_plan_cache(db, user.id, "medicines", user_profile, medicines_prefs, force_regenerate)
    if cached_plan:
        return cached_plan

    # 2. Generate new plan (per-user lock + global LLM semaphore)
    # Cache miss — this run hits the LLM, so it bills the daily allowance.
    await consume_plan_quota(db, user)
    async with _plan_guard(user.id, "medicines"):
        raw_plan = engine_generate(user_profile, medicines_prefs, [], 'clinical_medicine')
        enriched_plan = await enrich_medicines_plan(raw_plan, user_profile, medicines_prefs)

        plan_id = enriched_plan.get("plan_id")
        model_used = enriched_plan.get("enrichment_model", "services.remedy_engine")

        history = PlanHistoryDocument(
            health_snapshot=_health_snapshot(user_profile),
            _id=plan_id,
            user_id=user.id,
            plan_type="medicines",
            generation_method="agentic" if enriched_plan.get("enriched") else "rule_based",
            model_used=model_used,
            preference_hash=pref_hash,
            plan_data={
                "medicines": enriched_plan,
                "generated_at": datetime.now(timezone.utc).isoformat()
            },
            generated_at=datetime.now(timezone.utc)
        )
        await db.plan_history.insert_one(history.model_dump(by_alias=True))
        await log_plan_generated(
            db=db,
            user_id=user.id,
            plan_id=plan_id,
            plan_type="medicines",
            model_used=model_used,
            is_adaptation=False,
        )

    return enriched_plan


@router.post("/generate")
async def generate_holistic_plan(req: PlanGenerationRequest, background_tasks: BackgroundTasks, user: UserDocument = Depends(get_current_user), db: AsyncIOMotorDatabase = Depends(get_mongodb)):
    # A holistic run fans out to every feature engine + enricher, so it bills
    # for the whole fan-out rather than a single generation.
    assert_dosha_known(user, "holistic")
    await consume_plan_quota(db, user, cost=HOLISTIC_QUOTA_COST)
    return await _enqueue_plan("holistic", req, user, db, background_tasks)


@router.post("/stream")
async def stream_holistic_plan(
    req: dict = Body(default={}),
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """Stream holistic plan generation via Server-Sent Events.

    Each feature (gym, yoga, diet, panchakarma, remedies, medicines) streams its
    result as soon as it completes — the client doesn't wait for all 6 to finish.

    SSE event format per feature:
        event: feature
        data: {"feature": "gym", "status": "done", "data": {...}}

    Final event:
        event: complete
        data: {"plan_id": "...", "generated_at": "..."}

    Error event (per feature failure, non-fatal):
        event: feature
        data: {"feature": "yoga", "status": "error", "error": "..."}
    """
    from fastapi.responses import StreamingResponse
    from engine.seasonal import get_current_season
    import asyncio
    import uuid

    if not user.onboarding_complete:
        raise HTTPException(status_code=400, detail="Please complete onboarding first")
    if user.auth_provider == "local" and not user.is_verified:
        raise HTTPException(status_code=403, detail="Please verify your email before generating plans.")

    # Charged up front, before the SSE stream opens — once we start streaming we
    # can no longer return a 429 status to the client.
    assert_dosha_known(user, "holistic")
    await consume_plan_quota(db, user, cost=HOLISTIC_QUOTA_COST)

    season_info = get_current_season()
    # Build the profile from the full user document so every safety/personalisation
    # field (ama_indicator, ojas_level, koshtha, disease_stages, satmya, ...) reaches
    # the engines — the same dict shape the per-feature routes and worker path use.
    user_profile = await declared_profile(db, user)
    user_profile["_user_id"] = user.id
    user_profile["current_season"] = season_info.name.lower()

    # Pregnancy-blocked features (shared source of truth)
    feature_types = [
        ft for ft in ["gym", "yoga", "diet", "panchakarma", "remedies", "medicines"]
        if not (user.pregnancy_or_nursing and ft in PREGNANCY_BLOCKED_FEATURES)
    ]

    async def event_generator():
        results: dict = {}
        queue: asyncio.Queue = asyncio.Queue()

        async def run_feature(ft: str):
            try:
                result = await _generate_feature_via_engine(db, user.id, ft, user_profile)
                await queue.put(("done", ft, result))
            except Exception as exc:
                await queue.put(("error", ft, str(exc)[:300]))

        # Launch all features concurrently. Keep a reference to the task list:
        # asyncio only holds weak references, so an unreferenced task can be
        # garbage-collected mid-flight. (Unused-by-name is intentional.)
        tasks = [asyncio.create_task(run_feature(ft)) for ft in feature_types]  # noqa: F841

        completed = 0
        while completed < len(feature_types):
            status, ft, payload = await queue.get()
            completed += 1
            if status == "done":
                results[ft] = payload
                event_data = json.dumps({"feature": ft, "status": "done", "data": payload}, default=str)
            else:
                event_data = json.dumps({"feature": ft, "status": "error", "error": payload})
            yield f"event: feature\ndata: {event_data}\n\n"

        # Save holistic plan to history
        plan_id = str(uuid.uuid4())
        generated_at = datetime.now(timezone.utc).isoformat()
        try:
            full_plan_data = {
                "user_summary": {"name": user.name, "dominant_dosha": user.dominant_dosha},
                "gym_plan": results.get("gym"),
                "yoga_plan": results.get("yoga"),
                "diet_plan": results.get("diet"),
                "panchakarma_plan": results.get("panchakarma"),
                "home_remedies": results.get("remedies"),
                "medicines": results.get("medicines"),
                "health_risks": [],
                "safety_checks": {"generation_mode": "engine_backed", "stream": True},
                "generated_at": generated_at,
                "generation_method": "agentic",
                "model_used": "engine+enricher",
                "id": plan_id,
            }
            history = PlanHistoryDocument(
                health_snapshot=_health_snapshot(user_profile),
                _id=plan_id, user_id=user.id, plan_type="holistic",
                generation_method="agentic", model_used="engine+enricher",
                plan_data=full_plan_data, generated_at=datetime.now(timezone.utc)
            )
            await db.plan_history.insert_one(history.model_dump(by_alias=True))
        except Exception as exc:
            from core.logger import logger
            logger.error("Stream: failed to save holistic plan: %s", exc)

        complete_data = json.dumps({"plan_id": plan_id, "generated_at": generated_at})
        yield f"event: complete\ndata: {complete_data}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )

@router.get("/job/{job_id}")
async def get_plan_job_status(
    job_id: str,
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """Poll the status of an async plan generation job.

    Returns:
        - status: "pending" | "running" | "done" | "failed"
        - result: full plan data when status == "done" (None otherwise)
        - error:  error message when status == "failed" (None otherwise)
        - plan_id: saved plan history id when status == "done" (None otherwise)
    """
    job = await db.plan_jobs.find_one({"_id": job_id, "user_id": user.id})
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return {
        "job_id": job_id,
        "plan_type": job.get("plan_type"),
        "status": job.get("status"),
        "plan_id": job.get("plan_id"),
        "result": job.get("result"),
        "error": job.get("error"),
        "created_at": job["created_at"].isoformat() if isinstance(job.get("created_at"), datetime) else job.get("created_at"),
        "completed_at": job["completed_at"].isoformat() if isinstance(job.get("completed_at"), datetime) else job.get("completed_at"),
    }


@router.get("/latest", response_model=PlanResponse)
async def get_latest_plan(user: UserDocument = Depends(get_current_user), db: AsyncIOMotorDatabase = Depends(get_mongodb)):
    cursor = db.plan_history.find({"user_id": user.id}).sort("generated_at", -1).limit(1)
    plans = await cursor.to_list(length=1)
    if not plans:
        raise HTTPException(status_code=404, detail="No plans generated yet")
    plan = plans[0]
    plan_data = {**plan["plan_data"], "id": plan["_id"]}
    # Per-feature plans (saved by the synchronous /plans/{feature} endpoints) store
    # only their feature payload under plan_data — they lack the holistic-shaped
    # required fields (user_summary, generation_method). Those live on the history
    # doc itself, so backfill them here; otherwise PlanResponse 500s whenever the
    # newest plan happens to be a per-feature one.
    plan_data.setdefault("user_summary", {})
    plan_data.setdefault("generation_method", plan.get("generation_method", "rule_based"))
    plan_data.setdefault("generated_at", plan.get("generated_at"))
    return PlanResponse(**plan_data)


def _season_context(doc: dict) -> dict | None:
    """The Ritu a plan was built in and the Ritu now.

    A plan's seasonal note is written once, at generation. A yoga plan built on 13
    August still read "Monsoon / Vata season" in Sharad, with nothing to say the
    season had moved on. Plans from before the engine stamped `season` take it from
    the date they were generated, on the same calendar.
    """
    from engine.seasonal import get_current_season

    generated = doc.get("generated_at")
    if isinstance(generated, str):
        try:
            generated = datetime.fromisoformat(generated.replace("Z", "+00:00"))
        except ValueError:
            generated = None
    stamped = (doc.get("plan_data") or {}).get("season")
    if not stamped and not isinstance(generated, datetime):
        return None
    built = str(stamped).lower() if stamped else get_current_season(generated.date()).name.lower()
    now = get_current_season()
    return {"built_for": built, "now": now.name.lower(), "now_english": now.english_name}


@router.get("/week-load")
async def week_load(
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """Days where the current gym plan's strength session and the yoga plan's strong
    session fall together (services/week_load). Empty unless both plans exist."""
    from services.week_load import clashes, latest_pair
    gym, yoga = await latest_pair(db, user.id)
    if not gym or not yoga:
        return {"clashes": [], "easier_days": []}
    return clashes(gym, yoga)


@router.get("/freshness")
async def plan_freshness(
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """For each feature's latest plan: whether the person's health has changed since
    it was made in a way that feature reads, and what (services/plan_freshness)."""
    from services.plan_freshness import (FEATURE_KEYS, LABELS, SEASON_FEATURES, changes,
                                         health_snapshot, season_moved)

    now = health_snapshot(await declared_profile(db, user))
    latest = {}
    for plan_type in FEATURE_KEYS:
        doc = await db.plan_history.find_one(
            {"user_id": user.id, "plan_type": plan_type},
            {"_id": 1, "health_snapshot": 1, "generated_at": 1, "plan_data.season": 1},
            sort=[("generated_at", -1)])
        if doc:
            latest[plan_type] = doc

    def _ts(doc):
        g = doc.get("generated_at") if doc else None
        if isinstance(g, str):
            try:
                g = datetime.fromisoformat(g.replace("Z", "+00:00"))
            except ValueError:
                return None
        if isinstance(g, datetime) and g.tzinfo is None:
            g = g.replace(tzinfo=timezone.utc)
        return g if isinstance(g, datetime) else None

    out = {}
    for plan_type, doc in latest.items():
        moved = list(changes(plan_type, doc.get("health_snapshot"), now) or [])
        season = _season_context(doc) if plan_type in SEASON_FEATURES else None
        if season_moved(season):
            moved.append("season")
        # The routine places the gym and yoga sessions in the day, so a gym or yoga
        # plan made after it is one it has never seen.
        if plan_type == "routine":
            built = _ts(doc)
            if built and any((_ts(latest.get(f)) or built) > built for f in ("gym", "yoga")):
                moved.append("gym_yoga")
        out[plan_type] = {
            "plan_id": doc["_id"],
            "stale": bool(moved),
            "changed": moved,
            "changed_labels": [LABELS[k] for k in moved],
            "season": season if "season" in moved else None,
        }
    return out


@router.get("/history")
async def get_plan_history(
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
    before_id: str | None = None,
    limit: int = 20,
):
    """Return plan history newest-first. Pass `before_id` (a plan _id) for cursor pagination
    instead of skip-based offset, which is O(N) on large collections."""
    limit = min(limit, 100)
    query: dict = {"user_id": user.id}
    if before_id:
        # Fetch the cursor document's timestamp so we can range-scan the index
        anchor = await db.plan_history.find_one({"_id": before_id, "user_id": user.id}, {"generated_at": 1})
        if anchor:
            query["generated_at"] = {"$lt": anchor["generated_at"]}
    cursor = db.plan_history.find(query).sort("generated_at", -1).limit(limit)
    plans = await cursor.to_list(length=limit)
    items = [
        {
            "id": p["_id"],
            "plan_type": p.get("plan_type", "holistic"),
            "generation_method": p.get("generation_method", "rule_based"),
            "model_used": p.get("model_used"),
            "generated_at": p["generated_at"].isoformat() if isinstance(p["generated_at"], datetime) else p["generated_at"],
            "source_plan_id": p.get("plan_data", {}).get("source_plan_id"),
            "adaptation_summary": p.get("plan_data", {}).get("adaptation_summary"),
            "version_diff": p.get("plan_data", {}).get("version_diff"),
            "ratings": p.get("plan_data", {}).get("ratings", {}),
            "plan_data": {**p.get("plan_data", {}), "id": p["_id"],
                          "season_context": _season_context(p)},
        }
        for p in plans
    ]
    return {
        "items": items,
        "next_cursor": items[-1]["id"] if len(items) == limit else None,
    }


@router.post("/{plan_id}/rating")
async def rate_plan(
    plan_id: str,
    req: PlanRatingRequest,
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """Store a user rating for an entire plan or a specific section."""
    plan = await db.plan_history.find_one({"_id": plan_id, "user_id": user.id})
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found")

    ratings = dict(plan.get("plan_data", {}).get("ratings", {}))
    ratings[req.section] = {
        "score": req.score,
        "note": req.note,
        "rated_at": datetime.now(timezone.utc).isoformat(),
    }

    await db.plan_history.update_one(
        {"_id": plan_id},
        {"$set": {"plan_data.ratings": ratings}}
    )
    return {"message": "Rating saved", "ratings": ratings}


@router.get("/seasonal")
async def get_seasonal_guidance(user: UserDocument = Depends(get_current_user),
                                db: AsyncIOMotorDatabase = Depends(get_mongodb)):
    """Feature 8: Ritucharya - Get seasonal Ayurvedic guidance."""
    from services.seasonal_service import build_seasonal_guidance

    from services.seasonal_service import _fallback_recommendations
    from engine.seasonal import get_current_season

    # No dosha yet ("Not sure" at onboarding): the season's own dosha is the one
    # everybody pacifies in it, so the card is built around that, says it is not
    # personal, and carries no risk level, since risk is relative to a constitution
    # we do not know. It used to assume Pitta.
    unknown = not user.dominant_dosha
    if unknown:
        season = get_current_season()
        dosha = (season.dominant_dosha if season.dominant_dosha != "none"
                 else season.accumulating_dosha) or "vata"
    else:
        dosha = user.dominant_dosha
    try:
        # The profile, not just the dosha: this card names specific foods and was
        # blind to the reader's diseases and allergies.
        card = await build_seasonal_guidance(dosha, await declared_profile(db, user))
        if unknown and isinstance(card, dict):
            card = {**card, "dosha_unknown": True, "risk_level": None}
        return card
    except Exception as e:
        logger.error("Failed to generate seasonal guidance, returning static fallback: %s", e)
        season = get_current_season()
        fb = _fallback_recommendations(dosha, season.english_name, season.description)
        return {
            "season": season.name,
            "english_name": season.english_name,
            "focus": fb["focus"],
            "risk_level": "medium",
            "primary_concern": season.dominant_dosha,
            "dominant_dosha": season.dominant_dosha,
            "accumulating_dosha": season.accumulating_dosha,
            "pacifying_dosha": season.pacifying_dosha,
            "description": season.description,
            "dosha_impact": fb["dosha_impact"],
            "recommendations": {
                "diet_adjustments": fb["diet_adjustments"],
                "lifestyle_changes": fb["lifestyle_changes"],
                "avoid": fb["avoid"],
            },
            "weather": None,
            "context_source": {"weather_context": "not_available", "generated_from": "static_fallback"},
        }


@router.get("/meditation")
async def get_guided_meditation(
    mood: str = "anxious",
    duration_minutes: int = 5,
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """Feature 14: Guided Meditation Script Generation."""
    from ai.rag_pipeline import rag_pipeline
    from ai.llm_client import llm_client

    # Unconditionally reaches the LLM, so it bills like any other generation.
    await consume_plan_quota(db, user)

    dosha = user.dominant_dosha or "vata"
    mood = _sanitize_prompt_input(mood, max_len=50)

    # TIER 2: Query RAG
    query = f"meditation script {mood} mood balancing {dosha} dosha"
    docs = await rag_pipeline.query(query, "ayurveda", n_results=2, dosha_filter=dosha)
    context = rag_pipeline.format_context(docs, max_chars=1000)

    # TIER 3: GenAI Response
    prompt = f"""
    You are an Ayurvedic Meditation Guide. Generate a {duration_minutes}-minute meditation script.

    USER DOSHA: {dosha}
    CURRENT MOOD/STATE: {mood}

    AYURVEDIC KNOWLEDGE:
    {context if context else 'Use standard dosha balancing meditation techniques.'}

    Return ONLY valid JSON in this exact format:
    {{
        "title": "Meditation Title",
        "focus": "Brief focus statement",
        "duration_minutes": {duration_minutes},
        "script": [
            {{"time": "0:00 - 1:00", "narration": "...", "breathing_cue": "..."}},
            {{"time": "1:00 - 2:00", "narration": "...", "breathing_cue": "..."}}
        ]
    }}
    """

    try:
        response = await llm_client.generate(prompt=prompt, system_prompt="You are a calming Ayurvedic Meditation Guide.", temperature=0.7, json_mode=True)
        # Strip markdown code fences the LLM sometimes wraps the JSON in
        cleaned = re.sub(r"^```(?:json)?\s*", "", response.strip(), flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
        return json.loads(cleaned)
    except json.JSONDecodeError:
        raise HTTPException(status_code=500, detail="Meditation script could not be parsed. Please try again.")
    except Exception as e:
        logger.error("Failed to generate meditation script: %s", e)
        raise HTTPException(status_code=500, detail="Failed to generate meditation script. Please try again.")


@router.post("/interaction-check")
async def check_interactions(
    herbs: list[str] = Body(..., embed=True),
    medications: list[str] | None = Body(default=None, embed=True),
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """Drug-Herb Interaction Checker.

    `herbs` is the proposed Ayurvedic herb/formulation list. `medications` is
    optional — when omitted the user's stored `current_medications` are used, so
    the standalone "Ask before you take" tool can either rely on the saved profile
    or check against an ad-hoc medication list.
    """
    from engine.condition_filter import condition_filter
    from ai.rag_pipeline import rag_pipeline
    from ai.llm_client import llm_client

    herbs = [_sanitize_prompt_input(h, max_len=100) for h in (herbs or []) if h and h.strip()]
    if medications is None:
        medications = user.current_medications or []
    medications = [_sanitize_prompt_input(m, max_len=100) for m in (medications or []) if m and m.strip()]

    if not herbs:
        return {"status": "safe", "warnings": [], "general_warnings": [],
                "detailed_explanation": "Enter at least one herb or formulation to check."}
    if not medications:
        return {"status": "safe", "warnings": [], "general_warnings": [],
                "detailed_explanation": "No medications to cross-check. Add your current medications (or your saved profile) — and always confirm with your physician before combining."}

    # TIER 1: Deterministic check
    interaction_result = condition_filter.check_drug_herb_interactions(medications, herbs)
    warnings = interaction_result["warnings"]

    if not warnings:
        return {
            "status": "safe",
            "warnings": [],
            "general_warnings": interaction_result.get("general_warnings", []),
            "detailed_explanation": "No known dangerous interactions detected between your medications and these herbs.",
        }

    # Charged here, not at entry: the deterministic "no warnings" answers above
    # return without touching the LLM and shouldn't cost the user anything.
    await consume_plan_quota(db, user)

    # TIER 2: RAG Retrieval (parallel queries — one per warning)
    rag_results = await asyncio.gather(*[
        rag_pipeline.query(
            f"{w['herb']} interaction with {w['medication_category']} medication",
            "remedy", n_results=1
        )
        for w in warnings
    ])
    context = "\n".join(docs[0]["content"] for docs in rag_results if docs)

    # TIER 3: GenAI Response
    prompt = f"""
    You are an Ayurvedic Safety Assistant. Explain the following drug-herb interactions.

    USER MEDICATIONS: {medications}
    PROPOSED HERBS: {herbs}
    DETECTED RISKS: {warnings}

    BACKGROUND REFERENCE (retrieved from a knowledge base for you, the writer; the user
    has not seen it and was not given it): {context}

    Write a clear, professional warning about these interactions.
    Discuss only the herbs and medications listed above. Do not mention any other
    herb, formulation, remedy or condition, and never write as though a remedy was
    suggested to the user: the reference above is background, not their plan.
    State explicitly that they must consult their doctor before proceeding.
    """

    try:
        warning_text = await llm_client.generate(prompt=prompt, system_prompt="You are a medical safety assistant.", temperature=0.3)
    except Exception:
        warning_text = "There are potential interactions between your medications and these herbs. Please consult your doctor immediately."

    return {
        "status": "warning",
        "warnings": warnings,
        "general_warnings": interaction_result.get("general_warnings", []),
        "detailed_explanation": warning_text
    }


_REACTION_PLAN_TYPES = {"gym", "yoga", "diet", "routine", "panchakarma", "remedies", "medicines", "general"}
_REACTION_SEVERITIES = {"mild", "moderate", "severe"}


@router.post("/{plan_type}/report-reaction", status_code=201)
async def report_reaction(
    plan_type: str,
    item: str = Body(..., embed=True),
    reaction: str = Body(..., embed=True),
    severity: str = Body("moderate", embed=True),
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """Adverse-reaction loop: a user reports a reaction/flare to a plan item.

    Records it, writes a Health Timeline event + audit entry, and nudges
    re-assessment so the dashboard can prompt the user to refine their profile.
    """
    if plan_type not in _REACTION_PLAN_TYPES:
        raise HTTPException(status_code=400, detail="Unknown plan type")
    item = _sanitize_prompt_input(item, max_len=200)
    reaction = _sanitize_prompt_input(reaction, max_len=500)
    severity = severity.lower() if severity.lower() in _REACTION_SEVERITIES else "moderate"
    if not item or not reaction:
        raise HTTPException(status_code=422, detail="Both item and reaction are required")

    now = datetime.now(timezone.utc)
    details = {"plan_type": plan_type, "item": item, "reaction": reaction, "severity": severity}

    await db.plan_reactions.insert_one({"_id": str(uuid.uuid4()), "user_id": user.id, **details, "created_at": now})
    try:
        await db.timeline.insert_one({
            "user_id": user.id, "event_type": "reaction_reported",
            "details": details, "source": "user", "timestamp": now,
        })
    except Exception:
        pass
    try:
        from services.audit_service import log_health_event
        await log_health_event(db, user.id, "reaction_reported", details, source="user")
    except Exception:
        pass
    # A severe reaction is a strong signal the plan/profile needs revisiting.
    if severity == "severe":
        await db.users.update_one({"_id": user.id}, {"$set": {"needs_reassessment": True}})

    return {"status": "recorded", "severity": severity,
            "message": "Reaction logged. We've added it to your timeline — please consult a physician if symptoms persist or worsen."}


def _health_snapshot(profile):
    from services.plan_freshness import health_snapshot
    return health_snapshot(profile)
