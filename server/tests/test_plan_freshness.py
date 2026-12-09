"""A plan says when the person's health has moved on since it was made."""
import re
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from services.plan_freshness import changes, health_snapshot

BASE = {"medical_history": ["asthma"], "current_medications": [], "allergies": [],
        "pregnancy_status": None, "vikriti_dominant": "vata", "dominant_dosha": "vata",
        "agni_type": "vishama", "ama_indicator": "low", "ojas_level": "good",
        "weight_kg": 70, "injuries_or_limitations": []}


def test_an_unchanged_profile_is_not_stale():
    assert changes("diet", health_snapshot(BASE), health_snapshot(dict(BASE))) == []


def test_a_new_diagnosis_makes_every_plan_stale():
    now = health_snapshot({**BASE, "medical_history": ["asthma", "diabetes"]})
    for f in ("diet", "gym", "yoga", "routine", "panchakarma", "remedies", "medicines"):
        assert "conditions" in changes(f, health_snapshot(BASE), now)


def test_a_vikriti_shift_does_not_touch_gym():
    now = health_snapshot({**BASE, "vikriti_dominant": "pitta"})
    assert changes("gym", health_snapshot(BASE), now) == []
    assert changes("diet", health_snapshot(BASE), now) == ["vikriti"]


def test_weight_moves_diet_only_in_two_kilo_steps():
    then = health_snapshot(BASE)
    assert changes("diet", then, health_snapshot({**BASE, "weight_kg": 70.6})) == []
    assert changes("diet", then, health_snapshot({**BASE, "weight_kg": 66})) == ["weight_bucket"]
    assert changes("yoga", then, health_snapshot({**BASE, "weight_kg": 60})) == []


def test_spelling_of_the_same_condition_is_not_a_change():
    then = health_snapshot({**BASE, "medical_history": ["Diabetes"]})
    assert changes("diet", then, health_snapshot({**BASE, "medical_history": ["diabetes_type2"]})) == []


def test_a_plan_without_a_snapshot_is_never_called_stale():
    assert changes("diet", None, health_snapshot(BASE)) is None


def test_an_input_the_plan_was_not_given_is_not_a_change():
    """The holistic job's profile is slimmer than a per-feature route's."""
    slim = {k: v for k, v in BASE.items() if k != "injuries_or_limitations"}
    assert "injuries" not in health_snapshot(slim)
    assert changes("gym", health_snapshot(slim),
                   health_snapshot({**BASE, "injuries_or_limitations": ["knee"]})) == []


def test_every_plan_save_records_a_snapshot():
    root = Path(__file__).resolve().parents[1]
    for path in (root / "routes").glob("*.py"):
        src = path.read_text()
        for m in re.finditer(r"PlanHistoryDocument\(", src):
            call = src[m.start():src.index(")\n", m.start())]
            assert "health_snapshot=" in call, f"{path.name}: a plan saved without health_snapshot"
    src = (root / "services" / "chat_service.py").read_text()
    assert "health_snapshot=_health_snapshot(user_profile)" in src


def test_the_freshness_endpoint(mock_db, monkeypatch):
    from main import app
    from services.auth_service import create_access_token
    user = {"_id": "test-uuid-1234", "name": "T", "email": "t@ayura.com", "auth_provider": "local",
            "is_active": True, "is_admin": False, "is_verified": True, "onboarding_complete": True,
            "created_at": datetime.now(timezone.utc), "updated_at": datetime.now(timezone.utc),
            **{k: v for k, v in BASE.items() if k != "medical_history"},
            "medical_history": ["asthma", "hypertension"]}
    mock_db.users.find_one = AsyncMock(return_value=user)
    mock_db.user_preferences.find_one = AsyncMock(return_value={})
    then = health_snapshot(BASE)

    async def latest(q, *a, **k):
        return {"diet": {"_id": "d1", "health_snapshot": then},
                "yoga": {"_id": "y1"}}.get(q.get("plan_type"))
    mock_db.plan_history.find_one = latest
    client = TestClient(app, client=("198.51.100.230", 50000))
    client.cookies.set("ayura_access", create_access_token("test-uuid-1234", "t@ayura.com"))
    body = client.get("/api/plans/freshness").json()
    assert body["diet"]["stale"] is True and body["diet"]["changed_labels"] == ["your health conditions"]
    assert body["yoga"]["stale"] is False      # saved before snapshots: never flagged
    assert "gym" not in body                   # no plan, nothing to say


def test_a_lab_flag_moves_the_diet_and_a_rajasika_mind_moves_yoga():
    then = health_snapshot({**BASE, "lab_flags": [], "manasa_prakriti": None})
    now = health_snapshot({**BASE, "lab_flags": ["high_potassium"],
                           "manasa_prakriti": {"satva": 20, "rajas": 60, "tamas": 20}})
    assert changes("diet", then, now) == ["lab_flags"]
    assert changes("yoga", then, now) == ["manas"]
    assert changes("gym", then, now) == []


def test_a_new_season_and_a_later_gym_plan_are_changes_even_without_a_snapshot(mock_db):
    """Every plan from before snapshots existed was never called stale, so an autumn
    routine still said 'Sharad' and 'no gym plan yet' in winter with nothing to say so."""
    from datetime import timedelta
    from main import app
    from services.auth_service import create_access_token
    now = datetime.now(timezone.utc)
    user = {"_id": "test-uuid-1234", "name": "T", "email": "t@ayura.com", "auth_provider": "local",
            "is_active": True, "is_admin": False, "is_verified": True, "onboarding_complete": True,
            "created_at": now, "updated_at": now, **BASE}
    mock_db.users.find_one = AsyncMock(return_value=user)
    mock_db.user_preferences.find_one = AsyncMock(return_value={})
    old = now - timedelta(days=120)          # Ritus are two months: always another one
    docs = {"diet": {"_id": "d1", "generated_at": old},
            "routine": {"_id": "r1", "generated_at": now - timedelta(hours=2)},
            "gym": {"_id": "g1", "generated_at": now - timedelta(hours=1)},
            "yoga": {"_id": "y1", "generated_at": old},
            "panchakarma": {"_id": "p1", "generated_at": now}}

    async def latest(q, *a, **k):
        return docs.get(q.get("plan_type"))
    mock_db.plan_history.find_one = latest
    client = TestClient(app, client=("198.51.100.231", 50000))
    client.cookies.set("ayura_access", create_access_token("test-uuid-1234", "t@ayura.com"))
    body = client.get("/api/plans/freshness").json()
    assert body["diet"]["changed"] == ["season"]
    assert body["diet"]["season"]["built_for"] != body["diet"]["season"]["now"]
    assert body["routine"]["changed"] == ["gym_yoga"]       # same season, gym plan newer
    assert body["yoga"]["stale"] is False                   # yoga shows its own season notice
    assert body["panchakarma"]["stale"] is False and body["gym"]["stale"] is False
