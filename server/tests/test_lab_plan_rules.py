"""Recorded lab results change plans: stricter only, recent only, urgent withholds."""
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from services import lab_plan_rules as lr

TODAY = date(2026, 12, 9)


def _r(test, value, taken="2026-12-01"):
    return {"test": test, "value": value, "taken_on": taken,
            "created_at": datetime(2026, 12, 2, tzinfo=timezone.utc)}


def _find(*results, **kw):
    return lr.lab_findings(list(results), today=TODAY, **kw)


# ── the rules ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("result,condition", [
    (_r("hba1c", 7.8), "diabetes_type2"),
    (_r("fasting_glucose", 140), "diabetes_type2"),
    (_r("systolic_bp", 150), "hypertension"),
    (_r("diastolic_bp", 95), "hypertension"),
    (_r("egfr", 45), "chronic_kidney_disease"),
    (_r("hemoglobin", 10.5), "anemia"),
    (_r("ferritin", 9), "anemia"),
    (_r("tsh", 14), "hypothyroidism"),
    (_r("tsh", 0.05), "hyperthyroidism"),
    (_r("ldl", 175), "high_cholesterol"),
    (_r("triglycerides", 260), "hypertriglyceridemia"),
    (_r("vitamin_d", 12), "vitamin_d_deficiency"),
    (_r("b12", 150), "b12_deficiency"),
])
def test_a_clear_band_adds_its_condition(result, condition):
    assert _find(result, sex="female")["conditions"] == [condition]


@pytest.mark.parametrize("result", [
    _r("hba1c", 6.0),            # prediabetes: changes nothing
    _r("fasting_glucose", 110),
    _r("systolic_bp", 135),      # high-normal
    _r("egfr", 75),              # G2 alone is not kidney disease
    _r("tsh", 6.5),              # subclinical
    _r("ldl", 130),
    _r("vitamin_d", 25),         # insufficient, not deficient
])
def test_borderline_bands_change_nothing(result):
    assert _find(result)["conditions"] == [] and _find(result)["flags"] == []


def test_the_newest_result_wins_and_a_normal_one_supersedes():
    found = _find(_r("hba1c", 8.1, "2026-09-01"), _r("hba1c", 6.1, "2026-11-20"))
    assert found["conditions"] == []


def test_old_results_do_not_describe_today():
    assert _find(_r("hba1c", 8.1, "2026-04-01"))["conditions"] == []          # > 6 months
    assert _find(_r("systolic_bp", 160, "2026-08-01"))["conditions"] == []    # > 3 months
    assert _find(_r("hba1c", 8.1, "2026-07-01"))["conditions"] == ["diabetes_type2"]


def test_high_potassium_is_a_narrow_flag_not_kidney_disease():
    found = _find(_r("potassium", 5.7))
    assert found["flags"] == ["high_potassium"] and found["conditions"] == []


def test_tsh_in_pregnancy_is_left_to_the_doctor():
    assert _find(_r("tsh", 14), pregnant=True)["conditions"] == []


def test_haemoglobin_uses_the_sex_specific_cutoff():
    assert _find(_r("hemoglobin", 12.5), sex="female")["conditions"] == []
    assert _find(_r("hemoglobin", 12.5), sex="male")["conditions"] == ["anemia"]


def test_findings_never_diagnose():
    for f in _find(_r("hba1c", 9), _r("ldl", 200), _r("egfr", 40))["findings"]:
        assert not f["reading"].lower().startswith("you")
        assert f["source"] and f["threshold"]


# ── merging ──────────────────────────────────────────────────────────────────

def test_merging_only_adds():
    profile = {"medical_history": ["Diabetes", "asthma"]}
    merged = lr.merge_into_profile(profile, _find(_r("hba1c", 8), _r("ldl", 180)))
    # 'Diabetes' already declared under another spelling: not added twice.
    assert merged["medical_history"] == ["Diabetes", "asthma", "high_cholesterol"]
    assert merged["lab_conditions"] == ["high_cholesterol"]
    # A normal result never removes a declared condition.
    assert lr.merge_into_profile(profile, _find(_r("hba1c", 5.2)))["medical_history"] == ["Diabetes", "asthma"]


# ── urgent results withhold ──────────────────────────────────────────────────

@pytest.mark.parametrize("result", [_r("potassium", 6.2), _r("systolic_bp", 185), _r("egfr", 12)])
def test_an_urgent_result_withholds_exercise_panchakarma_and_herbs(result):
    profile = lr.merge_into_profile({"medical_history": []}, _find(result))
    for feature in ("gym", "yoga", "panchakarma", "medicines"):
        assert "doctor should see you today" in lr.lab_block_reason(profile, feature)
    for feature in ("diet", "routine", "remedies"):
        assert lr.lab_block_reason(profile, feature) is None


def test_the_route_gate_raises_403():
    from routes.plan_runner import assert_not_lab_blocked
    profile = lr.merge_into_profile({}, _find(_r("potassium", 6.4)))
    with pytest.raises(HTTPException) as exc:
        assert_not_lab_blocked(profile, "gym")
    assert exc.value.status_code == 403
    assert_not_lab_blocked(profile, "diet")  # does not raise


@pytest.mark.asyncio
async def test_the_engine_path_returns_a_blocked_plan_not_a_workout():
    from routes.plan_runner import _generate_feature_via_engine_impl
    profile = lr.merge_into_profile({}, _find(_r("systolic_bp", 190)))
    out = await _generate_feature_via_engine_impl(None, "u1", "gym", profile)
    assert out["blocked"] is True and out["blocked_by"] == "lab_result"


# ── reaching the engines ─────────────────────────────────────────────────────

def test_a_lab_implied_diabetes_reaches_the_diet_targets():
    from services.diet_energy import energy_target
    base = {"age": 45, "gender": "female", "height_cm": 160, "weight_kg": 70,
            "activity_level": "moderate", "medical_history": []}
    plain = energy_target(base, {})
    lab = energy_target(lr.merge_into_profile(base, _find(_r("hba1c", 8.2))), {})
    assert plain != lab   # the diabetic targets differ from the plain ones


def test_a_high_potassium_result_screens_potassium_rich_foods_without_a_renal_diet():
    from services.diet_allowed_foods import allowed_foods
    base = {"age": 50, "gender": "male", "medical_history": []}
    plain = allowed_foods(base, {})
    flagged = allowed_foods(lr.merge_into_profile(base, _find(_r("potassium", 5.8))), {})
    held = {f: why for f, why in flagged["excluded"].items() if "blood potassium" in why}
    assert held and not any("blood potassium" in w for w in plain["excluded"].values())


def test_a_lab_implied_hypertension_caps_gym_intensity():
    from services.gym_plan_engine import _intensity_ceiling
    profile = lr.merge_into_profile({"age": 35, "medical_history": []}, _find(_r("systolic_bp", 152)))
    assert _intensity_ceiling({"age": 35, "medical_history": []}) is None
    assert _intensity_ceiling(profile)


@pytest.mark.asyncio
async def test_no_lab_results_leaves_the_cache_key_exactly_as_it_was():
    """Someone who has never recorded a result must keep their cached plans: the key
    is the one computed before labs existed, so the deploy bills nobody."""
    from routes.plan_runner import _check_plan_cache
    db = MagicMock()
    db.plan_history.find_one = AsyncMock(return_value=None)
    base = {"age": 40, "gender": "female", "medical_history": ["asthma"]}

    async def key(profile):
        return (await _check_plan_cache(db, "u1", "diet", profile, {}, False))[1]

    no_labs = lr.merge_into_profile(base, _find())          # what declared_profile now returns
    assert await key(no_labs) == await key(base)             # identical to before labs
    flagged = lr.merge_into_profile(base, _find(_r("potassium", 5.8)))
    urgent = lr.merge_into_profile(base, _find(_r("potassium", 6.4)))
    diabetic = lr.merge_into_profile(base, _find(_r("hba1c", 8.0)))
    assert len({await key(base), await key(flagged), await key(urgent), await key(diabetic)}) == 4


@pytest.mark.asyncio
async def test_declared_profile_reads_labs_and_survives_a_failed_read():
    from routes.plan_runner import declared_profile
    user = SimpleNamespace(id="u1", gender="male", pregnancy_status=None,
                           model_dump=lambda: {"medical_history": []})
    db = MagicMock()
    db.user_preferences.find_one = AsyncMock(return_value={})
    db.lab_results.find.return_value.sort.return_value.limit.return_value.to_list = AsyncMock(
        return_value=[_r("hba1c", 7.5, date.today().isoformat())])
    prof = await declared_profile(db, user)
    assert "diabetes_type2" in prof["medical_history"] and prof["lab_conditions"] == ["diabetes_type2"]

    db.lab_results.find.side_effect = RuntimeError("mongo down")
    prof = await declared_profile(db, user)
    assert prof["medical_history"] == []


def test_the_plan_effects_endpoint(mock_db):
    from fastapi.testclient import TestClient
    from main import app
    from services.auth_service import create_access_token
    mock_db.users.find_one = AsyncMock(return_value={
        "_id": "test-uuid-1234", "name": "T", "email": "t@ayura.com", "auth_provider": "local",
        "is_active": True, "is_admin": False, "is_verified": True, "onboarding_complete": True,
        "gender": "male", "medical_history": ["hypertension"],
        "created_at": datetime.now(timezone.utc), "updated_at": datetime.now(timezone.utc)})
    today = date.today().isoformat()
    mock_db.lab_results.find.return_value.sort.return_value.limit.return_value.to_list = AsyncMock(
        return_value=[_r("hba1c", 8.0, today), _r("systolic_bp", 150, today), _r("potassium", 6.3, today)])
    client = TestClient(app, client=("198.51.100.210", 50000))
    client.cookies.set("ayura_access", create_access_token("test-uuid-1234", "t@ayura.com"))
    body = client.get("/api/labs/plan-effects").json()
    by = {f["test"]: f for f in body["findings"]}
    assert by["hba1c"]["condition"] == "diabetes_type2" and not by["hba1c"]["already_declared"]
    # Declared already: the result confirms, it changes nothing, and the note hides it.
    assert by["systolic_bp"]["already_declared"] is True
    assert [u["test"] for u in body["urgent"]] == ["potassium"]
    assert "gym" in body["blocked_features"] and "diet" not in body["blocked_features"]


def test_a_result_taken_today_in_india_counts_before_utc_midnight():
    """At 00:30 IST it is still yesterday in UTC; today's result must not be 'future'."""
    utc_today = date(2026, 12, 9)
    found = lr.lab_findings([_r("hba1c", 8.0, "2026-12-10")], today=utc_today)
    assert found["conditions"] == ["diabetes_type2"]
    assert lr.lab_findings([_r("hba1c", 8.0, "2026-12-12")], today=utc_today)["conditions"] == []
