"""
The Prakriti instrument is defined once, and everything that asks or scores it reads
that definition.

Prakriti is the root input to every engine in this app, so a trait the quiz stops
asking, or one the scorer stops weighting, propagates everywhere and shows up nowhere:
an unasked trait is simply absent from the answers.

Until 2026-12 the questions were authored in the frontend and the weights in
`engine/dosha_analyzer.py`, and this file parsed JSX to compare them. Now both come
from `data/knowledge_base/dosha_instrument.json`: the scorer loads its weights from
it, and `client/src/pages/doshaQuiz/instrument.generated.js` is written from it by
`scripts/build_dosha_instrument.py`. These tests hold the JSON internally consistent,
the generated file in sync, and the request schema and other symptom lists in step.

`dosha_profiles.json` once carried a superseded 20-item instrument nothing read, and
comparing it against the weights produced a convincing false scoring bug. Two tests
below keep it from returning.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

from engine import dosha_instrument as inst
from engine.dosha_analyzer import (
    DOSHA_SCORING_VERSION, _CONSISTENCY_CHECKS, _MENTAL_TRAITS, _PHYSICAL_TRAITS,
    _SYMPTOM_DOSHA_WEIGHTS, _TRAIT_WEIGHTS,
)
from schemas.user_schema import PhysicalTraitAnswers

_SERVER = Path(__file__).resolve().parent.parent
_CLIENT = _SERVER.parent / "client" / "src" / "pages"
_ANSWERS = {"dosha": {"vata", "pitta", "kapha"}, "agni": {"vata", "pitta", "kapha", "sama"},
            "guna": {"satva", "rajas", "tamas"}}


def test_the_scorer_reads_its_weights_from_the_instrument():
    assert _TRAIT_WEIGHTS == inst.trait_weights()
    assert len(_TRAIT_WEIGHTS) == 21


def test_ids_are_unique_and_every_trait_is_well_formed():
    traits = inst.traits()
    ids = [t["id"] for t in traits]
    assert len(ids) == len(set(ids)), "duplicate question id"
    for t in traits:
        assert t["block"] in ("deha", "manas"), t["id"]
        assert t["display_name"] and t["question"] and t["hint"], t["id"]
        values = [o["value"] for o in t["options"]]
        assert len(values) == len(set(values)) and set(values) == _ANSWERS[t["answers"]], t["id"]
        if t["block"] == "manas":
            assert "weight" not in t and t["answers"] == "guna", t["id"]
        else:
            # A Deha question either scores or re-asks one that does; never neither.
            assert ("weight" in t) != ("consistency_of" in t), t["id"]


def test_the_body_mind_split_uses_only_scored_traits():
    """`_PHYSICAL_TRAITS`/`_MENTAL_TRAITS` decide the body-versus-mind dominance split."""
    assert set(_PHYSICAL_TRAITS) | set(_MENTAL_TRAITS) <= set(_TRAIT_WEIGHTS)
    assert not set(_PHYSICAL_TRAITS) & set(_MENTAL_TRAITS)
    assert len(_PHYSICAL_TRAITS) == 12 and len(_MENTAL_TRAITS) == 6


def test_the_consistency_probes_shadow_a_scored_trait():
    assert _CONSISTENCY_CHECKS == {"temperature_check": "temperature"}
    for source in _CONSISTENCY_CHECKS.values():
        assert source in _TRAIT_WEIGHTS


def test_the_request_schema_accepts_exactly_the_deha_questions():
    """A question the schema does not declare would be dropped on save."""
    assert set(PhysicalTraitAnswers.model_fields) == set(inst.deha_ids())


def test_unknown_manas_answers_are_dropped_not_scored():
    from schemas.user_schema import DoshaAssessmentRequest
    traits = {t: "vata" for t, f in PhysicalTraitAnswers.model_fields.items() if f.is_required()}
    r = DoshaAssessmentRequest(physical_traits=traits,
                               manasa_traits={"mind_clarity": "satva", "made_up": "tamas"})
    assert r.manasa_traits == {"mind_clarity": "satva"}


def test_the_generated_quiz_module_is_in_sync():
    out = subprocess.run([sys.executable, str(_SERVER / "scripts" / "build_dosha_instrument.py"),
                          "--check"], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr


def test_the_quiz_reads_the_generated_module_and_authors_no_questions():
    """The old hand-written arrays must not come back beside the generated ones."""
    for name in ("doshaQuiz/questions.js", "doshaQuiz/doshaDisplay.js"):
        text = (_CLIENT / name).read_text(encoding="utf-8")
        assert "instrument.generated" in text, name
        assert not re.search(r"export const (TRAIT_QUESTIONS|SYMPTOM_CLUSTERS|CLARIFY_QUESTIONS"
                             r"|MANASA_TRAIT_IDS|TRAIT_PRIORITY_LABEL|TRAIT_DISPLAY_NAMES)\b", text), name


def test_every_symptom_the_app_offers_is_one_the_scorer_knows():
    """Onboarding and the weekly check-in offer shorter symptom lists of their own."""
    known = set(inst.symptom_ids())
    assert set(_SYMPTOM_DOSHA_WEIGHTS) == known - {"feeling_balanced"}
    for page in ("Onboarding.jsx", "CheckIn.jsx"):
        text = (_CLIENT / page).read_text(encoding="utf-8")
        block = re.search(r"const (?:QUICK_)?SYMPTOMS = \[(.*?)\n\]", text, re.S).group(1)
        offered = set(re.findall(r"id:\s*'([a-z_]+)'", block))
        assert offered and offered <= known, f"{page}: {sorted(offered - known)}"


def test_priority_labels_follow_the_weights():
    """The result screen's "Primary/Strong/..." label is derived from the weight. When
    it was typed by hand the pulse question read "Strong" at 0.8."""
    labels = {t["id"]: inst.priority_label(t) for t in inst.traits()}
    assert labels["nadi_rhythm"] == "Secondary"
    assert labels["body_frame"] == "Primary"
    assert labels["mind_clarity"] == "Manasa"


def test_a_consistency_probe_is_never_scored_as_a_trait():
    """The probe duplicates a trait deliberately. Weighting it too would count that
    trait twice and quietly double its influence on the result."""
    doubled = sorted(set(_CONSISTENCY_CHECKS) & set(_TRAIT_WEIGHTS))
    assert not doubled, f"consistency probes also carry scoring weight: {doubled}"


def test_the_superseded_instrument_is_not_back():
    """`dosha_profiles.json` held a 20-item instrument under `doshaQuizQuestions` that
    nothing read, and reading it produced a convincing false positive. If it returns,
    this fails before it can mislead anyone again."""
    profiles = json.loads(
        (Path(__file__).resolve().parent.parent / "data" / "knowledge_base"
         / "dosha_profiles.json").read_text(encoding="utf-8"))
    assert "doshaQuizQuestions" not in profiles, (
        "the dead question set is back in dosha_profiles.json — the live instrument "
        "is data/knowledge_base/dosha_instrument.json"
    )
    assert set(profiles) == {"doshas"}


def test_the_seeder_no_longer_writes_the_dead_collection():
    """Asserted on the write itself, not on the name. The name still appears in
    `seed_db.py` in a comment explaining why the write is gone, so a test that merely
    grepped for the string would pass whether or not the write came back."""
    seeder = (Path(__file__).resolve().parent.parent / "scripts"
              / "seed_db.py").read_text(encoding="utf-8")
    writes = re.findall(r'db\[\s*["\']([a-z_]+)["\']\s*\]\s*\.\s*(?:insert_many|insert_one)',
                        seeder)
    assert "dosha_quiz_questions" not in writes, (
        f"the dead collection is being seeded again; writes found: {sorted(set(writes))}")


def test_the_weights_are_differentiated_not_flat():
    """The whole point of a weight table is that traits carry different Prakriti
    signal. A table that has drifted to uniform would score, pass every test above,
    and quietly throw away the clinical judgement encoded in it."""
    weights = set(_TRAIT_WEIGHTS.values())
    assert len(weights) > 3, f"weights have collapsed toward uniform: {sorted(weights)}"
    assert max(_TRAIT_WEIGHTS.values()) / min(_TRAIT_WEIGHTS.values()) >= 2


def test_the_prakriti_study_is_in_the_vaidya_packet():
    """The instrument's clinical accuracy is the one thing no test here can establish,
    so it belongs in the document that goes to the BAMS. Left out, it is an open
    question nobody owns; written down with a protocol, it is a bookable task."""
    packet = (Path(__file__).resolve().parent.parent / "data" / "golden"
              / "vaidya_reviewer_packet.md").read_text(encoding="utf-8")
    assert "Prakriti instrument validation" in packet
    # The protocol's load-bearing detail: an unblinded assessment measures agreement
    # with a suggestion and cannot be re-run.
    assert "without seeing the app's output" in packet
    # And the figures must come from the scorer, not be typed into the prose.
    assert f"currently {DOSHA_SCORING_VERSION}" in packet


def test_every_language_translates_every_quiz_question():
    """A self-report instrument is only as accurate as the reader's understanding of
    it. Until 2026-12, six of the eight languages had 5 of 32 questions translated, so
    a Kannada or Tamil speaker answered a mostly English quiz. The screen falls back to
    English silently, so only this test notices."""
    from scripts.translate_quiz_questions import in_script
    locales = _SERVER.parent / "client" / "src" / "locales"
    data = inst.instrument()
    for lang in ("hi", "kn", "ta", "sa", "es", "fr", "de", "zh"):
        quiz = json.loads((locales / f"{lang}.json").read_text(encoding="utf-8"))["quiz"]
        check = in_script(lang)
        for section, items in (("trait", data["traits"]), ("clarify", data["clarify"])):
            for t in items:
                got = quiz[section].get(t["id"])
                assert got and got.get("q") and got.get("hint"), f"{lang}: {section}.{t['id']}"
                for o in t["options"]:
                    opt = got["opt"][o["value"]]
                    assert opt.get("label") and opt.get("desc"), f"{lang}: {t['id']}.{o['value']}"
                    assert check(opt["label"]) and check(opt["desc"]), f"{lang}: {t['id']}.{o['value']}"
        for s in data["symptoms"]:
            got = quiz["symptom"].get(s["id"])
            assert got and got.get("label") and got.get("desc"), f"{lang}: symptom.{s['id']}"
