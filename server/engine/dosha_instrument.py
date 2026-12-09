"""The Prakriti instrument, read from its one definition.

`data/knowledge_base/dosha_instrument.json` holds every question the dosha assessment
asks and how each answer is scored. The quiz screens get their copy of it from
`client/src/pages/doshaQuiz/instrument.generated.js`, which
`scripts/build_dosha_instrument.py` writes from the same file, so the questions asked
and the weights applied cannot drift apart.

Before this, the questions lived in the frontend and the weights here, and a test parsed
the JSX to compare them. The frontend also kept its own hand-copied "how much this
answer counts" labels, and they had drifted: the pulse question read "Strong" at a
weight of 0.8, and the five newer Manas questions had no label at all.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "data" / "knowledge_base" / "dosha_instrument.json"

# Weight → the label the result screen shows beside each answer. Derived, never typed.
_TIERS = ((1.8, "Primary"), (1.5, "Strong"), (0.9, "Moderate"), (0.0, "Secondary"))


@lru_cache(maxsize=1)
def instrument() -> dict:
    return json.loads(PATH.read_text(encoding="utf-8"))


def traits() -> list[dict]:
    return instrument()["traits"]


def trait_weights() -> dict[str, float]:
    return {t["id"]: t["weight"] for t in traits() if "weight" in t}


def body_traits() -> tuple[str, ...]:
    return tuple(t["id"] for t in traits() if t.get("body_mind") == "body")


def mind_traits() -> tuple[str, ...]:
    return tuple(t["id"] for t in traits() if t.get("body_mind") == "mind")


def consistency_checks() -> dict[str, str]:
    return {t["id"]: t["consistency_of"] for t in traits() if "consistency_of" in t}


def deha_ids() -> tuple[str, ...]:
    return tuple(t["id"] for t in traits() if t["block"] == "deha")


def manas_ids() -> tuple[str, ...]:
    return tuple(t["id"] for t in traits() if t["block"] == "manas")


def symptom_ids() -> tuple[str, ...]:
    return tuple(s["id"] for s in instrument()["symptoms"])


def priority_label(trait: dict) -> str | None:
    if trait["block"] == "manas":
        return "Manasa"
    if "weight" not in trait:
        return None
    return next(label for floor, label in _TIERS if trait["weight"] >= floor)
