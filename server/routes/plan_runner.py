"""
Ayura AI - Plan generation orchestration helpers.

Extracted from routes/plans.py: the deterministic engine-backed feature
generation, per-user locking, ARQ pool/LLM concurrency guards, the background
job runner, and the shared enqueue handler. The route handlers in routes/plans.py
import from here. worker.py and chat_service.py also depend on this module
(_run_plan_job, _generate_feature_via_engine, PLAN_DATA_KEYS).
"""

from datetime import datetime, timezone
import uuid
import asyncio
import hashlib
import json
import re
from contextlib import asynccontextmanager

from fastapi import HTTPException, BackgroundTasks
from motor.motor_asyncio import AsyncIOMotorDatabase
from arq import create_pool
from arq.connections import RedisSettings

from config import settings
from database.mongodb import get_mongodb
from schemas.user_schema import UserDocument, PlanHistoryDocument
from schemas.plan_schema import PlanGenerationRequest
from schemas.preferences_schema import (
    GymPreferences, YogaPreferences, DietPreferences,
    PanchakarmaPreferences, RemedyPreferences,
)
from services.plan_diff import build_plan_diff
from services.audit_service import log_plan_generated
from services.notification_service import create_and_deliver_notification
from core.cache import cache_manager

# ── Pregnancy Safety Gate (single source of truth) ───────────────────────────
# Features whose deterministic plans are contraindicated during pregnancy/nursing.
# Used by every plan entry point (_enqueue_plan, /stream, the per-feature routes,
# and _generate_feature_via_engine) so the safety posture can never diverge.
PREGNANCY_BLOCKED_FEATURES = frozenset({"panchakarma", "remedies", "medicines"})


def assert_not_pregnancy_blocked(user: UserDocument, plan_type: str) -> None:
    """Raise 403 if the user is pregnant/nursing and the feature is contraindicated."""
    if user.pregnancy_or_nursing and plan_type in PREGNANCY_BLOCKED_FEATURES:
        raise HTTPException(
            status_code=403,
            detail=(
                f"The {plan_type} feature is not available during pregnancy or nursing. "
                "Please consult your healthcare provider for personalised guidance."
            ),
        )


def assert_dosha_known(profile_or_user, plan_type: str) -> None:
    """Raise 409 when there is no dosha to build on. Every engine falls back to Vata
    when the field is empty, so without this a person who answered "Not sure" in
    onboarding and skipped the assessment would get a Vata plan presented as theirs.
    Remedies are matched to symptoms and conditions and do not need one."""
    if plan_type == "remedies":
        return
    dosha = (profile_or_user.get("dominant_dosha") if isinstance(profile_or_user, dict)
             else getattr(profile_or_user, "dominant_dosha", None))
    if not dosha:
        raise HTTPException(
            status_code=409,
            detail=("Take the dosha assessment first: your plans are built on your constitution, "
                    "and we do not have it yet."),
        )


def _sanitize_prompt_input(text: str, max_len: int = 200) -> str:
    """Strip common prompt-injection patterns and cap length."""
    text = re.sub(r'(?i)(system\s*:|assistant\s*:|<<\s*SYS\s*>>|<\|.*?\|>)', '', text)
    text = re.sub(r'(?i)(ignore\s+(all\s+)?previous\s+instructions?|forget\s+(everything|all)|jailbreak|bypass)', '', text)
    return text.strip()[:max_len]

async def _check_plan_cache(db: AsyncIOMotorDatabase, user_id: str, plan_type: str, user_profile: dict, feature_prefs: dict, force_regenerate: bool):
    if force_regenerate:
        return None, None

    # This key is an allowlist, so a newly wired profile field is invisible to it
    # until named here — the plan changes and the cache serves the old one.
    from services.panchakarma_engine import _menstruation_active, _kriya_kala_assessment
    from services.diet_log import fingerprint as _diet_log_fingerprint
    from engine.manas import plan_guna as _plan_guna

    relevant_data = {
        "dosha": user_profile.get("dominant_dosha"),
        "vikriti": user_profile.get("vikriti_dominant"),
        "pregnancy": user_profile.get("pregnancy_or_nursing"),
        # Which stage: the energy and protein additions differ by trimester and
        # between pregnancy and breastfeeding (ICMR-NIN 2020).
        "pregnancy_status": user_profile.get("pregnancy_status"),
        "pregnancy_trimester": user_profile.get("pregnancy_trimester"),
        "allergies": user_profile.get("allergies"),
        "symptoms": user_profile.get("current_symptoms"),
        "injuries": user_profile.get("injuries_or_limitations"),

        # Everything below was being read by an engine and was invisible here, so the
        # plan changed and the cache served the old one. Measured on the diet feature:
        # of eight profile edits that change the generated plan, seven did not bust
        # the key — including **adding diabetes to `medical_history`**, which served a
        # newly diagnosed patient their pre-diagnosis plan, and `activity_level`,
        # which moves the calorie target by up to 1180 kcal.
        #
        # `medical_history` is the single largest input to a plan and belongs first.
        "conditions": sorted(str(c).lower() for c in (user_profile.get("medical_history") or [])),
        "medications": sorted(str(m).lower() for m in (user_profile.get("current_medications") or [])),

        # The body. `weight_kg` is bucketed to 2 kg because it is the one field here
        # that a user changes daily: the energy target moves ~10-15 kcal per kilo,
        # well inside the plan's own +/-10% acceptance band, so keying on the raw
        # value would regenerate every plan on every weigh-in and bill an LLM call
        # for a difference nobody could see. This is the `menstruation_active`
        # principle — key on the state that changes the answer, not the raw reading.
        "age": user_profile.get("age"),
        "gender": user_profile.get("gender"),
        "height_cm": user_profile.get("height_cm"),
        "weight_bucket": (round(float(user_profile["weight_kg"]) / 2) * 2
                          if user_profile.get("weight_kg") else None),
        "activity": user_profile.get("activity_level"),
        "fitness": user_profile.get("fitness_level"),
        "bmi_category": user_profile.get("bmi_category"),

        # The Ayurvedic axes every brief and arc is built from. All coarse enums, so
        # including them costs nothing and omitting them meant a patient whose Agni or
        # Ama changed at check-in kept the plan written for the old reading.
        "agni": user_profile.get("agni_type"),
        "ama": user_profile.get("ama_indicator"),
        "ojas": user_profile.get("ojas_level"),
        "koshtha": user_profile.get("koshtha"),
        "prakriti_secondary": user_profile.get("secondary_dosha"),
        "vikriti_secondary": user_profile.get("vikriti_secondary"),
        "season": user_profile.get("current_season"),
        "goal": user_profile.get("goal"),
        # Both are read by the diet brief and set at check-in. Found by the drift
        # guard rather than by hand, which is the point of having one.
        "stress_level": user_profile.get("stress_level"),
        "sleep_quality": user_profile.get("sleep_quality"),
        # The *effective* gate state, not the raw flag. Menstruation is the one
        # eligibility input that expires, so `menstrual_phase` alone would hold a
        # Shamana plan in cache after the observation went stale, and the raw
        # `menstrual_phase_at` would bust every user's cache on every check-in.
        "menstruation_active": _menstruation_active(user_profile),
        # Kriya Kala changes the rendered advisory and the narrative, so a cached
        # plan must not outlive a stage change. Keyed on the governing stage rather
        # than the raw `disease_stages` dict: the dict carries the duration and
        # trajectory the stage is derived from, so keying on it would bust the cache
        # when a patient re-answers the selects with a pair that maps to the same
        # stage — and adds a condition id to the key for a plan that reads only one.
        "kriya_kala_stage": ((_kriya_kala_assessment(user_profile) or {}).get("governing_stage")),
        # What the meal log changes in the next diet plan — the adaptation's
        # fingerprint, not the log: logging a meal must not bill a regeneration.
        "diet_log": (_diet_log_fingerprint(user_profile["diet_log"])
                     if user_profile.get("diet_log") else None),
        "feature_prefs": feature_prefs,
        # A current gym plan raises the diet's activity level (diet_training_load).
        # Keyed only when there is one, so nobody else's cached diet moves.
        **({"gym_training_days": user_profile["gym_training_days"]}
           if user_profile.get("gym_training_days") else {}),
        # Lab results reach the plan as conditions (in "conditions" above, by band, not
        # raw value) and as narrow flags; an urgent result withholds rather than
        # changes. Keyed only when present: a key that always carried these, empty,
        # would change the hash of every user with no lab results, and every cached
        # plan would bill a regeneration on the next request after the deploy.
        **{k: sorted(user_profile[k]) for k in ("lab_flags", "lab_urgent") if user_profile.get(k)},
        # Manas Prakriti changes yoga and the routine only when Rajas or Tamas leads
        # (engine/manas.py). Keyed only then: a key that always carried it would move
        # the hash of every user whose answers lead nothing, or lead to Sattva, and
        # bill each of them a regeneration for a plan that is the same.
        **({"manas_guna": _plan_guna(user_profile)} if _plan_guna(user_profile) else {}),
    }
    pref_hash = hashlib.sha256(json.dumps(relevant_data, sort_keys=True).encode()).hexdigest()

    latest_plan = await db.plan_history.find_one(
        {"user_id": user_id, "plan_type": plan_type, "preference_hash": pref_hash},
        sort=[("generated_at", -1)]
    )
    if latest_plan:
        return latest_plan.get("plan_data", {}).get(f"{plan_type}_plan", latest_plan.get("plan_data")), pref_hash
    return None, pref_hash

PLAN_DATA_KEYS = {
    "routine": "routine_plan",
    "gym": "gym_plan",
    "yoga": "yoga_plan",
    "diet": "diet_plan",
    "panchakarma": "panchakarma_plan",
    "remedies": "home_remedies",
    "medicines": "medicines",
}

# ─── Per-User Plan Generation Lock ────────────────────────────────────────────

async def _acquire_plan_lock(user_id: str, plan_type: str, ttl: int = 300) -> bool:
    """Try to acquire a Redis lock for plan generation. Returns False if already locked.

    TTL defaults to 5 minutes — long enough for any plan generation to complete.
    Falls back to True (no lock) if Redis is unavailable.
    """
    try:
        if cache_manager.redis_client is None:
            await cache_manager.connect()
        if cache_manager.redis_client:
            lock_key = f"plan_lock:{user_id}:{plan_type}"
            acquired = await cache_manager.redis_client.set(lock_key, "1", nx=True, ex=ttl)
            return bool(acquired)
    except Exception as e:
        from core.logger import logger
        logger.warning(f"Redis plan lock failed ({e}); falling back to no-lock")
    return True  # no Redis → allow (graceful degradation)


async def _release_plan_lock(user_id: str, plan_type: str) -> None:
    """Release the per-user plan generation lock."""
    try:
        if cache_manager.redis_client:
            await cache_manager.redis_client.delete(f"plan_lock:{user_id}:{plan_type}")
    except Exception:
        pass


# ─── ARQ Connection Pool (double-checked locking to prevent race on startup) ──

_arq_pool = None
_arq_pool_lock: asyncio.Lock | None = None


def _get_arq_lock() -> asyncio.Lock:
    global _arq_pool_lock
    if _arq_pool_lock is None:
        _arq_pool_lock = asyncio.Lock()
    return _arq_pool_lock


async def get_arq_pool():
    """Get or create the ARQ Redis connection pool for background jobs."""
    global _arq_pool
    if _arq_pool is not None:
        return _arq_pool
    async with _get_arq_lock():
        if _arq_pool is None:
            _arq_pool = await create_pool(RedisSettings.from_dsn(settings.REDIS_URL or "redis://localhost:6379"))
    return _arq_pool


# ─── LLM Concurrency Guard ────────────────────────────────────────────────────
#
# Individual plan routes call LLM enrichers directly (not via ARQ).
# Without a cap, 50+ simultaneous requests would spawn 50+ concurrent HTTP
# calls to Azure OpenAI — exhausting the per-minute rate limit and causing
# cascading 429 failures for every user.
#
# 12 concurrent calls per worker × 4 workers = 48 total ≈ safe headroom
# under Azure OpenAI standard tier (50 RPM).

_LLM_SEMAPHORE: asyncio.Semaphore | None = None


def _get_llm_semaphore() -> asyncio.Semaphore:
    global _LLM_SEMAPHORE
    if _LLM_SEMAPHORE is None:
        _LLM_SEMAPHORE = asyncio.Semaphore(12)
    return _LLM_SEMAPHORE




@asynccontextmanager
async def _plan_guard(user_id: str, plan_type: str):
    """Per-user lock + global LLM semaphore for individual (non-ARQ) plan routes.

    Prevents:
    - A user double-clicking "Generate" from firing two simultaneous LLM calls
    - The LLM semaphore ensures at most 12 concurrent enrichments per worker
    """
    acquired = await _acquire_plan_lock(user_id, plan_type)
    if not acquired:
        raise HTTPException(
            status_code=409,
            detail=f"A {plan_type} plan is already being generated for your account. Please wait.",
        )
    try:
        async with _get_llm_semaphore():
            yield
    finally:
        await _release_plan_lock(user_id, plan_type)

# ─── Feature Preferences Loader ──────────────────────────────────────────────

async def _load_feature_preferences(db: AsyncIOMotorDatabase, user_id: str, plan_type: str) -> dict:
    """
    Load saved feature-specific preferences for the given plan type.
    Falls back to schema defaults if the user hasn't set preferences yet.
    Returns a flat dict ready to merge into user_profile.
    """
    doc = await db.user_preferences.find_one({"user_id": user_id}) or {}

    # Map plan_type to storage key and schema
    schema_map = {
        "gym": ("gym", GymPreferences),
        "yoga": ("yoga", YogaPreferences),
        "diet": ("diet", DietPreferences),
        "panchakarma": ("panchakarma", PanchakarmaPreferences),
        "remedies": ("remedies", RemedyPreferences),
        "medicines": ("remedies", RemedyPreferences),   # shared
        "holistic": (None, None),
    }

    storage_key, schema_cls = schema_map.get(plan_type, (None, None))
    if storage_key is None or schema_cls is None:
        return {}

    saved = doc.get(storage_key)
    if saved:
        try:
            prefs = schema_cls(**saved)
        except Exception:
            prefs = schema_cls()  # fall back to defaults on invalid data
    else:
        prefs = schema_cls()  # use defaults

    out = prefs.model_dump()
    if storage_key in ("panchakarma", "remedies"):
        # Asked on both forms, checked by both engines: the per-feature routes
        # merge the two the same way, so neither path is blinder than the other.
        from engine.herb_overlap import declared_ayurvedic
        out["current_ayurvedic_medicines"] = declared_ayurvedic(doc)
    if storage_key in ("gym", "yoga"):
        from engine.movement_risk import with_declared_injuries
        out = with_declared_injuries(storage_key, out, doc)
    return out


# ─── Engine-backed feature generation (shared by holistic + agentic paths) ────

async def declared_profile(db: AsyncIOMotorDatabase, user: UserDocument,
                           prefs_doc: dict | None = None) -> dict:
    """The user's profile as every plan path must see it: the stored document plus
    what the preference forms declared about health (`with_gut_condition`) plus what
    their recent lab results imply (`lab_plan_rules`: stricter only, never looser)."""
    from services.diet_brief_builder import with_gut_condition
    from services.lab_plan_rules import lab_profile, merge_into_profile
    if prefs_doc is None:
        prefs_doc = await db.user_preferences.find_one({"user_id": user.id}) or {}
    profile = with_gut_condition(user.model_dump(), prefs_doc)
    try:
        found = await lab_profile(db, user)
    except Exception as exc:  # a lab read must never stop a plan
        from core.logger import logger
        logger.warning("lab findings unavailable for %s: %s", user.id, exc)
        return profile
    return merge_into_profile(profile, found)


def assert_not_lab_blocked(profile: dict, plan_type: str) -> None:
    """Raise 403 while an urgent lab result stands and the feature is one it withholds."""
    from services.lab_plan_rules import lab_block_reason
    reason = lab_block_reason(profile, plan_type)
    if reason:
        raise HTTPException(status_code=403, detail=reason)


async def _generate_feature_via_engine(
    db: AsyncIOMotorDatabase,
    user_id: str,
    plan_type: str,
    user_profile: dict,
) -> dict | list:
    """Generate ONE feature plan through the deterministic engine + LLM enricher.

    Acquires the global LLM semaphore so EVERY caller is rate-capped — the holistic
    worker gather, the single-feature worker, and the /stream fan-out all run their
    enrichment through here and would otherwise issue uncapped concurrent Azure
    calls (the per-feature sync routes get the same cap via _plan_guard). No caller
    of this function holds the semaphore already, so there is no nested acquire.
    """
    async with _get_llm_semaphore():
        return await _generate_feature_via_engine_impl(db, user_id, plan_type, user_profile)


async def _generate_feature_via_engine_impl(
    db: AsyncIOMotorDatabase,
    user_id: str,
    plan_type: str,
    user_profile: dict,
) -> dict | list:
    """Engine + enricher for ONE feature (the same KB-grounded path the per-feature
    endpoints use). Returns the enriched plan (dict, or list for remedies/medicines).
    On failure returns a safe empty value so one feature failing never aborts a
    holistic plan.
    """
    from services.lab_plan_rules import lab_block_reason
    lab_reason = lab_block_reason(user_profile, plan_type)
    if lab_reason:
        return {"error": lab_reason, "blocked": True, "blocked_by": "lab_result"}
    if not user_profile.get("dominant_dosha") and plan_type != "remedies":
        return {"error": "Take the dosha assessment first.", "blocked": True, "blocked_by": "no_dosha"}
    from engine.seasonal import get_current_season
    season_info = get_current_season()
    profile = {**user_profile, "current_season": season_info.name.lower()}
    is_prenatal = bool(profile.get("pregnancy_or_nursing"))
    prefs = await _load_feature_preferences(db, user_id, plan_type)

    try:
        if plan_type == "yoga":
            from services.yoga_plan_engine import generate_yoga_plan, yoga_poses as _ep
            from services.yoga_plan_enricher import enrich_yoga_plan
            base_poses = _ep
            poses = [p for p in base_poses if (not is_prenatal or p.get("pregnancy_safe"))]
            raw = generate_yoga_plan(profile, prefs, poses or None, None)
            return await enrich_yoga_plan(raw, profile, prefs)

        if plan_type == "gym":
            from services.gym_plan_engine import generate_gym_plan
            from services.gym_plan_enricher import enrich_gym_plan
            from services.gym_condition_fallback import extra_avoid_tags_for
            # Both paths read the log, or the holistic plan would quietly go
            # back to bodyweight estimates for someone who has been logging.
            from services.workout_log import gym_history
            history = await gym_history(db, user_id) if db is not None and user_id else {}
            raw = generate_gym_plan(profile, prefs, None,
                                    extra_avoid_tags=await extra_avoid_tags_for(profile),
                                    logged_lifts=history.get("logged_lifts"),
                                    previous_block=history.get("previous_block"))
            return await enrich_gym_plan(raw, profile, prefs)

        if plan_type == "diet":
            # This used to be a second copy of the per-feature route's sequence, and
            # the copies had drifted: the fallback here ran only `apply_ahara_safety`,
            # so a holistic plan skipped the dietary-type check and the condition
            # food floor that the per-feature endpoint applied.
            from services.diet_llm_generator import build_diet_plan
            # Both paths read the meal log, as both gym paths read the workout log.
            from services.diet_log import diet_history
            if db is not None and user_id:
                hist = await diet_history(db, user_id, goal=(prefs or {}).get("diet_goal"),
                                          bmi_category=profile.get("bmi_category"),
                                          profile=profile)
                from services.diet_training_load import gym_training_days
                profile = {**profile, "diet_log": hist["adaptation"],
                           "gym_training_days": await gym_training_days(db, user_id)}
            return await build_diet_plan(profile, prefs, None)

        if plan_type == "panchakarma":
            if is_prenatal:
                return {"error": "Panchakarma is not available during pregnancy or nursing.", "blocked": True}
            from services.panchakarma_engine import generate_panchakarma_plan
            from services.panchakarma_enricher import enrich_panchakarma_plan
            # Same triage the per-feature endpoint runs — the holistic path must not
            # be the one that still hands an unassessed diagnosis a Vamana schedule.
            from routes.plans import _triage_unmapped_conditions
            triage = await _triage_unmapped_conditions(profile)
            raw = generate_panchakarma_plan(profile, prefs, None,
                                            condition_triage=triage)
            return await enrich_panchakarma_plan(raw, profile, prefs)

        if plan_type == "remedies":
            if is_prenatal:
                return []
            symptoms = profile.get("current_symptoms") or []
            if not symptoms:
                return []
            from services.remedy_engine import filter_remedies, build_remedy_plan
            from services.remedy_enricher import enrich_remedies_plan
            # Severity and duration come from the stored preferences here. The
            # per-feature endpoint receives them in the request body, where the
            # Remedies page collects them per symptom; this path had neither, so
            # every symptom defaulted to `mild` / `recent` inside `filter_remedies`
            # and the severity gate — which returns a doctor referral instead of a
            # remedy — could not fire on the holistic plan at all. A user whose
            # recorded symptom was severe was handed a home remedy for it.
            # The holistic run builds the medicines plan beside this one; the engine
            # is deterministic, so the same selection is computed here rather than
            # waited for, and no remedy repeats a herb it gives.
            from services.remedy_engine import generate_medicines_plan as _gen_meds
            from routes.plans import _internal_formulations
            symptom_input = {
                "symptoms": symptoms,
                "severity": (prefs or {}).get("symptom_severity") or {},
                "duration": (prefs or {}).get("symptom_duration") or {},
                "preference_taste_smell": (prefs or {}).get("preference_taste_smell") or [],
                "current_ayurvedic_formulations": _internal_formulations(
                    _gen_meds(profile, prefs or {}, [], "clinical_medicine")),
                "current_ayurvedic_medicines": (prefs or {}).get("current_ayurvedic_medicines") or [],
            }
            filtered = filter_remedies(profile, symptom_input)
            raw = build_remedy_plan(filtered, profile, symptom_input)
            return await enrich_remedies_plan(raw, profile)

        if plan_type == "medicines":
            if is_prenatal:
                return []
            from services.remedy_engine import generate_medicines_plan as _gen_meds
            from services.remedy_enricher import enrich_medicines_plan
            raw = _gen_meds(profile, prefs, [], "clinical_medicine")
            return await enrich_medicines_plan(raw, profile, prefs)

    except Exception as exc:
        from core.logger import logger
        logger.error("Engine generation failed for %s: %s", plan_type, exc)
        return [] if plan_type in ("remedies", "medicines") else {"error": str(exc)[:200]}

    return {"error": f"Unknown plan type: {plan_type}"}


# ─── Background Job Runner ────────────────────────────────────────────────────

async def _run_plan_job(
    ctx: dict,
    job_id: str,
    plan_type: str,
    user_id: str,
    req_mode: str,
    req_feedback: str | None,
    req_previous_plan_id: str | None,
    user_profile: dict,
) -> None:
    """Background worker: runs AI plan generation and writes result to plan_jobs.

    Called via ARQ worker.
    Stores job status (pending → running → done | failed) in plan_jobs collection.
    """
    db = get_mongodb()
    try:
        await db.plan_jobs.update_one(
            {"_id": job_id},
            {"$set": {"status": "running", "started_at": datetime.now(timezone.utc)}}
        )

        rating_prefs = await _get_rating_preferences(db, user_id)
        user_profile["rating_preferences"] = rating_prefs

        PLAN_TIMEOUT = settings.PLAN_TIMEOUT_SECONDS

        if req_mode == "agentic":
            if plan_type == "holistic":
                # Generate every feature through the KB-grounded deterministic engines
                # (same path as the per-feature endpoints) — NOT the un-grounded LLM
                # agents. All six run concurrently.
                feature_types = ["gym", "yoga", "diet", "panchakarma", "remedies", "medicines"]
                results = await asyncio.wait_for(
                    asyncio.gather(*[
                        _generate_feature_via_engine(db, user_id, ft, user_profile)
                        for ft in feature_types
                    ]),
                    timeout=PLAN_TIMEOUT,
                )
                by_type = dict(zip(feature_types, results))

                # Seasonal guidance + daily tip are lightweight LLM/service extras
                seasonal_guidance = None
                try:
                    from services.seasonal_service import build_seasonal_guidance
                    dosha = user_profile.get("vikriti_dominant") or user_profile.get("dominant_dosha") or "vata"
                    seasonal_guidance = await build_seasonal_guidance(dosha, user_profile)
                except Exception:
                    pass

                previous = await _get_plan_record_for_adaptation(db, user_id, req_previous_plan_id) if req_feedback else None
                full_plan_data = {
                    "user_summary": {"name": user_profile.get("name"), "dominant_dosha": user_profile.get("dominant_dosha")},
                    "gym_plan": by_type.get("gym"),
                    "yoga_plan": by_type.get("yoga"),
                    "diet_plan": by_type.get("diet"),
                    "panchakarma_plan": by_type.get("panchakarma"),
                    "home_remedies": by_type.get("remedies"),
                    "medicines": by_type.get("medicines"),
                    "seasonal_guidance": seasonal_guidance,
                    "daily_tip": None,
                    "health_risks": [],
                    "safety_checks": {"generation_mode": "engine_backed"},
                    "generated_at": datetime.now(timezone.utc).isoformat(),
                    "generation_method": req_mode,
                    "model_used": "engine+enricher",
                }
                if req_feedback and previous:
                    full_plan_data["source_plan_id"] = previous["_id"]
                    full_plan_data["version_diff"] = build_plan_diff(previous.get("plan_data"), full_plan_data)
            else:
                # Single feature via the deterministic engine + enricher path.
                enriched = await asyncio.wait_for(
                    _generate_feature_via_engine(db, user_id, plan_type, user_profile),
                    timeout=PLAN_TIMEOUT,
                )
                plan_data_key = PLAN_DATA_KEYS[plan_type]
                full_plan_data = {
                    "user_summary": {"name": user_profile.get("name"), "dominant_dosha": user_profile.get("dominant_dosha")},
                    plan_data_key: enriched,
                    "health_risks": [],
                    "safety_checks": {"generation_mode": "engine_backed"},
                    "generated_at": datetime.now(timezone.utc).isoformat(),
                    "generation_method": req_mode,
                    "model_used": (enriched.get("enrichment_model") if isinstance(enriched, dict) else None) or "engine+enricher",
                }
                if req_feedback:
                    previous = await _get_plan_record_for_adaptation(db, user_id, req_previous_plan_id)
                    if previous:
                        full_plan_data["source_plan_id"] = previous["_id"]
                        full_plan_data["version_diff"] = build_plan_diff(previous.get("plan_data"), full_plan_data)
        else:
            plan_data_key = PLAN_DATA_KEYS.get(plan_type, "gym_plan")
            empty_value = [] if plan_data_key in {"home_remedies", "medicines"} else {}
            full_plan_data = {
                "user_summary": {"name": user_profile.get("name"), "dominant_dosha": user_profile.get("dominant_dosha")},
                plan_data_key: empty_value,
                "health_risks": [], "safety_checks": {"generation_mode": "rule_based"},
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "generation_method": req_mode, "model_used": "rule_based",
            }

        # Persist plan to history
        plan_id = str(uuid.uuid4())
        cache_params = {
            "user_id": user_id, "mode": req_mode, "feedback": req_feedback,
            "goal": user_profile.get("goal"),
            "dominant_dosha": user_profile.get("dominant_dosha"),
            "medical_history": user_profile.get("medical_history"),
        }
        if not req_feedback:
            await cache_manager.set_plan(plan_type, cache_params, full_plan_data)

        history = PlanHistoryDocument(
            health_snapshot=_health_snapshot(user_profile),
            _id=plan_id, user_id=user_id, plan_type=plan_type,
            generation_method=req_mode,
            model_used=full_plan_data.get("model_used"),
            plan_data=full_plan_data,
            generated_at=datetime.now(timezone.utc)
        )
        await db.plan_history.insert_one(history.model_dump(by_alias=True))

        # Audit logging for ALL plans (especially medicines/remedies)
        await log_plan_generated(
            db=db,
            user_id=user_id,
            plan_id=plan_id,
            plan_type=plan_type,
            model_used=full_plan_data.get("model_used"),
            is_adaptation=req_feedback is not None
        )

        # Notify user that their plan is ready
        plan_label = plan_type.replace("_", " ").title()
        notif_title = f"Your {plan_label} Plan is Ready" if not req_feedback else f"{plan_label} Plan Adapted"
        notif_body = (
            f"Your personalised {plan_label} plan has been generated. Open the Dashboard to view it."
            if not req_feedback
            else f"Your {plan_label} plan has been updated based on your feedback. Check the Dashboard."
        )
        try:
            await create_and_deliver_notification(
                db, user_id, notif_title, notif_body,
                notif_type="plan_ready" if not req_feedback else "adaptation",
            )
        except Exception:
            pass  # never block plan generation over a notification failure

        # Mark job done
        full_plan_data["id"] = plan_id
        await db.plan_jobs.update_one(
            {"_id": job_id},
            {"$set": {
                "status": "done",
                "plan_id": plan_id,
                "result": full_plan_data,
                "completed_at": datetime.now(timezone.utc),
            }}
        )
    except Exception as exc:
        from core.logger import logger
        logger.error("Plan job %s failed: %s", job_id, exc)
        await db.plan_jobs.update_one(
            {"_id": job_id},
            {"$set": {
                "status": "failed",
                "error": str(exc)[:500],
                "completed_at": datetime.now(timezone.utc),
            }}
        )
    finally:
        user_id_from_profile = user_profile.get("_user_id", user_id)
        await _release_plan_lock(user_id_from_profile, plan_type)


# ─── Plan generation entry point (async job) ──────────────────────────────────

async def _enqueue_plan(
    plan_type: str,
    req: PlanGenerationRequest,
    user: UserDocument,
    db: AsyncIOMotorDatabase,
    background_tasks: BackgroundTasks
) -> dict:
    """Common handler: validates, loads preferences, checks cache, acquires lock, enqueues background job."""
    if not user.onboarding_complete:
        raise HTTPException(status_code=400, detail="Please complete onboarding first")

    # ── Email Verification Gate ───────────────────────────────────────────────
    if user.auth_provider == "local" and not user.is_verified:
        raise HTTPException(
            status_code=403,
            detail="Please verify your email address before generating plans. Check your inbox for a verification link.",
        )

    # ── Pregnancy Safety Gate ─────────────────────────────────────────────────
    # Block sensitive features BEFORE any LLM call if user is pregnant/nursing
    assert_not_pregnancy_blocked(user, plan_type)
    assert_dosha_known(user, plan_type)

    # ── Load Feature-Specific Preferences ────────────────────────────────────
    feature_prefs = await _load_feature_preferences(db, user.id, plan_type)

    # Extract the per-feature goal (e.g. gym_goal, yoga_goal, diet_goal)
    GOAL_FIELDS = {
        "gym": "gym_goal",
        "yoga": "yoga_goal",
        "diet": "diet_goal",
        "panchakarma": "panchakarma_goal",
    }
    feature_goal_key = GOAL_FIELDS.get(plan_type)
    feature_goal = feature_prefs.get(feature_goal_key) if feature_goal_key else None

    # ── Build User Profile Dict ───────────────────────────────────────────────
    declared = await declared_profile(db, user)
    assert_not_lab_blocked(declared, plan_type)
    user_profile = {
        "_user_id": user.id,
        "name": user.name,
        "gender": user.gender,
        "age": user.age,
        "height_cm": user.height_cm,
        "weight_kg": user.weight_kg,
        "bmi": user.bmi,
        "bmi_category": user.bmi_category,
        "dosha_scores": user.dosha_scores,
        "dominant_dosha": user.dominant_dosha,
        "secondary_dosha": user.secondary_dosha,
        "dosha_confidence": user.dosha_confidence,
        # Vikriti (current imbalance) — primary target for plan correction
        "vikriti_scores": user.vikriti_scores,
        "vikriti_dominant": user.vikriti_dominant,
        "vikriti_secondary": user.vikriti_secondary,
        "dosha_constitution_type": user.dosha_constitution_type,
        "dosha_immediate_focus": user.dosha_immediate_focus,
        "dosha_key_signals": user.dosha_key_signals or [],
        "checkin_count": user.checkin_count or 0,
        "medical_history": declared["medical_history"] or [],
        "lab_conditions": declared.get("lab_conditions") or [],
        "lab_flags": declared.get("lab_flags") or [],
        "lab_urgent": declared.get("lab_urgent") or [],
        "lab_findings": declared.get("lab_findings") or [],
        "manasa_prakriti": user.manasa_prakriti,
        # Hard-exclusion lists — applied deterministically, never passed to LLM alone
        "allergies": user.allergies or [],
        "injuries_or_limitations": user.injuries_or_limitations or [],
        "current_symptoms": user.current_symptoms or [],
        "current_medications": user.current_medications or [],
        "fitness_level": user.fitness_level or "beginner",
        "activity_level": user.activity_level or "moderate",
        # Lifestyle signals
        "stress_level": user.stress_level,
        "digestion_quality": user.digestion_quality,
        "sleep_quality": user.sleep_quality,
        # Safety flags. The status/trimester refine the boolean where the user
        # told us which they are — the yoga engine gates on them, and without
        # them it has to assume third-trimester pregnancy for everyone.
        "pregnancy_or_nursing": user.pregnancy_or_nursing or False,
        "pregnancy_status": user.pregnancy_status,
        "pregnancy_trimester": user.pregnancy_trimester,
        # Classical Ayurvedic fields
        "satmya": user.satmya,
        "disease_stages": user.disease_stages,
        "koshtha": user.koshtha,
        # Shodhana-contraindication signals (panchakarma engine reads these to
        # force Shamana when Ama is high or Ojas is low — must reach every path)
        "ama_indicator": user.ama_indicator,
        "ojas_level": user.ojas_level,
        # Deprecated global goal — kept for cache compatibility
        "goal": user.goal,
        # Per-feature goal (primary driver for this plan type)
        "feature_goal": feature_goal,
        # All feature-specific preferences merged in
        "feature_preferences": feature_prefs,
        "rating_preferences": {},  # loaded inside the background job
    }

    # ── Cache Lookup ──────────────────────────────────────────────────────────
    cache_params = {
        "user_id": user.id,
        "mode": req.mode,
        "feedback": req.feedback,
        # Use per-feature goal for cache key when available, fall back to global
        "goal": feature_goal or user.goal,
        "dominant_dosha": user.dominant_dosha,
        "medical_history": user_profile["medical_history"],
        # Include key preference fields in cache key so changed prefs bust cache
        "feature_prefs_hash": str(sorted(feature_prefs.items())) if feature_prefs else "",
    }

    if not req.feedback:
        cached_plan = await cache_manager.get_plan(plan_type, cache_params)
        if cached_plan:
            cached_plan["generated_at"] = datetime.now(timezone.utc).isoformat()
            plan_id = str(uuid.uuid4())
            history = PlanHistoryDocument(
                health_snapshot=_health_snapshot(user_profile),
                _id=plan_id, user_id=user.id, plan_type=plan_type,
                generation_method=req.mode,
                model_used=cached_plan.get("model_used"),
                plan_data=cached_plan,
                generated_at=datetime.now(timezone.utc)
            )
            await db.plan_history.insert_one(history.model_dump(by_alias=True))
            return {"job_id": None, "status": "done", "plan_id": plan_id, "result": {**cached_plan, "id": plan_id}}

    # ── Acquire Lock ──────────────────────────────────────────────────────────
    acquired = await _acquire_plan_lock(user.id, plan_type)
    if not acquired:
        raise HTTPException(
            status_code=409,
            detail=f"A {plan_type} plan is already being generated for your account. Please wait."
        )

    # ── Create Job Record ─────────────────────────────────────────────────────
    job_id = str(uuid.uuid4())
    await db.plan_jobs.insert_one({
        "_id": job_id,
        "user_id": user.id,
        "plan_type": plan_type,
        "status": "pending",
        "created_at": datetime.now(timezone.utc),
    })

    # ── Schedule Background Generation ────────────────────────────────────────
    # Try ARQ (Redis-backed worker) first; fall back to in-process if Redis is unavailable.
    try:
        pool = await get_arq_pool()
        await pool.enqueue_job(
            "_run_plan_job", job_id, plan_type, user.id, req.mode,
            req.feedback, req.previous_plan_id, user_profile
        )
    except Exception:
        from core.logger import logger
        logger.warning("ARQ enqueue failed — running plan job in-process as fallback")
        background_tasks.add_task(
            _run_plan_job,
            {}, job_id, plan_type, user.id, req.mode, req.feedback,
            req.previous_plan_id, user_profile
        )

    return {"job_id": job_id, "status": "pending", "plan_id": None, "result": None}


async def _get_plan_record_for_adaptation(
    db: AsyncIOMotorDatabase,
    user_id: str,
    previous_plan_id: str | None = None,
) -> dict | None:
    """Load the historical plan used as the source for an adaptation request."""
    if previous_plan_id:
        return await db.plan_history.find_one({"_id": previous_plan_id, "user_id": user_id})
    else:
        cursor = db.plan_history.find({"user_id": user_id}).sort("generated_at", -1).limit(1)
        plans = await cursor.to_list(length=1)
        return plans[0] if plans else None


async def _get_rating_preferences(db: AsyncIOMotorDatabase, user_id: str) -> dict:
    cursor = db.plan_history.find({"user_id": user_id}).sort("generated_at", -1).limit(10)
    plans = await cursor.to_list(length=10)
    liked = []
    disliked = []
    notes = []
    for plan in plans:
        for section, rating in (plan.get("plan_data", {}).get("ratings") or {}).items():
            score = rating.get("score")
            note = rating.get("note")
            if score and score >= 4:
                liked.append(section)
            elif score and score <= 2:
                disliked.append(section)
            if note:
                notes.append({"section": section, "score": score, "note": note})
    return {
        "liked_sections": sorted(set(liked)),
        "disliked_sections": sorted(set(disliked)),
        "recent_notes": notes[:5],
    }


async def _fetch_other_plans(db: AsyncIOMotorDatabase, user_id: str, current_type: str) -> dict:
    """Fetch the most recent plan of each type for cross-agent context.

    Uses a single aggregation (one round-trip) instead of N sequential queries.
    """
    other_types = [t for t in ["gym", "yoga", "diet", "panchakarma", "remedies", "medicines"] if t != current_type]
    pipeline = [
        {"$match": {"user_id": user_id, "plan_type": {"$in": other_types}}},
        {"$sort": {"generated_at": -1}},
        {"$group": {"_id": "$plan_type", "plan_data": {"$first": "$plan_data"}}},
    ]
    context: dict = {}
    async for doc in db.plan_history.aggregate(pipeline):
        context[f"{doc['_id']}_plan"] = doc.get("plan_data", {})
    return context


def _health_snapshot(profile):
    from services.plan_freshness import health_snapshot
    return health_snapshot(profile)
