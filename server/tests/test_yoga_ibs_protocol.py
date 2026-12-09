"""IBS is Grahani, not constipation.

The canonical key every IBS patient carries (`ibs`) reached the constipation
protocol, which leads with Kapalabhati and Bhastrika and rapid abdominal
pumping, the opposite of what a diarrhoea-predominant gut needs. The IBS /
Grahani protocol was reachable only through rarer aliases."""
from services.yoga_plan_engine import _PROTOCOL_MAP


def test_every_ibs_spelling_reaches_the_ibs_protocol():
    for key in ("ibs", "irritable_bowel", "irritable_bowel_syndrome", "ibs_d", "ibs_c", "grahani"):
        assert _PROTOCOL_MAP[key]["id"] == "ibs_specific_protocol", key


def test_the_ibs_protocol_does_not_prescribe_forceful_breathing():
    proto = _PROTOCOL_MAP["ibs"]
    assert "bellows_breath" in proto["avoid_pranayama_ids"]
    assert not {"bellows_breath", "skull_shining"} & set(proto["priority_pranayama_ids"])


def test_constipation_still_has_its_own_protocol():
    assert _PROTOCOL_MAP["constipation"]["id"] == "constipation_protocol"
