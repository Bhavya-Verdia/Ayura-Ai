"""
Ayura AI — What a recorded lab result changes in a plan.

A result maps onto a condition the plan engines already handle (`diabetes_type2`,
`chronic_kidney_disease`, …), so every rule, gate and screen already written for that
condition applies with nothing new to keep in step. Four rules hold throughout:

* **Stricter only.** A result can add a condition, never remove one. A normal HbA1c does
  not clear a declared diabetes: the person's own declaration stands.
* **The latest result per test, and only a recent one.** An old reading is history, not
  the person's state today, and a newer normal result supersedes an older abnormal one.
* **Clear bands only.** Each threshold is the one the guideline uses for the condition
  (ADA for diabetes, KDIGO for kidney disease, ISH for blood pressure), not a borderline
  band. Prediabetes changes nothing here. A single reading is still not a diagnosis, so
  every finding is worded as "in the range used to diagnose", never "you have".
* **An urgent value withholds, it does not adjust.** Potassium of 6, blood pressure of
  180/110 or an eGFR under 15 is a reason to see a doctor today, not a reason for a
  gentler workout, so exercise, Panchakarma and herbal medicine plans are withheld
  until a newer result is recorded.

These are modern-medicine thresholds. Ayurvedic readings of a lab value (a raised ESR
as Ama, say) are a Vaidya's call and are deliberately absent.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Callable, Optional

from services.lab_results import LAB_TESTS, classify

# How long a result keeps changing plans. Values that move week to week (potassium,
# glucose, blood pressure) are trusted for 3 months; the slower ones for 6.
_FAST, _SLOW = 90, 180
MAX_AGE_DAYS = {
    "potassium": _FAST, "fasting_glucose": _FAST, "systolic_bp": _FAST, "diastolic_bp": _FAST,
    "hba1c": _SLOW, "egfr": _SLOW, "creatinine": _SLOW, "tsh": _SLOW, "hemoglobin": _SLOW,
    "ferritin": _SLOW, "vitamin_d": _SLOW, "b12": _SLOW, "ldl": _SLOW,
    "total_cholesterol": _SLOW, "triglycerides": _SLOW, "hdl": _SLOW, "uric_acid": _SLOW,
}

# What each condition is called on screen.
CONDITION_LABELS = {
    "diabetes_type2": "diabetes",
    "hypertension": "high blood pressure",
    "chronic_kidney_disease": "kidney disease",
    "anemia": "anaemia",
    "hypothyroidism": "an underactive thyroid",
    "hyperthyroidism": "an overactive thyroid",
    "high_cholesterol": "high cholesterol",
    "hypertriglyceridemia": "high triglycerides",
    "gout": "high uric acid (gout diet)",
    "vitamin_d_deficiency": "vitamin D deficiency",
    "b12_deficiency": "vitamin B12 deficiency",
}

# Flags that are not conditions: one narrow rule, without the rest of a condition's.
# A potassium of 5.6 with normal kidney function needs the potassium screen, not a
# renal protein cap.
FLAG_LABELS = {"high_potassium": "high potassium (potassium-rich foods held back)"}


def _rule(test: str, when: Callable[[float, dict], bool], *, condition: str | None = None,
          flag: str | None = None, threshold: str, source: str) -> dict:
    return {"test": test, "when": when, "condition": condition, "flag": flag,
            "threshold": threshold, "source": source}


_ADA = "American Diabetes Association, Standards of Care 2024"
_KDIGO = "KDIGO CKD guideline (2012)"
_ISH = "International Society of Hypertension guideline (2020)"
_NCEP = "NCEP Adult Treatment Panel III"

RULES: list[dict] = [
    _rule("hba1c", lambda v, r: v >= 6.5, condition="diabetes_type2", threshold="≥ 6.5 %", source=_ADA),
    _rule("fasting_glucose", lambda v, r: v >= 126, condition="diabetes_type2",
          threshold="≥ 126 mg/dL", source=_ADA),
    _rule("systolic_bp", lambda v, r: v >= 140, condition="hypertension", threshold="≥ 140 mmHg", source=_ISH),
    _rule("diastolic_bp", lambda v, r: v >= 90, condition="hypertension", threshold="≥ 90 mmHg", source=_ISH),
    _rule("egfr", lambda v, r: v < 60, condition="chronic_kidney_disease",
          threshold="< 60 (stage G3 or worse)", source=_KDIGO),
    _rule("potassium", lambda v, r: v >= 5.5, flag="high_potassium", threshold="≥ 5.5 mmol/L",
          source="KDOQI nutrition in CKD (2020): restrict dietary potassium when the blood level is high"),
    # WHO thresholds; classify already applies the sex and pregnancy cut-off.
    _rule("hemoglobin", lambda v, r: r["status"] == "low", condition="anemia",
          threshold="below the WHO anaemia threshold for your sex", source="WHO (2011)"),
    _rule("ferritin", lambda v, r: v < 15, condition="anemia", threshold="< 15 ng/mL",
          source="WHO guideline on ferritin thresholds (2020)"),
    # Overt thyroid disease only: a TSH between 4 and 10 is subclinical and usually
    # watched, not treated, so it changes nothing here. Pregnancy is unclassified.
    _rule("tsh", lambda v, r: r["status"] != "unclassified" and v >= 10, condition="hypothyroidism",
          threshold="≥ 10 mIU/L", source="American Thyroid Association (2012)"),
    _rule("tsh", lambda v, r: r["status"] != "unclassified" and v < 0.1, condition="hyperthyroidism",
          threshold="< 0.1 mIU/L", source="American Thyroid Association (2016)"),
    _rule("ldl", lambda v, r: v >= 160, condition="high_cholesterol", threshold="≥ 160 mg/dL", source=_NCEP),
    _rule("total_cholesterol", lambda v, r: v >= 240, condition="high_cholesterol",
          threshold="≥ 240 mg/dL", source=_NCEP),
    _rule("triglycerides", lambda v, r: v >= 200, condition="hypertriglyceridemia",
          threshold="≥ 200 mg/dL", source=_NCEP),
    _rule("uric_acid", lambda v, r: r["status"] == "high", condition="gout",
          threshold="above the usual range for your sex", source="Typical adult reference interval"),
    _rule("vitamin_d", lambda v, r: v < 20, condition="vitamin_d_deficiency", threshold="< 20 ng/mL",
          source="Endocrine Society clinical practice guideline (2011)"),
    _rule("b12", lambda v, r: v < 200, condition="b12_deficiency", threshold="< 200 pg/mL",
          source="Hunt et al., BMJ 2014"),
]

# Features withheld while an urgent result stands. Diet and the daily routine stay:
# the diet is where a high potassium is actually handled, and both are gentle.
URGENT_BLOCKED_FEATURES = frozenset({"gym", "yoga", "panchakarma", "medicines"})

_FEATURE_NAMES = {"gym": "workout", "yoga": "yoga", "panchakarma": "Panchakarma", "medicines": "herbal medicine"}


def _as_date(value) -> Optional[date]:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def latest_recent(results: list[dict], today: Optional[date] = None) -> dict[str, dict]:
    """Newest result per test, kept only if it is recent enough to describe today."""
    today = today or datetime.now(timezone.utc).date()
    newest: dict[str, dict] = {}
    for r in results:
        if r.get("test") not in LAB_TESTS:
            continue
        taken = _as_date(r.get("taken_on"))
        if taken is None:
            continue
        cur = newest.get(r["test"])
        if cur is None or taken > cur["_taken"]:
            newest[r["test"]] = {**r, "_taken": taken}
    return {t: r for t, r in newest.items()
            # A day of slack: the date is the user's, `today` is UTC's, and in India a
            # result taken today is 'tomorrow' to UTC until 05:30.
            if timedelta(days=-1) <= today - r["_taken"] <= timedelta(days=MAX_AGE_DAYS.get(t, _SLOW))}


def lab_findings(results: list[dict], *, sex: Optional[str] = None, pregnant: bool = False,
                 today: Optional[date] = None) -> dict:
    """What the user's recorded results change. Returns

        findings  one row per rule that fired: test, value, taken_on, condition or flag,
                  the threshold and its source, and the wording shown to the user
        conditions  condition keys to add to the plan profile
        flags       narrow flags (high_potassium)
        urgent      results past an urgent threshold
    """
    recent = latest_recent(results, today)
    findings, conditions, flags, urgent = [], [], [], []
    for test, r in recent.items():
        value = float(r["value"])
        reading = classify(test, value, sex, pregnant)
        spec = LAB_TESTS[test]
        row_base = {"test": test, "label": spec["label"], "unit": spec["unit"], "value": value,
                    "taken_on": r["_taken"].isoformat(),
                    # A string, not a datetime: the profile this lands in is serialised
                    # into background jobs.
                    "recorded_at": (r["created_at"].isoformat() if hasattr(r.get("created_at"), "isoformat")
                                    else r.get("created_at")),
                    "reading": reading["reading"]}
        if reading.get("urgent"):
            urgent.append({**row_base, "advice": reading.get("advice")})
        for rule in RULES:
            if rule["test"] != test or not rule["when"](value, reading):
                continue
            key = rule["condition"] or rule["flag"]
            label = CONDITION_LABELS.get(key) or FLAG_LABELS.get(key, key)
            findings.append({**row_base, "condition": rule["condition"], "flag": rule["flag"],
                             "applies_as": label, "threshold": rule["threshold"],
                             "source": rule["source"]})
            if rule["condition"] and rule["condition"] not in conditions:
                conditions.append(rule["condition"])
            if rule["flag"] and rule["flag"] not in flags:
                flags.append(rule["flag"])
    return {"findings": findings, "conditions": conditions, "flags": flags, "urgent": urgent}


def merge_into_profile(profile: dict, found: dict) -> dict:
    """Add lab-implied conditions the profile does not already carry. Never removes."""
    from engine.condition_vocab import normalize_condition

    history = list(profile.get("medical_history") or [])
    have = {normalize_condition(str(c)) or str(c).lower() for c in history}
    added = [c for c in found["conditions"] if (normalize_condition(c) or c) not in have]
    return {
        **profile,
        "medical_history": history + added,
        "lab_conditions": added,
        "lab_flags": sorted(found["flags"]),
        "lab_urgent": [u["test"] for u in found["urgent"]],
        "lab_findings": found["findings"],
    }


def lab_block_reason(profile: dict, plan_type: str) -> Optional[str]:
    """Why this feature is withheld, or None."""
    if plan_type not in URGENT_BLOCKED_FEATURES or not profile.get("lab_urgent"):
        return None
    names = ", ".join(LAB_TESTS[t]["label"] for t in profile["lab_urgent"] if t in LAB_TESTS)
    return (f"Your recent {names} result is in the range where a doctor should see you today, so we "
            f"are not making a {_FEATURE_NAMES.get(plan_type, plan_type)} plan right now. Once you have "
            "seen a doctor, add your newer result on the Progress page and this will open again.")


async def lab_profile(db, user) -> dict:
    """lab_findings for a user, read from db.lab_results."""
    if db is None:
        return {"findings": [], "conditions": [], "flags": [], "urgent": []}
    docs = await db.lab_results.find({"user_id": user.id}).sort("taken_on", -1).limit(500).to_list(length=500)
    pregnant = getattr(user, "pregnancy_status", None) == "pregnant"
    return lab_findings(docs, sex=getattr(user, "gender", None), pregnant=pregnant)
