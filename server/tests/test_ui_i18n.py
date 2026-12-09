"""Every locale holds the app's screen strings (`ui`) in the same shape as English.

`client/scripts/i18n-strings.mjs` writes en.json's `ui` from the `tr()` and `<Trans>`
calls in the source (and `npm run lint` fails if it is stale); `scripts/translate_ui.py`
fills the other eight. A translation that loses a {{placeholder}} prints the raw
braces, and one that loses a <0>…</0> tag drops a link or the bold word, so both are
checked for every string in every locale.
"""
import json
import re
from pathlib import Path

import pytest

LOCALES = Path(__file__).resolve().parents[2] / "client" / "src" / "locales"
LANGS = ("hi", "kn", "ta", "sa", "es", "fr", "de", "zh")
_PH = re.compile(r"\{\{\s*(\w+)\s*\}\}")
_TAG = re.compile(r"</?\d+/?>")


def _flat(tree, prefix=""):
    out = {}
    for k, v in tree.items():
        if isinstance(v, dict):
            out.update(_flat(v, f"{prefix}{k}."))
        else:
            out[f"{prefix}{k}"] = v
    return out


EN = _flat(json.loads((LOCALES / "en-ui.json").read_text())["ui"])


def test_english_is_not_empty():
    assert len(EN) > 1500


@pytest.mark.parametrize("lang", LANGS)
def test_every_string_is_translated(lang):
    got = _flat(json.loads((LOCALES / f"{lang}.json").read_text()).get("ui") or {})
    missing = sorted(set(EN) - set(got))
    # A handful may fall back to English; more than that is a translation run not done.
    assert len(missing) <= 10, f"{lang}: {len(missing)} missing, e.g. {missing[:5]}"
    assert not set(got) - set(EN), f"{lang}: keys English no longer has"


@pytest.mark.parametrize("lang", LANGS)
def test_placeholders_and_tags_survive(lang):
    got = _flat(json.loads((LOCALES / f"{lang}.json").read_text()).get("ui") or {})
    bad = [k for k, v in got.items()
           if set(_PH.findall(v)) != set(_PH.findall(EN[k]))
           or sorted(_TAG.findall(v)) != sorted(_TAG.findall(EN[k]))]
    assert not bad, f"{lang}: {bad[:5]}"


@pytest.mark.parametrize("lang", ("hi", "sa"))
def test_vegetarian_is_never_vegan(lang):
    got = _flat(json.loads((LOCALES / f"{lang}.json").read_text()).get("ui") or {})
    for k, v in got.items():
        if "vegetarian" in EN[k].lower() and "vegan" not in EN[k].lower():
            assert "वीगन" not in v, (k, v)


def test_no_english_value_is_spliced_into_a_sentence():
    """A sentence assembled from English words picked by a condition ("{{value}}" =
    "suggestions", "were") cannot be translated: the words stay English. Plurals are
    written as two whole sentences instead."""
    src = Path(__file__).resolve().parents[2] / "client" / "src"
    spliced = re.compile(r"(?:tr\('ui|<Trans )[^;]*?\b\w+: [^,}]*\? '[A-Za-z][^'(]*' : '[^']*'")
    hits = [f"{p.relative_to(src)}: {m.group(0)[-80:]}"
            for p in src.rglob("*.js*") for m in spliced.finditer(p.read_text())
            if "style={{" not in m.group(0)]
    assert not hits, hits[:5]


def test_no_element_is_passed_as_a_translation_value():
    """`values` are interpolated as text. An element passed there (a badge, an icon, a
    fragment holding the gains list or the ghee ladder's last day) is dropped from the
    screen without an error: put elements in `components`, or outside the string."""
    src = Path(__file__).resolve().parents[2] / "client" / "src"
    vals = re.compile(r"values=\{\{(.*?)\}\}\s*(?:components|/>)", re.S)
    hits = [f"{p.relative_to(src)}: {m.group(1)[:80]}"
            for p in src.rglob("*.jsx") for m in vals.finditer(p.read_text())
            if re.search(r"<[A-Za-z>]", m.group(1))]
    assert not hits, hits[:5]


_OF = re.compile(r"\{\{(\w+)\}\}(?:</?\d>)?\s+of\s+(?:<\d>)?\{\{(\w+)\}\}")


@pytest.mark.parametrize("lang", ("hi", "kn", "ta", "sa"))
def test_a_count_of_a_total_keeps_its_order(lang):
    """"{{done}} of {{planned}}" is translated in English word order often enough: the
    English "of" left in place, or Hindi "{{done}} में से {{planned}}", which says
    "{{planned}} out of {{done}}" — ten of twelve sessions read as twelve of ten."""
    got = _flat(json.loads((LOCALES / f"{lang}.json").read_text()).get("ui") or {})
    bad = []
    for k, en in EN.items():
        m, v = _OF.search(en), got.get(k, "")
        if not m:
            continue
        a, b = (f"{{{{{x}}}}}" for x in m.groups())
        if re.search(r"\}\}(?:</?\d>)?\s+of\s", v):
            bad.append((k, v))
        elif lang == "hi" and re.search(re.escape(a) + r"(?:</?\d>)?\s*में से\s*(?:<\d>)?" + re.escape(b), v):
            bad.append((k, v))
    assert not bad, bad[:5]


def test_prakriti_is_never_a_legal_constitution():
    """Hindi, Sanskrit and Kannada translated 'constitution' (Prakriti, the body-mind
    type) as संविधान / ಸಂವಿಧಾನ — the word for a country's constitution — in 34
    strings, including the dosha test's own result screen."""
    import json
    from pathlib import Path
    locales = Path(__file__).resolve().parents[2] / "client" / "src" / "locales"
    for lang, word in (("hi", "संविधान"), ("sa", "संविधान"), ("kn", "ಸಂವಿಧಾನ")):
        text = (locales / f"{lang}.json").read_text(encoding="utf-8")
        assert word not in text, f"{lang}.json still calls Prakriti a legal constitution"
