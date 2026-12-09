"""Fill missing translations for the dosha quiz's own questions (locale `quiz.trait`).

`translate_ui.py` covers the `ui` section only; the quiz's questions live in
`quiz.trait.<id>` so a locale can be filled question by question (see
`localiseQuestions` in client/src/pages/doshaQuiz/questions.js). This fills any
question id that is in questions.js and missing from a locale, and nothing else.

    python scripts/translate_quiz_questions.py free_time food_choice ...

Read what it writes: this is a self-report instrument, so a mistranslated option
changes someone's answer, not just a label.
"""
import asyncio
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.translate_diet_view import LANGS, translate  # noqa: E402

ROOT = Path(__file__).resolve().parents[2] / "client" / "src"
LOCALES = ROOT / "locales"


def english(ids: list[str]) -> dict:
    js = (ROOT / "pages" / "doshaQuiz" / "questions.js").read_text()
    out = {}
    for qid in ids:
        block = js[js.index(f"id: '{qid}'"):]
        block = block[:block.index("],") + 2]
        out[f"{qid}.q"] = re.search(r"question: '((?:[^'\\]|\\.)*)'", block).group(1).replace("\\'", "'")
        out[f"{qid}.hint"] = re.search(r"hint: '((?:[^'\\]|\\.)*)'", block).group(1).replace("\\'", "'")
        for value, label, desc in re.findall(
                r"value: '(\w+)', label: '((?:[^'\\]|\\.)*)', desc: '((?:[^'\\]|\\.)*)'", block):
            out[f"{qid}.opt.{value}.label"] = label.replace("\\'", "'")
            out[f"{qid}.opt.{value}.desc"] = desc.replace("\\'", "'")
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
