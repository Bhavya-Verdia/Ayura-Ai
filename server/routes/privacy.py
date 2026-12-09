"""
Ayura AI - Privacy & GDPR Routes
"""

import json
from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from schemas.user_schema import UserDocument
from routes.profile import get_current_user
from database.mongodb import get_mongodb

router = APIRouter()


@router.get("/export")
async def export_user_data(
    user: UserDocument = Depends(get_current_user),
    db=Depends(get_mongodb),
):
    """Export all user data as JSON (GDPR Article 20)."""
    # Gather all user data
    user_dict = user.model_dump()
    user_dict.pop("password_hash", None)  # Never export password hash

    cursor = db.plan_history.find({"user_id": user.id})
    plans = []
    async for doc in cursor:
        doc["_id"] = str(doc["_id"])
        plans.append(doc)

    cursor = db.chat_messages.find({"user_id": user.id}, {"_id": 0})
    messages = await cursor.to_list(length=1000)

    cursor = db.progress_logs.find({"user_id": user.id}, {"_id": 0})
    progress = await cursor.to_list(length=1000)

    cursor = db.weekly_checkins.find({"user_id": user.id}, {"_id": 0})
    checkins = await cursor.to_list(length=100)

    # Collections added after this export was written, and never added to it.
    extra = {}
    for name in ("user_preferences", "practice_sessions", "workout_logs", "gym_checkins", "meal_logs", "diet_checkins",
                 "plan_reactions", "reminders", "timeline", "lab_results",
                 "activity_days", "user_badges"):
        cursor = getattr(db, name).find({"user_id": user.id}, {"_id": 0})
        extra[name] = await cursor.to_list(length=5000)

    export_data = {
        "export_date": datetime.now(timezone.utc).isoformat(),
        "profile": user_dict,
        "plans": plans,
        "chat_messages": messages,
        "progress_logs": progress,
        "weekly_checkins": checkins,
        **extra,
    }

    content = json.dumps(export_data, indent=2, default=str)
    return StreamingResponse(
        iter([content.encode("utf-8")]),
        media_type="application/json",
        headers={"Content-Disposition": f"attachment; filename=ayura_data_{user.id[:8]}.json"}
    )


def _delete_legacy_avatar_files(user_id: str) -> None:
    """Avatars written to disk before they moved to Mongo are named <user_id>_<hex>.<ext>."""
    import glob
    import os
    from config import settings
    for path in glob.glob(os.path.join(settings.UPLOADS_DIR, f"{glob.escape(user_id)}_*")):
        try:
            os.remove(path)
        except OSError:
            pass


@router.delete("/account", status_code=200)
async def delete_account(
    user: UserDocument = Depends(get_current_user),
    db=Depends(get_mongodb),
):
    """Permanently delete all user data (GDPR Article 17 - Right to Erasure)."""
    user_id = user.id

    # Delete all user-related data. (audit_log is intentionally retained for
    # compliance — it is pseudonymous event metadata, not user content.)
    await db.users.delete_one({"_id": user_id})
    await db.plan_history.delete_many({"user_id": user_id})
    await db.chat_messages.delete_many({"user_id": user_id})
    await db.chat_sessions.delete_many({"user_id": user_id})
    await db.chat_attachments.delete_many({"user_id": user_id})
    await db.progress_logs.delete_many({"user_id": user_id})
    await db.weekly_checkins.delete_many({"user_id": user_id})
    await db.reminders.delete_many({"user_id": user_id})
    await db.notifications.delete_many({"user_id": user_id})
    await db.community_posts.delete_many({"user_id": user_id})
    await db.community_comments.delete_many({"user_id": user_id})
    await db.timeline.delete_many({"user_id": user_id})
    await db.refresh_tokens.delete_many({"user_id": user_id})
    await db.user_preferences.delete_many({"user_id": user_id})
    await db.plan_jobs.delete_many({"user_id": user_id})
    # Missed by this list until 2026-10: practice history, reported adverse
    # reactions (health data) and push endpoints all outlived the account.
    await db.practice_sessions.delete_many({"user_id": user_id})
    await db.plan_reactions.delete_many({"user_id": user_id})
    await db.push_subscriptions.delete_many({"user_id": user_id})
    await db.workout_logs.delete_many({"user_id": user_id})
    await db.gym_checkins.delete_many({"user_id": user_id})
    await db.meal_logs.delete_many({"user_id": user_id})
    await db.diet_checkins.delete_many({"user_id": user_id})
    await db.lab_results.delete_many({"user_id": user_id})
    await db.activity_days.delete_many({"user_id": user_id})
    await db.user_badges.delete_many({"user_id": user_id})
    await db.whatsapp_verifications.delete_many({"user_id": user_id})
    await db.login_codes.delete_many({"user_id": user_id})
    await db.avatars.delete_many({"user_id": user_id})
    _delete_legacy_avatar_files(user_id)
    # Feedback is free text written by the user and keyed to them.
    await db.feedback.delete_many({"user_id": user_id})
    # OTP records are keyed by phone number, not user_id
    if getattr(user, "phone_number", None):
        await db.otps.delete_many({"phone_number": user.phone_number})

    return {"message": "Your account and all associated data have been permanently deleted."}
