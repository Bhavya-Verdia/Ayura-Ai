"""'Not sure' in onboarding, ten Manasa questions, and one full Prakriti retake."""
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from routes.plan_runner import assert_dosha_known
from schemas.user_schema import DoshaAssessmentRequest, PhysicalTraitAnswers, UserDocument


# ── a plan without a dosha asks for the assessment ───────────────────────────

@pytest.mark.parametrize("feature", ["diet", "yoga", "gym", "routine", "panchakarma", "medicines", "holistic"])
def test_no_dosha_asks_for_the_assessment_rather_than_assuming_vata(feature):
    with pytest.raises(HTTPException) as exc:
        assert_dosha_known({"dominant_dosha": None}, feature)
    assert exc.value.status_code == 409 and "assessment" in exc.value.detail


def test_remedies_do_not_need_a_dosha_and_a_known_one_passes():
    assert_dosha_known({}, "remedies")
    assert_dosha_known({"dominant_dosha": "kapha"}, "diet")
    assert_dosha_known(UserDocument(_id="u", email="a@b.c", name="n", dominant_dosha="vata",
                                    created_at=datetime.now(timezone.utc),
                                    updated_at=datetime.now(timezone.utc)), "gym")


def test_every_plan_route_asks_before_its_cache():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "routes" / "plans.py").read_text()
    for feature in ("yoga", "diet", "routine", "gym", "panchakarma", "medicines"):
        assert f'assert_dosha_known(user_profile, "{feature}")' in src
    assert src.count('assert_dosha_known(user, "holistic")') == 2


@pytest.mark.asyncio
async def test_the_engine_path_returns_blocked_without_a_dosha():
    from routes.plan_runner import _generate_feature_via_engine_impl
    out = await _generate_feature_via_engine_impl(None, "u", "yoga", {"dominant_dosha": None})
    assert out["blocked"] is True and out["blocked_by"] == "no_dosha"


# ── Manasa answers ───────────────────────────────────────────────────────────

def _req(**kw):
    return DoshaAssessmentRequest(physical_traits=PhysicalTraitAnswers.model_construct(), **kw)


def test_manasa_answers_must_be_a_guna():
    _req(manasa_traits={f"q{i}": "rajas" for i in range(10)})
    with pytest.raises(ValidationError):
        _req(manasa_traits={"free_time": "lazy"})
    with pytest.raises(ValidationError):
        _req(manasa_traits={f"q{i}": "satva" for i in range(25)})


def test_ten_answers_score_in_tenths():
    from routes.profile import _compute_manasa_prakriti
    r = _compute_manasa_prakriti({**{f"r{i}": "rajas" for i in range(6)},
                                  **{f"s{i}": "satva" for i in range(3)}, "t": "tamas"})
    assert (r["satva"], r["rajas"], r["tamas"]) == (30, 60, 10) and r["dominant_guna"] == "rajas"


def test_the_quiz_asks_ten_manasa_questions_with_all_three_gunas():
    import re
    from pathlib import Path
    js = (Path(__file__).resolve().parents[2] / "client/src/pages/doshaQuiz/questions.js").read_text()
    ids = re.findall(r"'([a-z_]+)'", js[js.index("export const MANASA_TRAIT_IDS"):].split("]")[0])
    assert len(ids) == 10 and len(set(ids)) == 10
    for qid in ids:
        block = js[js.index(f"id: '{qid}'"):]
        block = block[:block.index("],")]
        assert all(f"value: '{g}'" in block for g in ("satva", "rajas", "tamas")), qid


# ── one full retake ──────────────────────────────────────────────────────────

_RESULT = {
    "prakriti": {"vata": 20, "pitta": 50, "kapha": 30}, "prakriti_dominant": "pitta",
    "prakriti_secondary": "kapha", "confidence_score": 70, "constitution_type": "dual",
    "explanation": "x", "vikriti": {"vata": 30, "pitta": 40, "kapha": 30},
    "vikriti_dominant": "pitta", "immediate_focus": "", "key_signals": [],
}


def _user(**kw):
    from engine.dosha_analyzer import DOSHA_SCORING_VERSION
    return UserDocument(_id="u1", email="a@b.c", name="n", gender="male", age=30, height_cm=170,
                        weight_kg=70, dominant_dosha="vata", dosha_scores={"vata": 60, "pitta": 20, "kapha": 20},
                        prakriti_locked=True, dosha_scoring_version=DOSHA_SCORING_VERSION,
                        created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc), **kw)


async def _submit(user, full_retake):
    from routes.profile import submit_dosha_assessment
    db = MagicMock()
    db.users.update_one = AsyncMock()
    with patch("engine.dosha_analyzer.assess_dosha_with_llm", AsyncMock(return_value=dict(_RESULT))):
        await submit_dosha_assessment(_req(full_retake=full_retake), user=user, db=db)
    return db.users.update_one.await_args.args[1]["$set"]


@pytest.mark.asyncio
async def test_a_locked_prakriti_stays_locked_on_an_ordinary_retake():
    s = await _submit(_user(), full_retake=False)
    assert "dosha_scores" not in s and s["vikriti_dominant"] == "pitta"


@pytest.mark.asyncio
async def test_one_full_retake_recomputes_prakriti_and_is_spent():
    s = await _submit(_user(), full_retake=True)
    assert s["dominant_dosha"] == "pitta" and s["prakriti_full_retake_used"] is True


@pytest.mark.asyncio
async def test_a_second_full_retake_is_refused_quietly():
    s = await _submit(_user(prakriti_full_retake_used=True), full_retake=True)
    assert "dosha_scores" not in s and "prakriti_full_retake_used" not in s


@pytest.mark.asyncio
async def test_the_season_card_without_a_dosha_is_general_not_pitta(monkeypatch):
    import routes.plans as plans
    import services.seasonal_service as ss
    from engine.seasonal import get_current_season
    seen = {}

    async def fake(dosha, profile):
        seen["dosha"] = dosha
        return {"season": "x", "risk_level": "high"}
    monkeypatch.setattr(ss, "build_seasonal_guidance", fake)
    db = MagicMock()
    db.user_preferences.find_one = AsyncMock(return_value={})
    db.lab_results.find.return_value.sort.return_value.limit.return_value.to_list = AsyncMock(return_value=[])
    user = UserDocument(_id="u", email="a@b.c", name="n", created_at=datetime.now(timezone.utc),
                        updated_at=datetime.now(timezone.utc))
    card = await plans.get_seasonal_guidance(user=user, db=db)
    season = get_current_season()
    expected = season.dominant_dosha if season.dominant_dosha != "none" else season.accumulating_dosha
    assert seen["dosha"] == expected
    assert card["dosha_unknown"] is True and card["risk_level"] is None
