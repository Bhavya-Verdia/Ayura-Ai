"""Fill missing translations for the dosha quiz's own questions (locale `quiz.trait`).

`translate_ui.py` covers the `ui` section only; the quiz's questions live in
`quiz.trait.<id>` so a locale can be filled question by question (see
`localiseQuestions` in client/src/pages/doshaQuiz/questions.js). The English comes
from the instrument, data/knowledge_base/dosha_instrument.json. This fills any
question id given that is missing from a locale, and nothing else.

    python scripts/translate_quiz_questions.py free_time food_choice ...

Read what it writes: this is a self-report instrument, so a mistranslated option
changes someone's answer, not just a label.
"""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.translate_diet_view import LANGS, translate  # noqa: E402

ROOT = Path(__file__).resolve().parents[2] / "client" / "src"
LOCALES = ROOT / "locales"


def english(ids: list[str]) -> dict:
    from engine import dosha_instrument as inst
    by_id = {t["id"]: t for t in inst.traits()}
    out = {}
    for qid in ids:
        t = by_id[qid]
        out[f"{qid}.q"] = t["question"]
        out[f"{qid}.hint"] = t["hint"]
        for o in t["options"]:
            out[f"{qid}.opt.{o['value']}.label"] = o["label"]
            out[f"{qid}.opt.{o['value']}.desc"] = o["desc"]
    return out


async def main(ids):
    en = english(ids)
    for lang in LANGS:
        path = LOCALES / f"{lang}.json"
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
        traits = data.setdefault("quiz", {}).setdefault("trait", {})
        todo = {k: v for k, v in en.items() if k.split(".")[0] not in traits}
        if not todo:
            continue
        got = await translate(lang, todo)
        for key, text in got.items():
            node = traits
            parts = key.split(".")
            for p in parts[:-1]:
                node = node.setdefault(p, {})
            node[parts[-1]] = text
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + ("\n" if raw.endswith("\n") else ""),
                        encoding="utf-8")
        print(f"{lang}: {len(got)}/{len(todo)}")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
