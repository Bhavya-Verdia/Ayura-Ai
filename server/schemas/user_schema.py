"""
Ayura AI - Pydantic Schemas for User Profile

Core user profile fields — collected during onboarding and shared across all features.
Feature-specific goals and preferences live in schemas/preferences_schema.py.
"""

from pydantic import BaseModel, ConfigDict, Field, field_validator
from typing import Optional
from datetime import datetime

from engine.dosha_instrument import manas_ids


class UserDocument(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    id: str = Field(alias="_id")
    email: str
    password_hash: Optional[str] = None
    name: str = "User"
    avatar_url: Optional[str] = None
    auth_provider: str = "local"
    google_id: Optional[str] = None
    github_id: Optional[str] = None
    phone_number: Optional[str] = None
    is_verified: bool = False
    is_admin: bool = False
    gender: Optional[str] = None
    age: Optional[int] = None
    height_cm: Optional[float] = None
    weight_kg: Optional[float] = None
    bmi: Optional[float] = None
    bmi_category: Optional[str] = None

    # ── Dosha Profile ──────────────────────────────────────────────────────────
    dosha_scores: Optional[dict] = None
    dominant_dosha: Optional[str] = None
    secondary_dosha: Optional[str] = None
    dosha_confidence: Optional[int] = None          # 0-100 — set after quiz
    prakriti_locked: bool = False                   # True after first Prakriti assessment — Prakriti is lifelong per Charaka
    dosha_assessed_at: Optional[datetime] = None    # last full assessment (first or retake), for the 14-day validation card
    prakriti_full_retake_used: bool = False         # the one unlocked retake has been spent
    # Which scoring algorithm produced the stored Prakriti. Lets a corrected
    # scorer identify results it should offer to recompute, without which a
    # locked constitution is permanent — see DOSHA_SCORING_VERSION.
    dosha_scoring_version: Optional[int] = None
    # The quiz answers themselves, kept so a future scoring correction is a
    # backfill instead of asking every user to sit the quiz again. The v1 bug
    # was unfixable for existing users precisely because only outputs were kept.
    dosha_raw_answers: Optional[dict] = None

    # ── Vikriti (current imbalance — separate from constitutional Prakriti) ──
    vikriti_scores: Optional[dict] = None           # {"vata": 70, "pitta": 25, "kapha": 5}
    vikriti_dominant: Optional[str] = None          # primary current imbalance
    vikriti_secondary: Optional[str] = None         # second-highest current imbalance (for dual types)
    dosha_constitution_type: Optional[str] = None   # "vata_pitta", "tridoshic", etc.
    dosha_explanation: Optional[str] = None         # LLM plain-English explanation
    dosha_immediate_focus: Optional[str] = None     # what plans should target now
    dosha_key_signals: Optional[list[str]] = None   # top signals leading to this result
    last_vikriti_checkin: Optional[datetime] = None  # when the weekly check-in was last submitted
    last_plan_feedback: Optional[datetime] = None    # when plan feedback was last submitted
    last_dosha_validation: Optional[datetime] = None # when the 14-day plan validation was last submitted
    checkin_count: int = 0                           # total weekly check-ins — used to evolve confidence
    vikriti_history: Optional[list[dict]] = None    # last 12 weekly snapshots [{scores, dominant, ts}]
    plan_not_working_streak: int = 0                # consecutive "not improving" plan feedbacks
    dosha_contradictions: Optional[list[str]] = None  # conflicts detected between trait groups
    dosha_unmapped_conditions: Optional[list[str]] = None  # reported conditions with no dosha mapping
    primary_gunas: Optional[list[str]] = None          # dominant Gunas (Charaka Sutrasthana 1.59-61)
    manas_prakriti: Optional[str] = None               # mental constitution with Guna tendency (LLM text)
    manasa_prakriti: Optional[dict] = None             # Triguna scores: {satva,rajas,tamas,dominant_guna,label,description}
    prakriti_classical_type: Optional[str] = None      # one of 7 Sapta Prakriti types
    prakriti_classical_name: Optional[str] = None      # human-readable classical name
    ama_indicator: Optional[str] = None                # none | mild | moderate | high
    agni_type: Optional[str] = None                    # sama | vata (vishama) | pitta (tikshna) | kapha (manda)
    ojas_score: Optional[int] = None                   # 0-100 — Ojas vitality score (Charaka Chikitsa 24)
    ojas_level: Optional[str] = None                   # high | medium | low
    disease_stages: Optional[dict] = None              # {condition_id: {duration, trajectory, kriya_kala}}
    koshtha: Optional[str] = None                      # krura | sama | mridu — bowel tendency (CS Kalpa 1); determines Virechana drug strength
    # Rajaswala (active menstruation). Collected on the weekly check-in for female
    # users, where it nudged the Pitta score and was then DISCARDED — it was a
    # request field only, on no document, so `user.model_dump()` could not carry it
    # and no plan engine could read it. `contraindication_matrix.menstruation` blocks
    # Vamana, strong Virechana and Raktamokshana; it was the one entry in that matrix
    # nothing read. Persisted with the moment it was observed because unlike Koshtha
    # or Agni this state expires — see `_MENSTRUAL_OBSERVATION_DAYS`.
    menstrual_phase: Optional[bool] = None
    menstrual_phase_at: Optional[datetime] = None       # when the flag above was reported

    # ── Physical & Activity ────────────────────────────────────────────────────
    fitness_level: Optional[str] = None
    activity_level: Optional[str] = None
    injuries_or_limitations: Optional[list[str]] = None   # NEW — bad_knee / lower_back / shoulder / wrist

    # ── Health Profile ─────────────────────────────────────────────────────────
    medical_history: Optional[list[str]] = None
    satmya: Optional[str] = None                       # "less_than_1y" | "1_to_5y" | "over_5y" — habitual diet/lifestyle duration
    allergies: Optional[list[str]] = None                  # NEW — gluten / dairy / nuts / etc.
    current_symptoms: Optional[list[str]] = None
    current_medications: Optional[list[str]] = None

    # ── Lifestyle Signals ──────────────────────────────────────────────────────
    stress_level: Optional[str] = None                     # NEW — low / moderate / high / severe
    digestion_quality: Optional[str] = None                # NEW — weak / moderate / strong
    sleep_quality: Optional[str] = None                    # NEW — poor / fair / good

    # ── Safety ────────────────────────────────────────────────────────────────
    pregnancy_or_nursing: Optional[bool] = None            # NEW — CRITICAL safety gate
    # `pregnancy_or_nursing` conflates two states with very different
    # restrictions: pregnancy changes what is safe substantially, nursing barely
    # at all. These refine it where the user has told us which. Left None, every
    # engine keeps treating the boolean as "pregnant", which is the safe reading.
    pregnancy_status: Optional[str] = None                 # pregnant / nursing
    pregnancy_trimester: Optional[int] = None              # 1 / 2 / 3

    # ── Deprecated — use per-feature goals in preferences_schema.py ───────────
    goal: Optional[str] = None

    onboarding_complete: bool = False
    timezone: Optional[str] = None      # IANA tz captured at onboarding (reminder seeding)
    best_streak: int = 0                # longest run of active days; kept so it outlives the lookback (services/rewards.py)
    whatsapp: Optional[dict] = None     # verified number + what it receives (routes/whatsapp.py)
    phone_only: bool = False
    consent_given: bool = False
    consent_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    @property
    def prakriti_recompute_available(self) -> bool:
        """True when the locked Prakriti was scored by a superseded algorithm.

        A plain property rather than a pydantic field: UserProfileResponse reads
        it via from_attributes, while model_dump() — which feeds the plan engines
        and Mongo writes — stays exactly as it was.
        """
        from engine.dosha_analyzer import DOSHA_SCORING_VERSION

        if not self.prakriti_locked:
            return False
        return (self.dosha_scoring_version or 1) < DOSHA_SCORING_VERSION


class DoshaScores(BaseModel):
    vata: float = Field(..., ge=0, le=100)
    pitta: float = Field(..., ge=0, le=100)
    kapha: float = Field(..., ge=0, le=100)


class UserProfileUpdate(BaseModel):
    """
    Sent during onboarding (Step 1 & 3) or any profile edit.

    Step 1 — Basic Profile: name, gender, age, height_cm, weight_kg, pregnancy_or_nursing
    Step 2 — Prakriti Assessment: submitted via POST /api/profile/dosha-assessment (separate endpoint)
    Step 3 — Health:        medical_history, allergies, current_symptoms, current_medications,
                            fitness_level, activity_level, injuries_or_limitations,
                            stress_level, digestion_quality, sleep_quality

    NOTE: Feature-specific goals (gym_goal, diet_goal, etc.) live in preferences_schema.py
          and are submitted to POST /api/preferences/{feature}, NOT here.
    """
    # ── Step 1: Basic Profile ────────────────────────────────────────────────
    name: Optional[str] = None
    gender: Optional[str] = Field(None, pattern="^(male|female|other)$")
    age: Optional[int] = Field(None, ge=10, le=120)
    height_cm: Optional[float] = Field(None, ge=50, le=300)
    weight_kg: Optional[float] = Field(None, ge=20, le=500)

    # Device IANA timezone (e.g. "Asia/Kolkata"), sent by the onboarding client
    # so the seeded morning reminder fires at the user's local 07:00.
    timezone: Optional[str] = None

    @field_validator("timezone")
    @classmethod
    def _v_timezone(cls, v):
        if v is None:
            return v
        from zoneinfo import ZoneInfo
        try:
            ZoneInfo(v)
        except Exception:
            raise ValueError(f"Unknown IANA timezone: {v}")
        return v

    # SAFETY CRITICAL — must be checked before ANY plan generation
    pregnancy_or_nursing: Optional[bool] = Field(
        None,
        description="True if user is pregnant or nursing. Blocks many features for safety."
    )
    pregnancy_status: Optional[str] = Field(
        None,
        description="Which of the two the user is: 'pregnant' or 'nursing'. Nursing "
                    "carries almost no pose restrictions; pregnancy carries many."
    )
    pregnancy_trimester: Optional[int] = Field(
        None, ge=1, le=3,
        description="Trimester, when pregnant. Drives yoga pose gating — first, "
                    "second and third trimester practices differ substantially."
    )

    # ── Step 3: Health Profile ───────────────────────────────────────────────
    # Structured checklists — see MEDICAL_HISTORY_OPTIONS in constants.py
    medical_history: Optional[list[str]] = None
    allergies: Optional[list[str]] = Field(
        None,
        description="gluten / dairy / nuts_tree / peanuts / soy / eggs / shellfish / fish / sesame"
    )
    current_symptoms: Optional[list[str]] = None
    current_medications: Optional[list[str]] = None

    # ── Shared Preferences ───────────────────────────────────────────────────
    fitness_level: Optional[str] = Field(None, pattern="^(beginner|intermediate|advanced)$")
    activity_level: Optional[str] = Field(None, pattern="^(sedentary|light|moderate|active|very_active)$")
    injuries_or_limitations: Optional[list[str]] = Field(
        None,
        description="bad_knee / lower_back / shoulder / wrist / neck / ankle / hip"
    )
    stress_level: Optional[str] = Field(
        None,
        pattern="^(low|moderate|high|severe)$",
        description="Current stress level"
    )
    digestion_quality: Optional[str] = Field(
        None,
        pattern="^(weak|moderate|strong)$",
        description="Ayurvedic Agni assessment"
    )
    sleep_quality: Optional[str] = Field(
        None,
        pattern="^(poor|fair|good)$",
        description="Current sleep quality"
    )

    satmya: Optional[str] = Field(None, pattern="^(less_than_1y|1_to_5y|over_5y)$", description="Duration of current habitual diet/lifestyle pattern (Satmya)")
    koshtha: Optional[str] = Field(None, pattern="^(krura|sama|mridu)$", description="Bowel tendency — Krura (hard/infrequent), Sama (normal), Mridu (loose/frequent). Determines Virechana drug strength.")

    # ── Dosha (set by quiz endpoint, but allow direct update too) ─────────────
    dominant_dosha: Optional[str] = Field(None, pattern="^(vata|pitta|kapha)$")
    dosha_scores: Optional[dict] = None

    # ── Deprecated global goal — kept for backwards compatibility only ─────────
    # Prefer per-feature goals in GymPreferences, YogaPreferences, etc.
    goal: Optional[str] = Field(
        None,
        pattern="^(weight_loss|muscle_gain|flexibility|balance|detox|general_wellness)$",
        description="DEPRECATED: Use per-feature goals via POST /api/preferences/{feature}"
    )

    # An unanswered picker in the client is an empty string, not an absent key —
    # and "" matches none of the enum patterns above, so the whole profile save
    # came back 422 and nothing was written. Every one of these fields is
    # optional: "" carries exactly as much information as omitting it, so read it
    # that way rather than failing the request that carries the rest of the form.
    @field_validator(
        "gender", "fitness_level", "activity_level", "stress_level",
        "digestion_quality", "sleep_quality", "satmya", "koshtha",
        "dominant_dosha", "goal", "pregnancy_status", "timezone",
        mode="before",
    )
    @classmethod
    def _blank_to_none(cls, v):
        if isinstance(v, str) and not v.strip():
            return None
        return v


class UserProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    name: str
    avatar_url: Optional[str] = None
    auth_provider: str = "local"
    is_verified: bool = False
    is_admin: bool = False

    # Basic profile
    gender: Optional[str] = None
    age: Optional[int] = None
    height_cm: Optional[float] = None
    weight_kg: Optional[float] = None
    bmi: Optional[float] = None
    bmi_category: Optional[str] = None

    # Dosha
    dosha_scores: Optional[dict] = None
    dominant_dosha: Optional[str] = None
    secondary_dosha: Optional[str] = None
    dosha_confidence: Optional[int] = None
    prakriti_locked: bool = False
    dosha_assessed_at: Optional[datetime] = None
    prakriti_full_retake_used: bool = False
    dosha_scoring_version: Optional[int] = None
    # True when the stored Prakriti predates the current scorer, so the UI can
    # offer a recompute instead of showing the flat "set for life" notice.
    prakriti_recompute_available: bool = False

    # Vikriti
    vikriti_scores: Optional[dict] = None
    vikriti_dominant: Optional[str] = None
    vikriti_secondary: Optional[str] = None
    dosha_constitution_type: Optional[str] = None
    dosha_explanation: Optional[str] = None
    dosha_immediate_focus: Optional[str] = None
    dosha_key_signals: Optional[list[str]] = None
    last_vikriti_checkin: Optional[datetime] = None
    last_plan_feedback: Optional[datetime] = None
    last_dosha_validation: Optional[datetime] = None
    checkin_count: int = 0
    vikriti_history: Optional[list[dict]] = None
    plan_not_working_streak: int = 0
    dosha_contradictions: Optional[list[str]] = None
    dosha_unmapped_conditions: Optional[list[str]] = None
    primary_gunas: Optional[list[str]] = None
    manas_prakriti: Optional[str] = None
    manasa_prakriti: Optional[dict] = None
    prakriti_classical_type: Optional[str] = None
    prakriti_classical_name: Optional[str] = None
    ama_indicator: Optional[str] = None
    agni_type: Optional[str] = None
    ojas_score: Optional[int] = None
    ojas_level: Optional[str] = None
    disease_stages: Optional[dict] = None
    koshtha: Optional[str] = None
    menstrual_phase: Optional[bool] = None
    menstrual_phase_at: Optional[datetime] = None

    needs_reassessment: bool = False

    # Physical
    fitness_level: Optional[str] = None
    activity_level: Optional[str] = None
    injuries_or_limitations: Optional[list[str]] = None

    # Health
    medical_history: Optional[list[str]] = None
    satmya: Optional[str] = None
    allergies: Optional[list[str]] = None
    current_symptoms: Optional[list[str]] = None
    current_medications: Optional[list[str]] = None

    # Lifestyle
    stress_level: Optional[str] = None
    digestion_quality: Optional[str] = None
    sleep_quality: Optional[str] = None

    # Safety
    pregnancy_or_nursing: Optional[bool] = None
    pregnancy_status: Optional[str] = None
    pregnancy_trimester: Optional[int] = None

    # Deprecated
    goal: Optional[str] = None

    onboarding_complete: bool = False


class PlanHistoryDocument(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    id: str = Field(alias="_id")
    user_id: str
    plan_type: str
    generation_method: str = "agentic"
    model_used: Optional[str] = None
    plan_data: dict = Field(default_factory=dict)
    preference_hash: Optional[str] = None
    # The health inputs the plan was built from (services/plan_freshness), so a plan
    # read later can say what has changed since. None on plans saved before 2026-12.
    health_snapshot: Optional[dict] = None
    generated_at: datetime


# A trait answer is one dosha, optionally blended with a secondary ("vata+pitta")
# so the quiz can express constitutional duality instead of a forced single pick.
# The engine (dosha_analyzer._trait_dosha_shares) splits the weight 65/35.
_DOSHA_ANSWER = r"^(vata|pitta|kapha)(\+(vata|pitta|kapha))?$"
_AGNI_ANSWER = r"^(vata|pitta|kapha|sama)(\+(vata|pitta|kapha|sama))?$"


class PhysicalTraitAnswers(BaseModel):
    # Physical traits
    body_frame: str = Field(..., pattern=_DOSHA_ANSWER)
    skin: str = Field(..., pattern=_DOSHA_ANSWER)
    digestion: str = Field(..., pattern=_DOSHA_ANSWER)
    sleep: str = Field(..., pattern=_DOSHA_ANSWER)
    temperature: str = Field(..., pattern=_DOSHA_ANSWER)
    hair: str = Field(..., pattern=_DOSHA_ANSWER)
    energy: str = Field(..., pattern=_DOSHA_ANSWER)
    # Mental / behavioral traits
    stress_response: str = Field(..., pattern=_DOSHA_ANSWER)
    memory: str = Field(..., pattern=_DOSHA_ANSWER)
    decision_making: str = Field(..., pattern=_DOSHA_ANSWER)
    speech: str = Field(..., pattern=_DOSHA_ANSWER)
    emotional_nature: str = Field(..., pattern=_DOSHA_ANSWER)
    # Behavioral micro-patterns (optional — won't break existing assessments if absent)
    eating_habits: Optional[str] = Field(None, pattern=_DOSHA_ANSWER)
    walk_pace: Optional[str] = Field(None, pattern=_DOSHA_ANSWER)
    anger_style: Optional[str] = Field(None, pattern=_DOSHA_ANSWER)
    # Ashtavidha Pareeksha — classical 8-fold examination
    agni_type: Optional[str] = Field(None, pattern=_AGNI_ANSWER)
    stool_pattern: Optional[str] = Field(None, pattern=_DOSHA_ANSWER)
    eye_quality: Optional[str] = Field(None, pattern=_DOSHA_ANSWER)
    voice_quality: Optional[str] = Field(None, pattern=_DOSHA_ANSWER)
    nadi_rhythm: Optional[str] = Field(None, pattern=_DOSHA_ANSWER)   # Nadi Pareeksha (self-report approximation)
    mutra_pattern: Optional[str] = Field(None, pattern=_DOSHA_ANSWER) # Mutra Pareeksha
    # Consistency probe — re-asks `temperature` from the opposite angle. Carries
    # no scoring weight; disagreement lowers confidence. See _CONSISTENCY_CHECKS.
    temperature_check: Optional[str] = Field(None, pattern=_DOSHA_ANSWER)


class DoshaAssessmentRequest(BaseModel):
    physical_traits: PhysicalTraitAnswers
    current_symptoms: list[str] = Field(default_factory=list)
    manasa_traits: Optional[dict] = Field(None, description="Triguna answers: {trait_id: 'satva'|'rajas'|'tamas'}")
    # Recompute Prakriti even though it is locked: allowed once per account, for
    # someone who rushed the first assessment (`prakriti_full_retake_used`).
    full_retake: bool = False

    @field_validator("manasa_traits")
    @classmethod
    def _manasa_answers(cls, v):
        if v is None:
            return v
        if len(v) > 20:
            raise ValueError("Too many Manasa answers")
        known = set(manas_ids())
        # Unknown keys are dropped, not refused: a tab opened before a question was
        # retired must still be able to save its assessment.
        v = {k: a for k, a in v.items() if k in known}
        for answer in v.values():
            if answer not in ("satva", "rajas", "tamas"):
                raise ValueError("Manasa answers must be satva, rajas or tamas")
        return v
    # Optional edited medical conditions from the quiz (prefilled from the stored
    # profile, but the user can change them here). When present, this overwrites the
    # stored medical_history and feeds the assessment. None = leave the profile as-is.
    medical_history: Optional[list[str]] = Field(
        None, description="Edited condition list; overrides stored medical_history when provided.", max_length=60,
    )


class VikritiCheckInRequest(BaseModel):
    current_symptoms: list[str] = Field(default_factory=list, description="Selected symptom cluster IDs")
    sleep_this_week: Optional[int] = Field(None, ge=1, le=5, description="1=very poor, 5=excellent")
    stress_this_week: Optional[int] = Field(None, ge=1, le=5, description="1=extreme, 5=none")
    digestion_this_week: Optional[int] = Field(None, ge=1, le=5, description="1=very poor, 5=strong")
    menstrual_phase: Optional[bool] = Field(None, description="True if currently menstruating (within 3 days). Female users only.")
    disease_stage_updates: Optional[dict] = Field(None, description="Per-condition stage update: {condition_id: {duration, trajectory}}")


class PlanFeedbackRequest(BaseModel):
    plan_type: str = Field(..., pattern="^(yoga|gym|routine|panchakarma|remedies|medicines)$")
    improved: bool
    notes: Optional[str] = Field(None, max_length=500)


class DoshaValidationRequest(BaseModel):
    improved: bool
    improvement_area: Optional[str] = None
    notes: Optional[str] = Field(None, max_length=300)


