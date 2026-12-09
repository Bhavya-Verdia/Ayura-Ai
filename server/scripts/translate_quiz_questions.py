"""Fill missing translations for the dosha quiz's own text.

`translate_ui.py` covers the `ui` section only. The quiz's questions live in
`quiz.trait.<id>`, its follow-ups in `quiz.clarify.<id>` and its symptoms in
`quiz.symptom.<id>`, so a locale can be filled question by question (see
`localiseQuestions` in client/src/pages/doshaQuiz/questions.js). The English comes
from the instrument, data/knowledge_base/dosha_instrument.json. Only ids missing
from a locale are translated; nothing already there is touched.

    python scripts/translate_quiz_questions.py            # every language
    python scripts/translate_quiz_questions.py kn ta      # some

Read what it writes: this is a self-report instrument, so a mistranslated option
changes someone's answer, not just a label.
"""
import asyncio
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.translate_diet_view import LANGS, translate  # noqa: E402

ROOT = Path(__file__).resolve().parents[2] / "client" / "src"
LOCALES = ROOT / "locales"


QUIZ_SYSTEM = (
    "You translate a self-report questionnaire in an Ayurvedic health app. Each question "
    "asks about the reader's own lifelong tendencies; each option is an answer the reader "
    "picks about themselves, so keep options in the first person or as plain descriptions, "
    "exactly as the English does. Translate the meaning faithfully: a reader's answer "
    "depends on it. Never add the words Vata, Pitta, Kapha, Sattva, Rajas or Tamas where "
    "the English does not have them: the options deliberately hide which dosha they score. "
    "Where the language marks the speaker's gender in verbs or adjectives, choose a "
    "gender-neutral phrasing. Keep the '—' marks. Return only JSON.")


# The script each language is written in. A first run put Arabic, Chinese, Korean
# and Cyrillic letters inside Tamil words, and Russian inside a Chinese label.
_SCRIPT = {"hi": "DEVANAGARI", "sa": "DEVANAGARI", "kn": "KANNADA", "ta": "TAMIL",
           "zh": "CJK", "es": "LATIN", "fr": "LATIN", "de": "LATIN"}
# Hindi words that never occur in Sanskrit. The first run wrote about fifty of the
# Sanskrit strings in Hindi.
_HINDI = re.compile(r"(?<![\u0900-\u097f])(है|हैं|में|की|का|को|होती|होता|होते|पसंद|लगता|लगती|"
                    r"करते|करता|नहीं|और|से|पर|जाते|जाती|रहती|रहते)(?![\u0900-\u097f])|ड़|ढ़")


def in_script(lang: str):
    """A check for `translate`: every letter is in the language's own script.
    Indian-language strings may keep Latin letters (units, "8+ hours")."""
    want = _SCRIPT[lang]

    def check(text: str) -> bool:
        for c in text:
            if not c.isalpha():
                continue
            name = unicodedata.name(c, "")
            if want in name or (want != "LATIN" and "LATIN" in name):
                continue
            if want == "CJK" and "FULLWIDTH" in name:
                continue
            return False
        return not (lang == "sa" and _HINDI.search(text))
    return check


_EXTRA = {
    "sa": (" Write classical Sanskrit, never Hindi: Sanskrit verb forms (अस्मि, भवति, "
           "करोमि), Sanskrit case endings, no Hindi words such as है, में, की, का, और, नहीं. "
           "Coffee is काफी-पेयम्, never कफ (which means phlegm)."),
}


def english() -> dict[str, dict]:
    """English for every quiz string, by locale section."""
    from engine import dosha_instrument as inst
    out: dict[str, dict] = {"trait": {}, "clarify": {}, "symptom": {}}
    data = inst.instrument()
    for section, questions in (("trait", data["traits"]), ("clarify", data["clarify"])):
        for t in questions:
            out[section][f"{t['id']}.q"] = t["question"]
            out[section][f"{t['id']}.hint"] = t["hint"]
            for o in t["options"]:
                out[section][f"{t['id']}.opt.{o['value']}.label"] = o["label"]
                out[section][f"{t['id']}.opt.{o['value']}.desc"] = o["desc"]
    for s in data["symptoms"]:
        out["symptom"][f"{s['id']}.label"] = s["label"]
        out["symptom"][f"{s['id']}.desc"] = s["desc"]
    return out


def missing(section: dict, en: dict) -> dict:
    """English strings whose id has no entry in this locale section."""
    return {k: v for k, v in en.items() if k.split(".")[0] not in section}


async def main(langs):
    en = english()
    for lang in langs:
        path = LOCALES / f"{lang}.json"
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
        quiz = data.setdefault("quiz", {})
        todo = {f"{sec}.{k}": v for sec in en
                for k, v in missing(quiz.setdefault(sec, {}), en[sec]).items()}
        if not todo:
            continue
        got = await translate(lang, todo, system=QUIZ_SYSTEM + _EXTRA.get(lang, ""), check=in_script(lang))
        # An id is written only when every one of its strings came back, so a
        # question is never half translated.
        ids = {".".join(k.split(".")[:2]) for k in todo}
        complete = {i for i in ids if all(k in got for k in todo if k.startswith(i + "."))}
        for key, text in got.items():
            sec_id = ".".join(key.split(".")[:2])
            if sec_id not in complete:
                continue
            node = quiz
            parts = key.split(".")
            for p in parts[:-1]:
                node = node.setdefault(p, {})
            node[parts[-1]] = text
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + ("\n" if raw.endswith("\n") else ""),
                        encoding="utf-8")
        print(f"{lang}: {len(complete)}/{len(ids)} items")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or list(LANGS)))
