// The Prakriti instrument's questions. They are defined once, with their scoring
// weights, in server/data/knowledge_base/dosha_instrument.json and generated into
// instrument.generated.js by server/scripts/build_dosha_instrument.py. Edit the JSON,
// never the generated file.
export { TRAIT_QUESTIONS, SYMPTOM_CLUSTERS, CLARIFY_QUESTIONS, MANASA_TRAIT_IDS } from './instrument.generated'

// ── Localisation ──────────────────────────────────────────────────────────────
// The constants above stay the source of truth for ids, option values and order
// — only the *copy* is looked up. Every lookup passes the English string as the
// i18next default, so an untranslated key renders exactly as it does today
// rather than blanking, and a locale can be filled in one question at a time.
//
// This matters more here than on a marketing page: a self-report instrument is
// only as accurate as the respondent's comprehension, so a Hindi speaker
// guessing at "fine, dry, frizzy — prone to split ends" contributes noise that
// then drives all seven plans. Settings offers eight languages; until now this
// flow was English regardless of the choice.
export function localiseQuestions(t, questions, ns) {
  return questions.map((q) => ({
    ...q,
    question: t(`quiz.${ns}.${q.id}.q`, q.question),
    hint: t(`quiz.${ns}.${q.id}.hint`, q.hint),
    options: q.options.map((o) => ({
      ...o,
      label: t(`quiz.${ns}.${q.id}.opt.${o.value}.label`, o.label),
      desc: t(`quiz.${ns}.${q.id}.opt.${o.value}.desc`, o.desc),
    })),
  }))
}

export function localiseSymptoms(t, clusters) {
  return clusters.map((c) => ({
    ...c,
    label: t(`quiz.symptom.${c.id}.label`, c.label),
    desc: t(`quiz.symptom.${c.id}.desc`, c.desc),
  }))
}
