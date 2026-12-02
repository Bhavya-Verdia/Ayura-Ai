/* The dosha test itself, on /dosha-test, with no account.
 *
 * The page ranked for "vata pitta kapha test" and "free dosha quiz no email" and then
 * sent every visitor to a sign-up form, because the quiz lived behind a login. This
 * asks the same constitutional questions as the signed-in quiz (the Manasa block and
 * the symptom list stay there: they need a profile), scores them on the server's rule
 * engine through /api/public/dosha-preview, and keeps the answers in this browser so
 * signing up continues the quiz instead of restarting it. */
import { useMemo, useState, useRef } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { publicAPI } from '../../api/client'
import { TRAIT_QUESTIONS, MANASA_TRAIT_IDS, localiseQuestions } from '../doshaQuiz/questions'
import { seededShuffle } from '../doshaQuiz/shuffle'
import { savePendingTraits } from '../doshaQuiz/pendingTraits'
import { track, EVENTS } from '../../lib/analytics'
import { tr } from '../../lib/tr'

const QUESTIONS = TRAIT_QUESTIONS.filter((q) => !MANASA_TRAIT_IDS.includes(q.id))
const DOSHA_COLOR = { vata: '#e6a23c', pitta: '#f97316', kapha: '#5cab74' }

function browserSeed() {
  try {
    let s = localStorage.getItem('ayura_quiz_seed')
    if (!s) {
      s = Math.random().toString(36).slice(2)
      localStorage.setItem('ayura_quiz_seed', s)
    }
    return s
  } catch {
    return 'anon'
  }
}

const doshaName = (d) => ({
  vata: tr('ui.doshaTest.quiz.vata', 'Vata'),
  pitta: tr('ui.doshaTest.quiz.pitta', 'Pitta'),
  kapha: tr('ui.doshaTest.quiz.kapha', 'Kapha'),
}[d] || d)

const confidenceText = (c) => ({
  high: tr('ui.doshaTest.quiz.confHigh', 'Your answers point clearly one way.'),
  medium: tr('ui.doshaTest.quiz.confMedium', 'Your answers lean one way, with some mixing.'),
  low: tr('ui.doshaTest.quiz.confLow', 'Your answers are mixed. The full assessment asks a few follow-up questions to settle it.'),
}[c] || '')

export default function PublicDoshaQuiz({ user, doshaPagePrefix = '' }) {
  const { t } = useTranslation()
  const questions = useMemo(() => localiseQuestions(t, QUESTIONS, 'trait'), [t])
  const [stage, setStage] = useState('intro') // intro | questions | scoring | result
  const [index, setIndex] = useState(0)
  const [answers, setAnswers] = useState({})
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [seed] = useState(browserSeed)
  const rootRef = useRef(null)

  const q = questions[index]
  const options = useMemo(() => {
    if (!q) return []
    return seededShuffle(q.options, `${seed}:${q.id}`)
  }, [q, seed])

  function scrollIntoView() {
    rootRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  function start() {
    setStage('questions')
    track(EVENTS.DOSHA_TEST_STARTED, { total_questions: QUESTIONS.length })
    scrollIntoView()
  }

  async function submit(all) {
    setStage('scoring')
    setError('')
    try {
      const { data } = await publicAPI.doshaPreview({ physical_traits: all })
      savePendingTraits(all)
      setResult(data)
      setStage('result')
      // No answers and no dosha: question counts only, as for the signed-in quiz.
      track(EVENTS.DOSHA_TEST_COMPLETED, { total_questions: QUESTIONS.length, signed_in: Boolean(user) })
      scrollIntoView()
    } catch (err) {
      setError(err.response?.status === 429
        ? tr('ui.doshaTest.quiz.tooMany', 'Too many attempts from this network. Please try again in a minute.')
        : tr('ui.doshaTest.quiz.failed', 'We could not score your answers. Check your connection and try again.'))
      setStage('questions')
    }
  }

  function pick(value) {
    const next = { ...answers, [q.id]: value }
    setAnswers(next)
    if (index + 1 < questions.length) setIndex(index + 1)
    else submit(next)
  }

  if (stage === 'intro') {
    return (
      <div ref={rootRef} className="pdq-card pdq-intro" id="take-the-test">
        <h2 className="pdq-title">{tr('ui.doshaTest.quiz.title', 'Take the dosha test here')}</h2>
        <p className="pdq-sub">
          {tr('ui.doshaTest.quiz.introCount', '{{count}} questions about your body, digestion, sleep and temperament. About 4 minutes. No sign-up and no email needed to see your result.', { count: QUESTIONS.length })}
        </p>
        <button type="button" className="lnd-cta-main" onClick={start}>
          {tr('ui.doshaTest.quiz.start', 'Start the test →')}
        </button>
        <p className="pdq-fine">{tr('ui.doshaTest.quiz.privacy', 'Your answers stay in this browser. Nothing is saved to an account unless you create one.')}</p>
      </div>
    )
  }

  if (stage === 'scoring') {
    return (
      <div ref={rootRef} className="pdq-card" id="take-the-test" aria-live="polite">
        <p className="pdq-sub">{tr('ui.doshaTest.quiz.scoring', 'Working out your constitution…')}</p>
      </div>
    )
  }

  if (stage === 'result' && result) {
    const dom = result.prakriti_dominant
    const sec = result.prakriti_secondary
    const order = ['vata', 'pitta', 'kapha'].sort((a, b) => result.prakriti[b] - result.prakriti[a])
    const ctaTo = user ? '/dosha-quiz' : '/register'
    return (
      <div ref={rootRef} className="pdq-card pdq-result" id="take-the-test" aria-live="polite">
        <span className="lnd-section-kicker">{tr('ui.doshaTest.quiz.yourResult', 'Your result')}</span>
        <h2 className="pdq-title">
          {sec && result.constitution_type?.includes('_')
            ? tr('ui.doshaTest.quiz.dual', 'You are {{first}}-{{second}}', { first: doshaName(dom), second: doshaName(sec) })
            : tr('ui.doshaTest.quiz.single', 'You are {{first}}', { first: doshaName(dom) })}
        </h2>
        <div className="pdq-bars">
          {order.map((d) => (
            <div key={d} className="pdq-bar-row">
              <span className="pdq-bar-label">{doshaName(d)}</span>
              <span className="pdq-bar-track">
                <span className="pdq-bar-fill" style={{ width: `${result.prakriti[d]}%`, background: DOSHA_COLOR[d] }} />
              </span>
              <span className="pdq-bar-pct">{result.prakriti[d]}%</span>
            </div>
          ))}
        </div>
        <p className="pdq-sub">{confidenceText(result.confidence)}</p>
        <p className="pdq-sub">
          {tr('ui.doshaTest.quiz.prakritiOnly', 'This is your Prakriti, the constitution you were born with. How balanced you are right now (Vikriti) depends on current symptoms, which the full assessment asks about.')}
        </p>
        <div className="pdq-actions">
          <Link
            to={ctaTo}
            className="lnd-cta-main"
            onClick={() => track(EVENTS.DOSHA_TEST_SIGNUP_CLICKED, { signed_in: Boolean(user) })}
          >
            {user
              ? tr('ui.doshaTest.quiz.continueSignedIn', 'Continue the full assessment →')
              : tr('ui.doshaTest.quiz.signup', 'Get my free plan for my dosha →')}
          </Link>
          <Link to={`${doshaPagePrefix}/${dom}`} className="lnd-cta-secondary">
            {tr('ui.doshaTest.quiz.readAbout', 'Read about {{first}}', { first: doshaName(dom) })}
          </Link>
        </div>
        <p className="pdq-fine">
          {tr('ui.doshaTest.quiz.kept', 'Your answers are kept in this browser, so you will not answer these questions again after signing up. The plan covers diet, yoga, daily routine and remedies, each checked against your health conditions and medicines.')}
        </p>
      </div>
    )
  }

  return (
    <div ref={rootRef} className="pdq-card" id="take-the-test">
      <div className="pdq-progress" aria-hidden="true">
        <span className="pdq-progress-fill" style={{ width: `${(index / questions.length) * 100}%` }} />
      </div>
      <p className="pdq-count">
        {tr('ui.doshaTest.quiz.questionOf', 'Question {{value}} of {{length}}', { value: index + 1, length: questions.length })}
      </p>
      <h3 className="pdq-question">{q.question}</h3>
      {q.hint && <p className="pdq-hint">{q.hint}</p>}
      <div className="pdq-options" role="group" aria-label={q.question}>
        {options.map((o) => (
          <button
            key={`${q.id}:${o.value}`}
            type="button"
            className={`pdq-option${answers[q.id] === o.value ? ' selected' : ''}`}
            aria-pressed={answers[q.id] === o.value}
            onClick={() => pick(o.value)}
          >
            <span className="pdq-option-label">{o.label}</span>
            {o.desc && <span className="pdq-option-desc">{o.desc}</span>}
          </button>
        ))}
      </div>
      {error && <p className="pdq-error" role="alert">{error}</p>}
      <div className="pdq-nav">
        {index > 0 && (
          <button type="button" className="pdq-back" onClick={() => setIndex(index - 1)}>
            {tr('ui.doshaTest.quiz.back', '← Back')}
          </button>
        )}
        {error && Object.keys(answers).length === questions.length && (
          <button type="button" className="pdq-back" onClick={() => submit(answers)}>
            {tr('ui.doshaTest.quiz.retry', 'Try again')}
          </button>
        )}
      </div>
    </div>
  )
}
