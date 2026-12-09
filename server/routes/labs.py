"""
Ayura AI — Lab result routes

One document per recorded result in `db.lab_results`. Results are read against
`services/lab_results.py` on the way out, never stored with their band, so a
corrected range applies to every result already recorded.
"""
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel, Field

from database.mongodb import get_mongodb
from routes.profile import get_current_user
from schemas.user_schema import UserDocument
from config import settings
from core.quota import consume_quota
from services.lab_report_reader import ReportError, read_report
from services.lab_results import LAB_TESTS, catalogue, classify, latest_by_test, plausible

router = APIRouter()

_MAX_RESULTS = 500


class LabResultIn(BaseModel):
    test: str = Field(..., min_length=1, max_length=40)
    value: float
    taken_on: date
    note: Optional[str] = Field(None, max_length=200)


def _pregnant(user: UserDocument) -> bool:
    return bool(getattr(user, "pregnancy_status", None) == "pregnant")


def _out(doc: dict, user: UserDocument) -> dict:
    spec = LAB_TESTS[doc["test"]]
    return {
        "id": doc["_id"], "test": doc["test"], "label": spec["label"], "unit": spec["unit"],
        "value": doc["value"], "taken_on": str(doc["taken_on"]), "note": doc.get("note") or "",
        **classify(doc["test"], doc["value"], user.gender, _pregnant(user)),
    }


async def user_results(db, user: UserDocument) -> list[dict]:
    """Every result the user recorded, newest first, read against today's bands."""
    cursor = db.lab_results.find({"user_id": user.id}).sort("taken_on", -1).limit(_MAX_RESULTS)
    docs = await cursor.to_list(length=_MAX_RESULTS)
    return [_out(d, user) for d in docs if d.get("test") in LAB_TESTS]


def _latest_local_date() -> date:
    """The latest date it is anywhere (UTC+14). The server runs on UTC, so a result an
    Indian user took today was refused as 'in the future' until 05:30 IST."""
    return (datetime.now(timezone.utc) + timedelta(hours=14)).date()


@router.get("/catalogue")
async def get_catalogue():
    return catalogue()


@router.get("")
async def list_results(
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    results = await user_results(db, user)
    return {"latest": latest_by_test(results), "history": results}


@router.get("/plan-effects")
async def plan_effects(
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """What the user's recent results change in their plans (services/lab_plan_rules):
    the conditions added, with the result and threshold behind each, and anything
    withheld because a result is urgent. Shown beside every plan."""
    from services.lab_plan_rules import URGENT_BLOCKED_FEATURES, lab_profile
    from engine.condition_vocab import normalize_condition

    found = await lab_profile(db, user)
    own = {normalize_condition(str(c)) or str(c).lower() for c in (user.medical_history or [])}
    findings = []
    for f in found["findings"]:
        recorded = f.get("recorded_at")
        findings.append({
            **f,
            "recorded_at": recorded.isoformat() if hasattr(recorded, "isoformat") else recorded,
            # Already declared by the user: the result confirms, it does not change the plan.
            "already_declared": bool(f["condition"]) and f["condition"] in own,
        })
    return {
        "findings": findings,
        "urgent": [{**u, "recorded_at": u["recorded_at"].isoformat()
                    if hasattr(u.get("recorded_at"), "isoformat") else u.get("recorded_at")}
                   for u in found["urgent"]],
        "blocked_features": sorted(URGENT_BLOCKED_FEATURES) if found["urgent"] else [],
    }


@router.post("")
async def add_result(
    body: LabResultIn,
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    if body.test not in LAB_TESTS:
        raise HTTPException(status_code=422, detail="Unknown test")
    if not plausible(body.test, body.value):
        spec = LAB_TESTS[body.test]
        raise HTTPException(
            status_code=422,
            detail=f"{spec['label']} is usually between {spec['min']} and {spec['max']} {spec['unit']} "
                   "— please check the value and the unit on your report.")
    if body.taken_on > _latest_local_date() or body.taken_on.year < 1990:
        raise HTTPException(status_code=422, detail="Enter the date the sample was taken.")
    if await db.lab_results.count_documents({"user_id": user.id}) >= _MAX_RESULTS:
        raise HTTPException(status_code=422, detail="Too many results recorded; delete some old ones first.")
    doc = {
        "_id": str(uuid.uuid4()), "user_id": user.id, "test": body.test,
        "value": round(body.value, 3), "taken_on": body.taken_on.isoformat(),
        "note": (body.note or "").strip() or None,
        "created_at": datetime.now(timezone.utc),
    }
    await db.lab_results.insert_one(doc)
    return _out(doc, user)


class BulkRow(BaseModel):
    test: str = Field(..., min_length=1, max_length=40)
    value: float


class BulkIn(BaseModel):
    taken_on: date
    results: list[BulkRow] = Field(..., min_length=1, max_length=40)
    note: Optional[str] = Field(None, max_length=200)


@router.post("/read")
async def read_uploaded_report(
    file: UploadFile = File(...),
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """Read a report into a preview. Nothing is saved and the file is not kept: the
    user checks every row and confirms with POST /bulk."""
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=422, detail="That file is empty.")
    await consume_quota(db, user.id, "lab_read", settings.DAILY_LAB_READ_QUOTA,
                        exempt=bool(getattr(user, "is_admin", False)))
    try:
        return await read_report(raw, (file.content_type or "").lower(), user.gender, _pregnant(user))
    except ReportError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.post("/bulk")
async def add_results(
    body: BulkIn,
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    """Save the rows the user confirmed from a report. Every row passes the same checks
    as a single result; one bad row refuses the batch, so nothing half-saves."""
    if body.taken_on > _latest_local_date() or body.taken_on.year < 1990:
        raise HTTPException(status_code=422, detail="Enter the date the sample was taken.")
    tests = [r.test for r in body.results]
    if len(set(tests)) != len(tests):
        raise HTTPException(status_code=422, detail="Each test can appear once per report.")
    for r in body.results:
        if r.test not in LAB_TESTS:
            raise HTTPException(status_code=422, detail=f"Unknown test: {r.test}")
        if not plausible(r.test, r.value):
            spec = LAB_TESTS[r.test]
            raise HTTPException(status_code=422, detail=f"{spec['label']}: {r.value:g} is outside "
                                f"{spec['min']}–{spec['max']} {spec['unit']}. Please check it.")
    if await db.lab_results.count_documents({"user_id": user.id}) + len(body.results) > _MAX_RESULTS:
        raise HTTPException(status_code=422, detail="Too many results recorded; delete some old ones first.")
    now = datetime.now(timezone.utc)
    docs = [{"_id": str(uuid.uuid4()), "user_id": user.id, "test": r.test, "value": round(r.value, 3),
             "taken_on": body.taken_on.isoformat(), "note": (body.note or "").strip() or None,
             "source": "report", "created_at": now} for r in body.results]
    await db.lab_results.insert_many(docs)
    return {"saved": [_out(d, user) for d in docs]}


@router.delete("/{result_id}")
async def delete_result(
    result_id: str,
    user: UserDocument = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_mongodb),
):
    res = await db.lab_results.delete_one({"_id": result_id, "user_id": user.id})
    if not getattr(res, "deleted_count", 0):
        raise HTTPException(status_code=404, detail="Result not found")
    return {"deleted": True}
