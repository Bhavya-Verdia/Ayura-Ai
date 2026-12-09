"""
Ayura AI - User Profile Routes
"""

from fastapi import APIRouter, Cookie, Depends, HTTPException, Header, Response, UploadFile, File
from motor.motor_asyncio import AsyncIOMotorDatabase
import os
import uuid as uuid_mod
from datetime import datetime, timezone

from database.mongodb import get_mongodb
from schemas.user_schema import UserDocument
import hashlib
import json as _json

from schemas.user_schema import (
    UserProfileUpdate, UserProfileResponse,
    DoshaAssessmentRequest, VikritiCheckInRequest, PlanFeedbackRequest,
    DoshaValidationRequest,
)
from schemas.auth_schema import ChangePasswordRequest
from services.auth_service import (
    end_other_sessions, get_current_user_id, get_token_claims, hash_password,
    token_predates_password_change, verify_password,
)
from config import settings

router = APIRouter()


async def get_user_id(
    authorization: str | None = Header(default=None),
    access_cookie: str | None = Cookie(default=None, alias=settings.ACCESS_TOKEN_COOKIE),
) -> str:
    """Lightweight auth dependency: decodes JWT and returns user_id without a DB lookup.

    Use this on routes that only need to scope queries by user_id
    (e.g. notifications, reminders, community, progress log, export).
    For routes that need the full user profile, use get_current_user instead.
    """
    token = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization.split(" ", 1)[1]
    elif access_cookie:
        token = access_cookie
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    try:
        return get_current_user_id(token)
    except ValueError as e:
        raise HTTPException(status_code=401, detail=str(e))


async def get_current_user(
    authorization: str | None = Header(default=None),
    access_cookie: str | None = Cookie(default=None, alias=settings.ACCESS_TOKEN_COOKIE),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
) -> UserDocument:
    """Dependency: extract current user from JWT token."""
    token = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization.split(" ", 1)[1]
    elif access_cookie:
        token = access_cookie

    if not token:
        raise HTTPException(status_code=401, detail="Invalid authorization header")
    try:
        claims = get_token_claims(token)
    except ValueError as e:
        raise HTTPException(status_code=401, detail=str(e))

    user_dict = await db.users.find_one({"_id": claims["sub"]})
    if not user_dict:
        raise HTTPException(status_code=404, detail="User not found")
    if token_predates_password_change(claims, user_dict):
        raise HTTPException(status_code=401, detail="Your password was changed. Please sign in again.")

    return UserDocument(**user_dict)


@router.get("/me", response_model=UserProfileResponse)
async def get_profile(user: UserDocument = Depends(get_current_user)):
    """Get the current user's full profile."""
    return user


@router.put("/me", response_model=UserProfileResponse)
async def update_profile(
    update: UserProfileUpdate,
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """Update user profile (onboarding or edit)."""
    update_data = update.model_dump(exclude_unset=True)
    was_onboarded = bool(getattr(user, "onboarding_complete", False))

    # Calculate BMI if height and weight are provided
    height = update_data.get("height_cm", user.height_cm)
    weight = update_data.get("weight_kg", user.weight_kg)
    if height and weight:
        bmi = weight / ((height / 100) ** 2)
        update_data["bmi"] = round(bmi, 1)
        if bmi < 18.5:
            update_data["bmi_category"] = "underweight"
        elif bmi < 25:
            update_data["bmi_category"] = "normal"
        elif bmi < 30:
            update_data["bmi_category"] = "overweight"
        else:
            update_data["bmi_category"] = "obese"

    # Normalize free-text / aliased medical conditions to the canonical vocabulary
    # at the write boundary, so every downstream consumer (condition_filter safety
    # constraints, disease→dosha Vikriti signal, yoga protocol map) receives keys it
    # can match. Onboarding's free-text "other" field ("high blood pressure", "sugar",
    # "gerd") otherwise stores slugs that silently miss their safety constraints.
    if "medical_history" in update_data and update_data["medical_history"]:
        from engine.condition_vocab import normalize_conditions
        update_data["medical_history"] = normalize_conditions(update_data["medical_history"])

    # Determine dominant dosha if scores provided
    if "dosha_scores" in update_data and update_data["dosha_scores"]:
        scores = update_data["dosha_scores"]
        if isinstance(scores, dict):
            dosha_vals = {"vata": scores.get("vata", 0), "pitta": scores.get("pitta", 0), "kapha": scores.get("kapha", 0)}
        else:
            dosha_vals = {"vata": scores.vata, "pitta": scores.pitta, "kapha": scores.kapha}
            update_data["dosha_scores"] = {"vata": scores.vata, "pitta": scores.pitta, "kapha": scores.kapha}
        sorted_doshas = sorted(dosha_vals.items(), key=lambda x: x[1], reverse=True)
        update_data["dominant_dosha"] = sorted_doshas[0][0]
        update_data["secondary_dosha"] = sorted_doshas[1][0]

    # Apply updates
    for key, value in update_data.items():
        setattr(user, key, value)

    # Check if onboarding is complete (all essential fields filled)
    # Does NOT require goal — goals are now per-feature via preferences API
    # The dosha is not required: onboarding offers "Not sure", and someone who picks it
    # goes straight to the assessment. Plans are what need a dosha, and they ask for
    # one (`plan_runner.assert_dosha_known`) rather than silently assuming Vata.
    if all([user.gender, user.age, user.height_cm, user.weight_kg]):
        user.onboarding_complete = True

    user.updated_at = datetime.now(timezone.utc)

    update_dict = {}
    for key in update_data.keys():
        update_dict[key] = getattr(user, key)

    update_dict["updated_at"] = user.updated_at
    if getattr(user, "onboarding_complete", False):
        update_dict["onboarding_complete"] = True

    await db.users.update_one(
        {"_id": user.id},
        {"$set": update_dict}
    )

    # ── Retention seed: first-ever onboarding completion gets one gentle
    # default morning reminder (the reminder engine already delivers in-app +
    # email + push). Only when the device timezone is known — a 07:00 UTC
    # default would fire mid-day for most of the world — and only if the user
    # has no reminders, so it never duplicates or overrides their own setup.
    # It's a normal reminder: visible, toggleable, deletable in /reminders.
    if not was_onboarded and user.onboarding_complete:
        tz = update_data.get("timezone") or getattr(user, "timezone", None)
        if tz and await db.reminders.count_documents({"user_id": user.id}) == 0:
            import uuid as _uuid
            await db.reminders.insert_one({
                "_id": str(_uuid.uuid4()),
                "user_id": user.id,
                "title": "Start your morning routine",
                "time": "07:00",
                "days": [],  # every day
                "reminder_type": "general",
                "is_active": True,
                "timezone": tz,
                "description": "A gentle daily nudge from Ayura — tune or turn this off in Reminders.",
                "created_at": datetime.now(timezone.utc),
            })

    return user





async def store_avatar(db, user_id: str, name: str, content_type: str, data: bytes) -> None:
    from bson import Binary
    await db.avatars.replace_one({"_id": name}, {
        "_id": name, "user_id": user_id, "content_type": content_type,
        "data": Binary(data), "created_at": datetime.now(timezone.utc),
    }, upsert=True)


async def delete_avatar(db, user_id: str, name: str) -> None:
    """Remove an earlier avatar, from Mongo and from the legacy disk store."""
    await db.avatars.delete_one({"_id": name, "user_id": user_id})
    path = os.path.join(settings.UPLOADS_DIR, os.path.basename(name))
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


@router.post("/avatar")
async def upload_avatar(
    file: UploadFile = File(...),
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """Upload a profile avatar image. Saves to disk and stores URL (not Base64)."""
    allowed = {".jpg", ".jpeg", ".png", ".webp"}
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in allowed:
        raise HTTPException(status_code=400, detail=f"File type {ext} not allowed. Use: {allowed}")

    MAX_AVATAR_BYTES = 5 * 1024 * 1024  # 5 MB
    file_bytes = await file.read()
    if len(file_bytes) > MAX_AVATAR_BYTES:
        raise HTTPException(status_code=400, detail=f"File too large. Max {MAX_AVATAR_BYTES // (1024*1024)}MB.")

    # Magic-byte MIME verification — extension alone is spoofable
    _MAGIC = [
        (b'\xff\xd8\xff', 'image/jpeg'),
        (b'\x89PNG\r\n\x1a\n', 'image/png'),
    ]
    header = file_bytes[:12]
    detected = None
    for magic, mime in _MAGIC:
        if header.startswith(magic):
            detected = mime
            break
    if detected is None and header[:4] == b'RIFF' and header[8:12] == b'WEBP':
        detected = 'image/webp'
    if detected is None:
        raise HTTPException(status_code=400, detail="File content is not a valid image (JPEG, PNG, or WebP).")

    # Upload logic (S3/R2 or local fallback)
    filename = f"{user.id}_{uuid_mod.uuid4().hex[:8]}{ext}"

    if settings.S3_BUCKET_NAME and settings.AWS_ACCESS_KEY_ID:
        import boto3
        import io
        from botocore.exceptions import ClientError

        s3_client = boto3.client(
            "s3",
            aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
            aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
            region_name=settings.S3_REGION_NAME,
            endpoint_url=settings.S3_ENDPOINT_URL,
        )

        # Delete old avatar from S3 if it exists and is an S3 URL
        if user.avatar_url and settings.S3_BUCKET_NAME in user.avatar_url:
            try:
                old_key = user.avatar_url.split("/")[-1]
                s3_client.delete_object(Bucket=settings.S3_BUCKET_NAME, Key=f"avatars/{old_key}")
            except Exception:
                pass # Non-fatal

        # Upload new avatar
        object_key = f"avatars/{filename}"
        try:
            s3_client.upload_fileobj(
                io.BytesIO(file_bytes),
                settings.S3_BUCKET_NAME,
                object_key,
                ExtraArgs={"ContentType": file.content_type or "image/jpeg"}
            )

            # Construct public URL (assuming public-read or CDN is configured)
            # For R2/S3, typically it's https://<bucket>.s3.<region>.amazonaws.com/<key>
            # Or if custom domain: https://assets.yourdomain.com/<key>
            # Here we'll return a generic S3 url if endpoint is not set, else construct from endpoint
            if settings.S3_ENDPOINT_URL:
                avatar_url = f"{settings.S3_ENDPOINT_URL.rstrip('/')}/{settings.S3_BUCKET_NAME}/{object_key}"
            else:
                region = settings.S3_REGION_NAME or "us-east-1"
                avatar_url = f"https://{settings.S3_BUCKET_NAME}.s3.{region}.amazonaws.com/{object_key}"
        except ClientError:
            raise HTTPException(status_code=500, detail="Failed to upload image to cloud storage")

    else:
        # Stored in MongoDB, not on the server's disk. The disk copy was the one piece
        # of user data on the VM, and when the droplet was destroyed (2026-09-06) every
        # avatar went with it while Atlas kept everything else. Served at the same
        # /uploads/<name> path, so stored URLs and nginx are unchanged.
        await store_avatar(db, user.id, filename, detected, file_bytes)
        if user.avatar_url and user.avatar_url.startswith("/uploads/"):
            await delete_avatar(db, user.id, os.path.basename(user.avatar_url))
        avatar_url = f"/uploads/{filename}"

    user.updated_at = datetime.now(timezone.utc)
    await db.users.update_one(
        {"_id": user.id},
        {"$set": {"avatar_url": avatar_url, "updated_at": user.updated_at}}
    )

    return {"avatar_url": avatar_url, "message": "Avatar uploaded successfully"}


@router.patch("/password")
async def change_password(
    req: ChangePasswordRequest,
    response: Response,
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """Change password for local auth users."""
    if user.auth_provider != "local":
        raise HTTPException(status_code=400, detail="Password change not available for Google OAuth accounts.")

    if not user.password_hash or not verify_password(req.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")

    user.password_hash = hash_password(req.new_password)
    user.updated_at = datetime.now(timezone.utc)

    await db.users.update_one(
        {"_id": user.id},
        {"$set": {"password_hash": user.password_hash, "updated_at": user.updated_at}}
    )

    # Every other session ends; this device gets fresh tokens so the person
    # changing their password is not signed out by doing it.
    from routes.auth import _set_auth_cookies, _store_refresh_token
    from services.auth_service import create_access_token, create_refresh_token
    await end_other_sessions(db, user.id)
    access = create_access_token(user.id, user.email, name=user.name or "", is_admin=user.is_admin,
                                 onboarding_complete=user.onboarding_complete)
    refresh = create_refresh_token(user.id)
    await _store_refresh_token(db, refresh)
    _set_auth_cookies(response, access, refresh)

    return {"message": "Password changed successfully. Other devices have been signed out."}


def _compute_manasa_prakriti(manasa_traits: dict) -> dict:
    """Score Satva/Rajas/Tamas from the Manasa Prakriti quiz answers (10 since 2026-12, 5 before)."""
    counts = {'satva': 0, 'rajas': 0, 'tamas': 0}
    for v in manasa_traits.values():
        if v in counts:
            counts[v] += 1
    total = sum(counts.values()) or 1
    satva_pct = round(counts['satva'] / total * 100)
    rajas_pct = round(counts['rajas'] / total * 100)
    tamas_pct = round(counts['tamas'] / total * 100)
    # ensure sum = 100
    diff = 100 - (satva_pct + rajas_pct + tamas_pct)
    if diff:
        satva_pct += diff
    dominant = max(counts, key=lambda k: counts[k])
    label = {'satva': 'Sattvika', 'rajas': 'Rajasika', 'tamas': 'Tamasika'}[dominant]
    description = {
        'satva': 'Your mind naturally inclines toward clarity, wisdom, and equanimity — the ideal state for healing.',
        'rajas': 'Your mind is active, goal-oriented, and passionate — channel this energy purposefully for best results.',
        'tamas': 'Your mind tends toward heaviness and inertia — the plan includes grounding practices to gently elevate Satva.',
    }[dominant]
    return {
        'satva': satva_pct,
        'rajas': rajas_pct,
        'tamas': tamas_pct,
        'dominant_guna': dominant,
        'label': label,
        'description': description,
    }


@router.post("/dosha-assessment", response_model=UserProfileResponse)
async def submit_dosha_assessment(
    req: DoshaAssessmentRequest,
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """LLM-powered Prakriti + Vikriti assessment from physical traits + current symptoms."""
    from engine.dosha_analyzer import assess_dosha_with_llm, DOSHA_SCORING_VERSION
    from engine.condition_vocab import normalize_conditions
    from core.cache import cache_manager

    # The quiz can send an edited condition list (prefilled from the profile). When
    # present, it becomes the source of truth and is persisted back to the profile.
    if req.medical_history is not None:
        user.medical_history = normalize_conditions(req.medical_history)

    user_profile_ctx = {
        "age": user.age,
        "gender": user.gender,
        "stress_level": user.stress_level,
        "sleep_quality": user.sleep_quality,
        "digestion_quality": user.digestion_quality,
        "medical_history": user.medical_history,
        "fitness_level": user.fitness_level,
    }

    _cache_input = {
        "traits": req.physical_traits.model_dump(),
        "symptoms": sorted(req.current_symptoms),
        "age": user.age,
        "gender": user.gender,
        "stress": user.stress_level,
        "sleep": user.sleep_quality,
        "digestion": user.digestion_quality,
        # Conditions change the Vikriti (and the LLM classification) — must bust cache.
        "medical_history": sorted(user.medical_history or []),
    }
    _cache_key = "dosha_assess:" + hashlib.sha256(
        _json.dumps(_cache_input, sort_keys=True).encode()
    ).hexdigest()
    _CACHE_TTL = 60 * 60 * 24  # 24 hours

    result = None
    if cache_manager.redis_client:
        try:
            _cached = await cache_manager.redis_client.get(_cache_key)
            if _cached:
                result = _json.loads(_cached)
        except Exception:
            pass

    if result is None:
        result = await assess_dosha_with_llm(
            req.physical_traits.model_dump(),
            req.current_symptoms,
            user_profile=user_profile_ctx,
        )
        if cache_manager.redis_client:
            try:
                await cache_manager.redis_client.setex(_cache_key, _CACHE_TTL, _json.dumps(result))
            except Exception:
                pass

    from engine.dosha_analyzer import _vikriti_secondary as _vs_da
    now = datetime.now(timezone.utc)

    vikriti_only_update = {
        "vikriti_scores": result["vikriti"],
        "vikriti_dominant": result["vikriti_dominant"],
        "vikriti_secondary": _vs_da(result["vikriti"]),
        "dosha_immediate_focus": result["immediate_focus"],
        "dosha_key_signals": result["key_signals"],
        "dosha_contradictions": result.get("contradictions", []),
        "dosha_unmapped_conditions": result.get("unmapped_conditions", []),
        "ama_indicator": result.get("ama_indicator", "none"),
        "agni_type": result.get("agni_type"),
        "ojas_score": (result.get("ojas") or {}).get("score"),
        "ojas_level": (result.get("ojas") or {}).get("level"),
        "dosha_assessed_at": now,
        # Keep the answers, not just the verdict. The v1 ceiling bug could not be
        # backfilled for existing users because only the scores were stored, so a
        # corrected scorer had nothing to re-run. Written on every assessment,
        # including locked ones, so the record matches what was last answered.
        "dosha_raw_answers": {
            "physical_traits": req.physical_traits.model_dump(),
            "current_symptoms": list(req.current_symptoms or []),
            "manasa_traits": req.manasa_traits or None,
            "medical_history": list(user.medical_history or []),
            "answered_at": now,
            "scoring_version": DOSHA_SCORING_VERSION,
        },
        "updated_at": now,
    }
    # Persist edited conditions when the quiz sent an override.
    if req.medical_history is not None:
        vikriti_only_update["medical_history"] = user.medical_history

    manasa_prakriti_scores = (
        _compute_manasa_prakriti(req.manasa_traits)
        if req.manasa_traits
        else None
    )

    # Prakriti is lifelong per Charaka, so it locks after the first assessment and
    # a retake refreshes Vikriti only. The one exception is a stored result that
    # predates the current scorer: those numbers came from an algorithm we've since
    # corrected, and since the raw answers weren't kept before v2 there is no way
    # to repair them except to let this retake recompute. Without this the lock
    # would make a scoring bug permanent for everyone who took the quiz first.
    _stored_version = user.dosha_scoring_version or 1
    _recompute_stale = _stored_version < DOSHA_SCORING_VERSION

    # One full retake per account, for someone who rushed the first assessment: the
    # lock exists because Prakriti does not change, not because a careless first set
    # of answers should be permanent.
    _full_retake = bool(req.full_retake and user.prakriti_locked and not _recompute_stale
                        and not user.prakriti_full_retake_used)

    if user.prakriti_locked and not _recompute_stale and not _full_retake:
        update_fields = vikriti_only_update
        if manasa_prakriti_scores:
            update_fields["manasa_prakriti"] = manasa_prakriti_scores
    else:
        update_fields = {
            **vikriti_only_update,
            "dosha_scores": result["prakriti"],
            "dominant_dosha": result["prakriti_dominant"],
            "secondary_dosha": result["prakriti_secondary"],
            "dosha_confidence": result["confidence_score"],
            "dosha_constitution_type": result["constitution_type"],
            "dosha_explanation": result["explanation"],
            "primary_gunas": result.get("primary_gunas", []),
            "manas_prakriti": result.get("manas_prakriti"),
            "prakriti_classical_type": result.get("prakriti_classical_type"),
            "prakriti_classical_name": result.get("prakriti_classical_name"),
            "prakriti_locked": True,
            "dosha_scoring_version": DOSHA_SCORING_VERSION,
        }
        if _full_retake:
            update_fields["prakriti_full_retake_used"] = True
        if manasa_prakriti_scores:
            update_fields["manasa_prakriti"] = manasa_prakriti_scores

    for key, value in update_fields.items():
        setattr(user, key, value)

    if all([user.gender, user.age, user.height_cm, user.weight_kg]):
        update_fields["onboarding_complete"] = True
        user.onboarding_complete = True

    await db.users.update_one({"_id": user.id}, {"$set": update_fields})
    return user


@router.post("/vikriti-checkin", response_model=UserProfileResponse)
async def vikriti_checkin(
    req: VikritiCheckInRequest,
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """Weekly Vikriti update — adaptive blending, Prakriti anchoring, seasonal/
    medical/menstrual correction, Kriya Kala staging, confidence growth, Ama
    refresh, and rolling history. Shared with the /checkin/weekly page."""
    from services.vikriti_service import compute_vikriti_update

    update, _old = compute_vikriti_update(
        user,
        symptoms=req.current_symptoms,
        sleep=req.sleep_this_week,
        stress=req.stress_this_week,
        digestion=req.digestion_this_week,
        menstrual_phase=req.menstrual_phase,
        disease_stage_updates=req.disease_stage_updates,
    )
    await db.users.update_one({"_id": user.id}, {"$set": update})
    for k, v in update.items():
        setattr(user, k, v)
    return user


@router.post("/plan-feedback", response_model=UserProfileResponse)
async def submit_plan_feedback(
    req: PlanFeedbackRequest,
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """Record plan improvement feedback; adjusts Vikriti scores slightly."""
    from engine.dosha_analyzer import _apply_seasonal_correction

    now = datetime.now(timezone.utc)
    vikriti = dict(user.vikriti_scores or {"vata": 33, "pitta": 33, "kapha": 34})
    dominant = user.vikriti_dominant

    if dominant:
        if not req.improved:
            vikriti[dominant] = min(100, round(vikriti[dominant] * 1.06))
        else:
            vikriti[dominant] = max(5, round(vikriti[dominant] * 0.95))
        total = sum(vikriti.values()) or 1
        vikriti = {d: round(v / total * 100) for d, v in vikriti.items()}
        vikriti = _apply_seasonal_correction(vikriti)

    from engine.dosha_analyzer import _vikriti_secondary as _vs_pf
    new_dominant = max(vikriti, key=vikriti.get)

    # Track consecutive "not working" signal for re-assessment trigger
    if not req.improved:
        new_streak = (user.plan_not_working_streak or 0) + 1
    else:
        new_streak = 0

    update = {
        "vikriti_scores": vikriti,
        "vikriti_dominant": new_dominant,
        "vikriti_secondary": _vs_pf(vikriti),
        "plan_not_working_streak": new_streak,
        "last_plan_feedback": now,
        "updated_at": now,
    }
    await db.users.update_one({"_id": user.id}, {"$set": update})
    for k, v in update.items():
        setattr(user, k, v)
    user.plan_not_working_streak = new_streak
    return user


@router.post("/dosha-validation", response_model=UserProfileResponse)
async def submit_dosha_validation(
    req: DoshaValidationRequest,
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """14-day plan validation: adjusts Vikriti and confidence based on reported improvement."""
    from engine.dosha_analyzer import _apply_seasonal_correction, _anchor_to_prakriti

    now = datetime.now(timezone.utc)
    vikriti = dict(user.vikriti_scores or {"vata": 33, "pitta": 33, "kapha": 34})
    prakriti = user.dosha_scores
    dominant = user.vikriti_dominant
    confidence_score = user.dosha_confidence or 35

    if dominant:
        if req.improved:
            # Plans are working — pull vikriti toward prakriti (recovery signal).
            # If prakriti exists, blend 15% toward it; otherwise just reduce dominant.
            if prakriti:
                vikriti = {
                    d: round(0.85 * vikriti.get(d, 33) + 0.15 * prakriti.get(d, 33))
                    for d in ["vata", "pitta", "kapha"]
                }
            else:
                vikriti[dominant] = max(10, round(vikriti[dominant] * 0.90))
            confidence_score = min(92, confidence_score + 8)
        else:
            # Plans are not working — imbalance is persisting or worsening.
            vikriti[dominant] = min(70, round(vikriti[dominant] * 1.06))
            confidence_score = max(20, confidence_score - 5)

        total = sum(vikriti.values()) or 1
        vikriti = {d: round(v / total * 100) for d, v in vikriti.items()}
        diff = 100 - sum(vikriti.values())
        if diff != 0:
            vikriti[max(vikriti, key=vikriti.get)] += diff

        if prakriti:
            vikriti = _anchor_to_prakriti(vikriti, prakriti)
        vikriti = _apply_seasonal_correction(vikriti)

    from engine.dosha_analyzer import _vikriti_secondary as _vs_dv
    new_dominant = max(vikriti, key=vikriti.get)
    update = {
        "vikriti_scores": vikriti,
        "vikriti_dominant": new_dominant,
        "vikriti_secondary": _vs_dv(vikriti),
        "dosha_confidence": confidence_score,
        "last_dosha_validation": now,
        "updated_at": now,
    }
    await db.users.update_one({"_id": user.id}, {"$set": update})
    for k, v in update.items():
        setattr(user, k, v)
    user.needs_reassessment = (
        (user.plan_not_working_streak or 0) >= 3
        or (not req.improved and (user.dosha_confidence or 0) < 40)
    )
    return user


@router.post("/tongue-assessment")
async def tongue_assessment(
    file: UploadFile = File(...),
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """Analyze tongue photo for Ayurvedic Vikriti indicators using GPT-4o vision."""
    import base64
    import json
    from ai.llm_client import llm_client
    from engine.dosha_analyzer import _apply_seasonal_correction

    allowed_types = {"image/jpeg", "image/png", "image/webp", "image/heic"}
    if file.content_type not in allowed_types:
        raise HTTPException(status_code=422, detail="Please upload a JPEG, PNG, or WebP image.")

    raw = await file.read()
    if len(raw) > 8 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Image must be under 8 MB.")

    image_b64 = base64.b64encode(raw).decode()
    mime_type = file.content_type or "image/jpeg"

    system_prompt = (
        "You are an expert Ayurvedic physician (Vaidya) trained in Jihva Pareeksha (tongue diagnosis) "
        "from Charaka Samhita and Ashtanga Hridayam. "
        "Vata tongue: dry, cracked, rough, brownish, or thin. "
        "Pitta tongue: red or yellow coating, inflamed tip, blisters, sharp red edges. "
        "Kapha tongue: thick white or pale coating, swollen, moist, scalloped edges."
    )
    user_prompt = (
        "Analyze this tongue image for Ayurvedic Vikriti indicators. "
        'Respond ONLY with valid JSON: {"vata_signals": ["..."], "pitta_signals": ["..."], "kapha_signals": ["..."], '
        '"vikriti_adjustment": {"vata": <-10 to 10>, "pitta": <-10 to 10>, "kapha": <-10 to 10>}, '
        '"tongue_summary": "...", "confidence": "low|medium|high", "image_quality": "poor|adequate|good"}'
    )

    result_text = await llm_client.generate_vision(
        prompt=user_prompt,
        system_prompt=system_prompt,
        image_b64=image_b64,
        mime_type=mime_type,
    )

    try:
        result = json.loads(result_text)
        if "error" in result:
            raise HTTPException(status_code=503, detail="Vision assessment temporarily unavailable.")
    except (json.JSONDecodeError, ValueError):
        raise HTTPException(status_code=503, detail="Could not parse tongue assessment result.")

    from engine.dosha_analyzer import _anchor_to_prakriti
    old_vikriti = dict(user.vikriti_scores or {"vata": 33, "pitta": 33, "kapha": 34})
    adj = result.get("vikriti_adjustment", {})
    adjusted = {d: max(5, min(100, old_vikriti.get(d, 33) + adj.get(d, 0))) for d in ["vata", "pitta", "kapha"]}
    total = sum(adjusted.values()) or 1
    new_vikriti = {d: round(v / total * 100) for d, v in adjusted.items()}
    if user.dosha_scores:
        new_vikriti = _anchor_to_prakriti(new_vikriti, user.dosha_scores)
    from engine.dosha_analyzer import _vikriti_secondary as _vs_ta
    new_vikriti = _apply_seasonal_correction(new_vikriti)
    new_dominant = max(new_vikriti, key=new_vikriti.get)

    now = datetime.now(timezone.utc)
    await db.users.update_one({"_id": user.id}, {"$set": {
        "vikriti_scores": new_vikriti,
        "vikriti_dominant": new_dominant,
        "vikriti_secondary": _vs_ta(new_vikriti),
        "updated_at": now,
    }})

    return {
        "vikriti_scores": new_vikriti,
        "vikriti_dominant": new_dominant,
        "tongue_summary": result.get("tongue_summary", ""),
        "vata_signals": result.get("vata_signals", []),
        "pitta_signals": result.get("pitta_signals", []),
        "kapha_signals": result.get("kapha_signals", []),
        "confidence": result.get("confidence", "low"),
        "image_quality": result.get("image_quality", "adequate"),
    }
