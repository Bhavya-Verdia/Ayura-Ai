"""
Ayura AI — Is a plan still the plan for this person?

A plan is built from the person's health state at that moment. Check-ins move Vikriti
and Agni, a new diagnosis or medicine changes what is safe, weight moves energy
targets, and none of it reaches a plan until the person generates again. They had no
way of knowing they should.

Each plan stores a coarse `health_snapshot` of the inputs that change it, taken from
the same profile the engine was given. Reading a plan compares that with the person's
state now, and names what changed. Only the inputs that matter to that feature are
compared, so a weigh-in does not mark a yoga plan stale.

Coarse on purpose, for the reason the cache key is: a 300 g weigh-in or a check-in
that lands on the same Vikriti is not a reason to regenerate. A plan saved before
snapshots existed carries none and is never called stale.
"""
from __future__ import annotations

from typing import Optional


def _norm_list(values) -> list[str]:
    if isinstance(values, str):
        values = [values]
    out = set()
    for v in values or []:
        s = str(v).strip().lower().replace(" ", "_")
        if s and s not in ("none", "no", "na", "n/a"):
            out.add(s)
    return sorted(out)


def _conditions(profile: dict) -> list[str]:
    from engine.condition_vocab import normalize_condition
    return sorted({normalize_condition(c) or c for c in _norm_list(profile.get("medical_history"))})


# snapshot key -> the profile fields it is read from. A key is recorded only when the
# profile the engine was given carries one of its fields: the holistic job builds a
# slimmer profile than the per-feature routes, and a field it never had must not
# read later as a change.
_SOURCES = {
    "conditions": ("medical_history",),
    "medications": ("current_medications",),
    "allergies": ("allergies",),
    "pregnancy": ("pregnancy_status", "pregnancy_or_nursing"),
    "injuries": ("injuries_or_limitations",),
    "vikriti": ("vikriti_dominant",),
    "prakriti": ("dominant_dosha",),
    "agni": ("agni_type",),
    "ama": ("ama_indicator",),
    "ojas": ("ojas_level",),
    "weight_bucket": ("weight_kg",),
    "lab_flags": ("lab_flags",),
    "manas": ("manasa_prakriti",),
}


def _manas(profile: dict):
    from engine.manas import plan_guna
    return plan_guna(profile)


def health_snapshot(profile: dict | None) -> dict:
    p = profile or {}
    try:
        weight = round(float(p["weight_kg"]) / 2) * 2 if p.get("weight_kg") else None
    except (TypeError, ValueError):
        weight = None
    values = {
        "conditions": _conditions(p),
        "medications": _norm_list(p.get("current_medications")),
        "allergies": _norm_list(p.get("allergies")),
        "pregnancy": p.get("pregnancy_status") or (True if p.get("pregnancy_or_nursing") else None),
        "injuries": _norm_list(p.get("injuries_or_limitations")),
        "vikriti": (p.get("vikriti_dominant") or None),
        "prakriti": (p.get("dominant_dosha") or None),
        "agni": (p.get("agni_type") or None),
        "ama": (p.get("ama_indicator") or None),
        "ojas": (p.get("ojas_level") or None),
        "weight_bucket": weight,
        # Lab-implied conditions are already in "conditions" (declared_profile merges
        # them); the narrow flags, such as high potassium, are not.
        "lab_flags": sorted(p.get("lab_flags") or []),
        "manas": _manas(p),
    }
    return {k: v for k, v in values.items() if any(f in p for f in _SOURCES[k])}


# What each feature's engine actually reads.
_ALL = ("conditions", "medications", "allergies", "pregnancy")
_DOSHA = ("vikriti", "prakriti", "agni", "ama", "ojas")
FEATURE_KEYS = {
    "diet":        _ALL + _DOSHA + ("weight_bucket", "lab_flags"),
    "gym":         _ALL + ("injuries", "weight_bucket"),
    "yoga":        _ALL + _DOSHA + ("injuries", "manas"),
    "routine":     _ALL + _DOSHA + ("manas",),
    "panchakarma": _ALL + _DOSHA,
    "remedies":    _ALL + ("vikriti", "agni", "ama"),
    "medicines":   _ALL + ("vikriti", "agni", "ama"),
}

LABELS = {
    "conditions": "your health conditions",
    "medications": "your medicines",
    "allergies": "your allergies",
    "pregnancy": "your pregnancy status",
    "injuries": "your injuries",
    "vikriti": "your current imbalance (Vikriti)",
    "prakriti": "your constitution (Prakriti)",
    "agni": "your digestion (Agni)",
    "ama": "your Ama level",
    "ojas": "your Ojas level",
    "weight_bucket": "your weight",
    "lab_flags": "your lab results",
    "manas": "your mental constitution (Manas)",
    "season": "the season",
    "gym_yoga": "your gym or yoga plan",
}

# Changes read from the plans themselves rather than the health snapshot, so they
# apply to plans saved before snapshots existed too.
# Yoga shows its own season notice (YogaView), so it is left out here.
SEASON_FEATURES = ("diet", "routine", "panchakarma")


def season_moved(season_context: Optional[dict]) -> bool:
    return bool(season_context and season_context.get("built_for") and season_context.get("now")
                and season_context["built_for"] != season_context["now"])


def changes(plan_type: str, then: Optional[dict], now: dict) -> Optional[list[str]]:
    """The keys that moved since the plan was made, or None when the plan has no
    snapshot to compare (never stale)."""
    if not isinstance(then, dict):
        return None
    keys = FEATURE_KEYS.get(plan_type, _ALL)
    # A key the old snapshot did not record (added later) is not a change.
    return [k for k in keys if k in then and then.get(k) != now.get(k)]
