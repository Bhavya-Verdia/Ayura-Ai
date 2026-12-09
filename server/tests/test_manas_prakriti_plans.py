"""Manas Prakriti (Sattva / Rajas / Tamas) changes yoga and the daily routine."""
import pytest

from engine import manas
from services.yoga_plan_engine import _dosha_third_slot, _third_slot_ids


def _mp(satva, rajas, tamas):
    return {"manasa_prakriti": {"satva": satva, "rajas": rajas, "tamas": tamas}}


@pytest.mark.parametrize("scores,expected", [
    ((20, 60, 20), "rajas"), ((0, 20, 80), "tamas"), ((60, 20, 20), "satva"),
    ((40, 40, 20), None),            # 2-2-1: nothing leads
    ((20, 40, 40), None),
])
def test_a_guna_leads_only_with_three_of_five(scores, expected):
    assert manas.dominant_guna(_mp(*scores)) == expected


def test_sattva_and_no_answers_change_nothing():
    for p in (_mp(80, 20, 0), {}, {"manasa_prakriti": None}, {"manasa_prakriti": "junk"}):
        assert manas.plan_guna(p) is None
        assert manas.guidance(p, "yoga") is None


# ── yoga ─────────────────────────────────────────────────────────────────────

def test_a_rajasika_vata_gets_a_calming_third_breath_not_kapalabhati():
    base = {"vikriti_dominant": "vata"}
    assert _dosha_third_slot(base) == ["skull_shining"]
    assert _dosha_third_slot({**base, **_mp(20, 60, 20)}) == manas.RAJAS_THIRD_BREATH


def test_pitta_keeps_its_cooling_breath_whatever_the_guna():
    assert _dosha_third_slot({"vikriti_dominant": "pitta", **_mp(0, 100, 0)}) == \
        ["cooling_breath", "hissing_breath"]


def test_a_condition_protocol_still_leads_the_slot():
    prof = {"vikriti_dominant": "kapha", **_mp(0, 80, 20)}
    ids, led = _third_slot_ids(prof, ["bellows_breath"], set(), 1)
    assert led and ids[0] == "bellows_breath"


def test_the_rajas_breaths_are_safe_for_anyone():
    import json
    from pathlib import Path
    kb = {p["id"]: p for p in json.loads(
        (Path(__file__).resolve().parents[1] / "data/knowledge_base/pranayama.json").read_text())}
    for pid in manas.RAJAS_THIRD_BREATH:
        p = kb[pid]
        assert p["level"] == "beginner" and p["pregnancy_safe"] and not p["contraindications"]
        assert p["best_time"] == "anytime"


def test_the_yoga_plan_says_what_the_guna_changed():
    from services.yoga_plan_engine import generate_yoga_plan
    prefs = {"yoga_experience": "beginner", "time_available_minutes": 30, "yoga_goal": "stress_relief"}
    base = {"age": 30, "gender": "female", "dominant_dosha": "vata", "vikriti_dominant": "vata",
            "medical_history": []}
    plain = generate_yoga_plan(base, prefs)
    rajas = generate_yoga_plan({**base, **_mp(20, 60, 20)}, prefs)
    assert plain["manas_guidance"] is None
    assert rajas["manas_guidance"]["guna"] == "rajas"

    def thirds(plan):
        return {p.get("technique_id") for d in plan["weekly_schedule"]
                for p in (d.get("session") or {}).get("pranayama_section") or []}
    assert "skull_shining" in thirds(plain)
    assert "skull_shining" not in thirds(rajas)
    assert thirds(rajas) & set(manas.RAJAS_THIRD_BREATH)


# ── routine ──────────────────────────────────────────────────────────────────

def _routine(profile):
    from services.routine_engine import generate_routine_plan
    base = {"age": 32, "gender": "male", "dominant_dosha": "vata", "medical_history": []}
    return generate_routine_plan({**base, **profile}, {})


def _notes(plan):
    return {(s.get("type"), s.get("id")): s.get("manas_note")
            for d in plan["weekly_routine"] for s in d["timeline"] if s.get("manas_note")}


def test_a_rajasika_routine_gets_a_longer_wind_down_and_work_pauses():
    plan = _routine(_mp(20, 60, 20))
    kinds = {k for k, _id in _notes(plan)}
    assert "wind_down" in kinds and "work" in kinds
    # The bedtime drink beside the wind-down is left alone.
    assert not any(i == "night_drink" for _k, i in _notes(plan))
    assert plan["manas_guidance"]["guna"] == "rajas"


def test_a_tamasika_routine_gets_a_brighter_start_and_no_day_sleep():
    kinds = {k for k, _ in _notes(_routine(_mp(0, 20, 80)))}
    assert "morning_routine" in kinds and "rest" in kinds


def test_no_manas_answers_leaves_the_routine_unchanged():
    plan = _routine({})
    assert not _notes(plan) and plan["manas_guidance"] is None


def test_manas_notes_reach_the_printed_routine():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "services/routine_pdf.py").read_text()
    assert 'it.get("manas_note")' in src


def test_the_cache_key_moves_only_for_rajas_or_tamas():
    import asyncio
    from unittest.mock import AsyncMock, MagicMock
    from routes.plan_runner import _check_plan_cache
    db = MagicMock()
    db.plan_history.find_one = AsyncMock(return_value=None)

    def key(p):
        return asyncio.run(_check_plan_cache(db, "u", "yoga", p, {}, False))[1]
    base = {"age": 30}
    assert key(base) == key({**base, **_mp(80, 20, 0)}) == key({**base, **_mp(40, 40, 20)})
    assert key(base) != key({**base, **_mp(20, 60, 20)}) != key({**base, **_mp(0, 20, 80)})
