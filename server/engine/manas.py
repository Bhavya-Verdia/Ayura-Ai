"""
Manas Prakriti (Sattva / Rajas / Tamas) as a plan input.

The assessment asks five Manasa questions and stores `manasa_prakriti`
({satva, rajas, tamas} percentages and `dominant_guna`). Until 2026-12 no plan read
it, while the result screen told a Tamasika reader that "the plan includes
grounding practices to gently elevate Satva".

Five answers are coarse, so a guna leads only when it holds three of them (60%).
A 2-2-1 split leads nothing. Sattva leading changes nothing: it is the state the
practices are aiming at. Only Rajas and Tamas change a plan, and only in ways
that are safe for anyone:

* **Rajas** (restless, driven, over-stimulated): calm the breath and the evening.
  The yoga plan's dosha-default third breath becomes Ujjayi or Sama Vritti instead
  of Kapalabhati, and the routine's wind-down gets an earlier screen cut-off and
  a few minutes of slow breathing.
* **Tamas** (heavy, inert, low drive): lift the morning. The routine's waking slot
  asks for daylight and no snooze, and the afternoon says no day sleep
  (Divaswapna). Yoga already leads Vata and Kapha with an energising breath.

Ashtanga Hridaya Sutrasthana 2 (Dinacharya) and Charaka Sharirasthana 4.36-39 for
the gunas of the mind. Condition protocols and every safety gate outrank this:
it only reorders what is already allowed.
"""
from __future__ import annotations

from typing import Optional

LEAD_SHARE = 60   # three of five answers

LABELS = {"rajas": "Rajasika", "tamas": "Tamasika", "satva": "Sattvika"}


def dominant_guna(profile: dict | None) -> Optional[str]:
    """'rajas', 'tamas' or 'satva' when one clearly leads, else None."""
    mp = (profile or {}).get("manasa_prakriti")
    if not isinstance(mp, dict):
        return None
    scores = {}
    for g in ("satva", "rajas", "tamas"):
        try:
            scores[g] = float(mp.get(g) or 0)
        except (TypeError, ValueError):
            scores[g] = 0.0
    top = max(scores, key=scores.get)
    return top if scores[top] >= LEAD_SHARE else None


def plan_guna(profile: dict | None) -> Optional[str]:
    """The guna that changes a plan: rajas or tamas, never sattva."""
    g = dominant_guna(profile)
    return g if g in ("rajas", "tamas") else None


# ── Yoga ─────────────────────────────────────────────────────────────────────
# Calming, beginner-level, no contraindications, safe in pregnancy and at any
# hour (pranayama.json), so they cannot open a hole that a gate would have closed.
RAJAS_THIRD_BREATH = ["ocean_breath", "box_equal_breathing"]   # Ujjayi, Sama Vritti

YOGA_GUIDANCE = {
    "rajas": ("Your answers lean Rajasika: an active, driven mind. Unless a condition in "
              "your plan calls for a stronger breath, your breathwork ends with a slow, "
              "calming one rather than a fast pumping one. The final relaxation matters as "
              "much as the poses: do not cut it."),

    "tamas": ("Your answers lean Tamasika: a heavy, slow-to-start mind. Practise in the "
              "morning if you can, keep your eyes open in standing poses, and treat the "
              "final relaxation as rest, not sleep."),
}

# ── Routine ──────────────────────────────────────────────────────────────────
ROUTINE_SLOT_NOTES = {
    "rajas": {
        "wind_down": ("Rajas: screens off an hour before bed, not at bedtime. Five minutes "
                      "of Bhramari or slow breathing, and write tomorrow's tasks down so "
                      "the mind can let go of them."),
        "work": "Rajas: a two-minute pause between tasks keeps the drive from running you.",
    },
    "tamas": {
        "morning_routine": ("Tamas: up at the first alarm, no snooze. Daylight in the first "
                            "fifteen minutes: open the curtains or step outside."),
        "rest": "Tamas: sit, do not lie down. Day sleep (Divaswapna) deepens Tamas.",
    },
}

ROUTINE_GUIDANCE = {
    "rajas": ("Your answers lean Rajasika. Your routine adds a longer wind-down and short "
              "pauses in the working day, to settle an active mind."),
    "tamas": ("Your answers lean Tamasika. Your routine adds a firmer, brighter start to the "
              "day and no day sleep, to lift a heavy mind."),
}


def guidance(profile: dict | None, feature: str) -> Optional[dict]:
    """The plan-level note shown above a yoga or routine plan, or None."""
    g = plan_guna(profile)
    if not g:
        return None
    text = (YOGA_GUIDANCE if feature == "yoga" else ROUTINE_GUIDANCE)[g]
    mp = profile.get("manasa_prakriti") or {}
    return {"guna": g, "label": LABELS[g], "note": text,
            "scores": {k: mp.get(k) for k in ("satva", "rajas", "tamas")},
            "source": "Charaka Samhita Sharirasthana 4.36-39; Ashtanga Hridaya Sutrasthana 2"}
