"""The dosha test without an account must score exactly as the signed-in quiz does.

A visitor's answers are carried into their account after sign-up, so a preview that
disagreed with the stored result would tell someone they are Vata and then hand them a
Pitta plan.
"""
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from engine.dosha_analyzer import _rule_based_assessment
from main import app

TRAITS = {
    "body_frame": "vata", "skin": "vata+pitta", "digestion": "pitta", "sleep": "vata",
    "temperature": "vata", "hair": "vata", "energy": "pitta", "stress_response": "vata",
    "memory": "pitta", "decision_making": "vata", "speech": "vata",
    "emotional_nature": "kapha", "eating_habits": "vata", "walk_pace": "vata",
    "anger_style": "pitta", "agni_type": "vata", "stool_pattern": "vata",
    "eye_quality": "pitta", "voice_quality": "vata", "nadi_rhythm": "vata",
    "mutra_pattern": "pitta", "temperature_check": "vata",
}


@pytest.fixture
def client():
    yield TestClient(app)


def test_preview_needs_no_account_and_matches_the_engine(client):
    r = client.post("/api/public/dosha-preview", json={"physical_traits": TRAITS})
    assert r.status_code == 200, r.text
    body = r.json()
    expected = _rule_based_assessment(TRAITS, [])
    assert body["prakriti"] == expected["prakriti"]
    assert body["prakriti_dominant"] == expected["prakriti_dominant"] == "vata"
    assert sum(body["prakriti"].values()) == 100


def test_preview_calls_no_llm(client):
    with patch("ai.llm_client.llm_client.generate") as gen:
        r = client.post("/api/public/dosha-preview", json={"physical_traits": TRAITS})
    assert r.status_code == 200
    gen.assert_not_called()


def test_preview_rejects_an_incomplete_or_malformed_answer_set(client):
    missing = {k: v for k, v in TRAITS.items() if k != "body_frame"}
    assert client.post("/api/public/dosha-preview", json={"physical_traits": missing}).status_code == 422
    bad = {**TRAITS, "skin": "vata; drop table"}
    assert client.post("/api/public/dosha-preview", json={"physical_traits": bad}).status_code == 422


def test_preview_returns_no_vikriti():
    # Vikriti needs symptoms and the profile. Showing one computed from nothing
    # would be a reading of the current state the visitor never gave us.
    import routes.dosha_public as mod
    import inspect
    src = inspect.getsource(mod.dosha_preview)
    assert '"vikriti' not in src
