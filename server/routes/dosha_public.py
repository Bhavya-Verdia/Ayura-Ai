"""
Ayura AI - the dosha test without an account

`/dosha-test` is the page search sends people to ("vata pitta kapha test", "free dosha
quiz no email"), and it used to end in a sign-up form: the quiz itself was behind a
login. This scores the same Prakriti answers with the same rule engine the signed-in
quiz uses, so the number a visitor sees here is the number their account will hold.

Nothing is stored and nothing is logged about the answers. There is no LLM call: the
Prakriti scores are rule-based on every path (`assess_dosha_with_llm` only writes the
narrative around them), so an anonymous visitor costs nothing billable. The default
per-IP rate limit applies.
"""

from fastapi import APIRouter
from pydantic import BaseModel

from schemas.user_schema import PhysicalTraitAnswers

router = APIRouter()


class DoshaPreviewRequest(BaseModel):
    physical_traits: PhysicalTraitAnswers


@router.post("/dosha-preview")
async def dosha_preview(req: DoshaPreviewRequest):
    from engine.dosha_analyzer import _rule_based_assessment, DOSHA_SCORING_VERSION

    # No symptoms, history or age: this is Prakriti only. Vikriti needs the symptom
    # list and the profile, which the signed-in quiz asks for next.
    result = _rule_based_assessment(
        req.physical_traits.model_dump(exclude_none=True), [],
    )
    return {
        "prakriti": result["prakriti"],
        "prakriti_dominant": result["prakriti_dominant"],
        "prakriti_secondary": result["prakriti_secondary"],
        "constitution_type": result["constitution_type"],
        "prakriti_classical_type": result.get("prakriti_classical_type"),
        "prakriti_classical_name": result.get("prakriti_classical_name"),
        "confidence": result["confidence"],
        "primary_gunas": result.get("primary_gunas", []),
        "contradictions": result.get("contradictions", []),
        "scoring_version": DOSHA_SCORING_VERSION,
    }
