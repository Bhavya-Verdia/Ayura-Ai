import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Orbit, X } from 'lucide-react'
import { useAuth } from '../providers/AuthContext'
import { readPendingTraits } from '../pages/doshaQuiz/pendingTraits'
import { trackOnce, track, EVENTS } from '../lib/analytics'
import { tr } from '../lib/tr'

// The Prakriti assessment is not compulsory: onboarding sends everyone to it, but
// the app works on the dosha picked as a "best guess" there. That guess carries no
// Vikriti or Agni, which several engines read, so a person who left the quiz is
// invited back here. Hiding it only snoozes it: the plans stay less accurate.
const SNOOZE_KEY = 'ayura.doshaAssessSnoozedUntil'
const SNOOZE_DAYS = 14

function snoozed() {
  try { return Number(localStorage.getItem(SNOOZE_KEY) || 0) > Date.now() } catch { return false }
}

function isAssessed(profile) {
  return Boolean(profile?.prakriti_locked || profile?.dosha_scores)
}

export default function DoshaAssessCard() {
  const { profile } = useAuth()
  const [hidden, setHidden] = useState(snoozed)
  const [resumed] = useState(() => Boolean(readPendingTraits()))
  const show = Boolean(profile) && !isAssessed(profile) && !hidden
  useEffect(() => {
    if (show) trackOnce('dosha_assess_card', EVENTS.DOSHA_ASSESS_CARD_SHOWN, { resumed })
  }, [show, resumed])
  if (!show) return null

  function snooze() {
    try { localStorage.setItem(SNOOZE_KEY, String(Date.now() + SNOOZE_DAYS * 864e5)) } catch { /* private mode */ }
    setHidden(true)
  }

  return (
    <aside className="dosha-assess-card" aria-labelledby="dosha-assess-title">
      <Orbit className="dosha-assess-icon" size={24} strokeWidth={2} aria-hidden="true" />
      <div className="dosha-assess-body">
        <h3 id="dosha-assess-title" className="dosha-assess-title">
          {tr('ui.doshaAssess.title', 'Your plans are based on a quick guess')}
        </h3>
        <p className="dosha-assess-text">
          {resumed
            ? tr('ui.doshaAssess.textResumed', 'You already answered part of the dosha test. Finish the assessment so your diet, yoga, Panchakarma and remedies follow your real constitution, your current imbalance (Vikriti) and your digestion (Agni).')
            : tr('ui.doshaAssess.text', 'Take the dosha assessment (about 5 minutes) so your diet, yoga, Panchakarma and remedies follow your real constitution, your current imbalance (Vikriti) and your digestion (Agni).')}
        </p>
        <Link to="/dosha-quiz" className="btn btn-primary btn-sm dosha-assess-cta"
          onClick={() => track(EVENTS.DOSHA_ASSESS_CARD_CLICKED, { resumed })}>
          {resumed ? tr('ui.doshaAssess.ctaResume', 'Finish the assessment →') : tr('ui.doshaAssess.cta', 'Take the assessment →')}
        </Link>
      </div>
      <button type="button" className="dosha-assess-close" onClick={snooze}
        aria-label={tr('ui.doshaAssess.later', 'Remind me later')} title={tr('ui.doshaAssess.later', 'Remind me later')}>
        <X size={16} />
      </button>
    </aside>
  )
}
