import React, { useState, useContext, useMemo, useEffect, Suspense, lazy } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import { m, AnimatePresence, useReducedMotion } from 'framer-motion'
import { toast } from 'sonner'
import { AuthContext } from '../providers/AuthContext'
import API, { plansAPI, preferencesAPI, profileAPI, authAPI } from '../api/client'
// Lazy-loaded: PlanViewer pulls in all 7 heavy plan-view components (~3k LOC),
// but only renders when a user opens a generated plan. Keeps the Dashboard
// landing chunk light.
const PlanViewer = lazy(() => import('../components/PlanViewer'))
import '../components/VikritiCheckIn.css'
import DoshaValidationCard from '../components/DoshaValidationCard'
import DoshaArcRings from '../components/DoshaArcRings'
import PreferencesModal from '../components/PreferencesModal'
import SectionBoundary from '../components/SectionBoundary'
import EmptyState from '../components/EmptyState'
import LabNudgeCard from '../components/LabNudgeCard'
import DoshaAssessCard from '../components/DoshaAssessCard'
import { DOSHA_COLOR } from '../constants/dosha'
import useLowPowerMode from '../hooks/useLowPowerMode'
import { useRewards } from '../hooks/useRewards'
import { BadgeStrip } from '../components/RewardsBadges'
import { track, EVENTS } from '../lib/analytics'
import confetti from 'canvas-confetti'
import {
  Sunrise, Salad, Flower2, Dumbbell, Leaf, Soup, Pill,
  Flame, Snowflake, Sun, CloudRain, Moon, Mail, RefreshCw,
  TriangleAlert, MessageCircle, TrendingUp, CircleCheck, Sparkles, SlidersHorizontal,
} from 'lucide-react'
import { tr } from '../lib/tr'
import { Trans } from 'react-i18next'
import './Dashboard.css'

const PLAN_TYPES = [
  { id: 'routine',     get title() { return tr('ui.dashboard.dailyRoutine', 'Daily Routine') },       Icon: Sunrise,  get desc() { return tr('ui.dashboard.chronologicalDinacharyaTimelineWithMeal', 'Chronological Dinacharya timeline with meal timing.') }, color: 'var(--ayura-amber)',  bg: 'rgba(251,146,60,0.10)' },
  { id: 'diet',        get title() { return tr('ui.dashboard.dietNutrition', 'Diet & Nutrition') },    Icon: Salad,    get desc() { return tr('ui.dashboard.n4WeekAyurvedicMealPlans', '4-week Ayurvedic meal plans with Pathya-Apathya.') }, color: 'var(--ayura-sage)',  bg: 'rgba(74,222,128,0.10)' },
  { id: 'yoga',        get title() { return tr('ui.dashboard.yogaPranayama', 'Yoga & Pranayama') },   Icon: Flower2,  get desc() { return tr('ui.dashboard.doshaBalancedMorningEveningRoutines', 'Dosha-balanced morning/evening routines.') },    color: 'var(--ayura-teal)',   bg: 'rgba(92,171,116,0.10)' },
  { id: 'gym',         get title() { return tr('ui.dashboard.fitnessGym', 'Fitness & Gym') },       Icon: Dumbbell, get desc() { return tr('ui.dashboard.workoutSplitsWithProgressiveIntensity', 'Workout splits with progressive intensity.') },  color: 'var(--vata-color)',   bg: 'rgba(160,140,240,0.10)' },
  { id: 'panchakarma', get title() { return tr('ui.dashboard.panchakarmaDetox', 'Panchakarma Detox') },   Icon: Leaf,     get desc() { return tr('ui.dashboard.seasonalCleansesTailoredToYour', 'Seasonal cleanses tailored to your prakriti.') }, color: 'var(--ayura-sage)',   bg: 'rgba(74,222,128,0.10)' },
  { id: 'remedies',    get title() { return tr('ui.dashboard.homeRemedies', 'Home Remedies') },       Icon: Soup,     get desc() { return tr('ui.dashboard.kitchenMedicineForCommonAilments', 'Kitchen medicine for common ailments.') },        color: 'var(--ayura-rose)',   bg: 'rgba(251,113,133,0.10)' },
  { id: 'medicines',   get title() { return tr('ui.dashboard.ayurvedicMedicines', 'Ayurvedic Medicines') }, Icon: Pill,     get desc() { return tr('ui.dashboard.classicalFormulationsForDeepHealing', 'Classical formulations for deep healing.') },     color: 'var(--ayura-violet)', bg: 'rgba(230,162,60,0.10)' },
]

// Remedies and medicines are owned by /remedies, not by the inline PlanViewer:
// remedies cannot be generated from here at all (the engine needs a symptom list,
// which only that page collects) and the page shows both plans plus referrals in
// one place. So these two cards navigate instead of generating inline.
const REMEDY_PAGE_PATH = { remedies: '/remedies', medicines: '/remedies?tab=medicines' }


function formatRelativeTime(dateStr) {
  if (!dateStr) return null
  const diffMs = Date.now() - new Date(dateStr).getTime()
  const mins  = Math.floor(diffMs / 60000)
  const hours = Math.floor(mins  / 60)
  const days  = Math.floor(hours / 24)
  if (mins  <  1) return 'just now'
  if (mins  < 60) return `${mins}m ago`
  if (hours < 24) return `${hours}h ago`
  if (days  ===1) return 'yesterday'
  return `${days}d ago`
}

const clean = (s) => s
  .replace(/#{1,6}\s+/g, '').replace(/\*{1,2}/g, '').replace(/`/g, '')
  .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1').replace(/\n+/g, ' ').trim()

// Build a human one-line preview from a plan. Per-feature plans wrap their body
// in a `{feature}_plan` envelope, so we unwrap it and pull a real summary field —
// otherwise JSON.stringify would dump `{"routine_plan":{"plan_id":…}}` on the card.
// Returns null when there's no usable prose so the caller falls back to the static desc.
function extractPreview(planData, maxLen = 110) {
  if (!planData) return null
  if (typeof planData === 'string') {
    const s = clean(planData)
    return s.length > maxLen ? s.slice(0, maxLen).trimEnd() + '…' : s
  }
  // user_summary/summary usually sit at the envelope's TOP level, as siblings of
  // the `{feature}_plan` body — so check both the top level and the unwrapped body.
  const top = (planData && typeof planData === 'object' && !Array.isArray(planData)) ? planData : {}
  let body = top
  const envKey = Object.keys(top).find(k => k.endsWith('_plan'))
  if (envKey && top[envKey] && typeof top[envKey] === 'object') body = top[envKey]
  // plan_description is the human prose summary present on most bodies
  // (diet/gym/yoga/panchakarma/routine); user_summary is skipped as it can be a
  // structured object. Falls through to the static desc when there's no prose.
  const pick = (o) => o?.plan_description || o?.summary || o?.overview || o?.introduction || o?.description || o?.general_guidelines
  const text = pick(body) || pick(top)
  if (!text || typeof text !== 'string') return null
  const s = clean(text)
  return s.length > maxLen ? s.slice(0, maxLen).trimEnd() + '…' : s
}

function StreakCard() {
  // Streak and badges come from /api/rewards: an active day is any log (meal,
  // workout, practice, progress, check-in) in the user's own timezone. The card used
  // to count Progress-page entries only, by UTC date, and drew its dots from
  // toISOString(), so an Indian evening's log lit tomorrow's dot.
  const { data } = useRewards({ announce: true })
  const st = data?.streak
  const streak = st?.current ?? 0
  const days = (Array.isArray(st?.last7) ? st.last7 : []).map((d, i, all) => ({ label: d.weekday, isActive: d.active, isToday: i === all.length - 1 }))

  return (
    <m.div
      className="dash-streak-card"
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.4, delay: 0.1 }}
    >
      <div className="dash-streak-left">
        <div className="dash-streak-flame"><Flame size={26} strokeWidth={2} /></div>
        <div>
          <div className="dash-streak-count">
            <span className="dash-streak-num">{streak}</span>
            <span className="dash-streak-unit">{streak === 1 ? tr('ui.dashboard.dayOne', 'day') : tr('ui.dashboard.dayMany', 'days')}</span>
          </div>
          <p className="dash-streak-sub">{st?.message || tr('ui.dashboard.logAMealAWorkout', 'Log a meal, a workout, a practice or today\'s progress to start a streak.')}</p>
        </div>
      </div>
      <div className="dash-streak-right">
        <div className="dash-streak-dots">
          {days.map((day, i) => (
            <div key={i} className="dash-streak-day">
              <div className={`dash-streak-dot${day.isActive ? ' active' : ''}${day.isToday ? ' today' : ''}`} />
              <span className="dash-streak-day-lbl">{day.label}</span>
            </div>
          ))}
        </div>
        <Link to="/progress" className="dash-streak-cta">
          {st?.today_active ? tr('ui.dashboard.loggedToday', '✓ Logged today') : tr('ui.dashboard.logToday', '↗ Log today')}
        </Link>
      </div>
      <BadgeStrip data={data} />
    </m.div>
  )
}

// ── Ritucharya (seasonal) Card ─────────────────────────────────
const SEASON_ICON = { Shishir: Snowflake, Vasant: Flower2, Grishma: Sun, Varsha: CloudRain, Sharad: Leaf, Hemant: Moon }

function RitucharyaCard() {
  const { data, isLoading, isError } = useQuery({
    queryKey: ['seasonal-guidance'],
    queryFn: () => plansAPI.getSeasonal().then(r => r.data),
    staleTime: 6 * 60 * 60 * 1000,
    retry: 1,
  })

  // Gate on the fields actually rendered, not merely on `data` being present:
  // `{}` is truthy, so an empty or partial payload used to pass this check and
  // render the title as `undefined · undefined Ritu` — a card whose entire
  // visible content was the word "Ritu". Seasonal guidance is decorative, so
  // when it is unusable the right answer is to show nothing.
  if (isError || (!isLoading && !data?.season)) return null
  if (isLoading) return <div className="dash-ritu-card skeleton" style={{ height: 130 }} />

  const rec = data.recommendations || data
  const favour = (rec.diet_adjustments || []).slice(0, 3)
  const avoid = (rec.avoid || []).slice(0, 3)
  // Seasonal advice named specific foods and knew nothing about the reader — a Sharad
  // card recommended white rice and cow ghee to everyone, including diabetics and the
  // dairy-allergic. It is screened now, and a line removed by that screen is said
  // rather than silently missing.
  const withheld = rec.withheld_for_you || []
  const SeasonIcon = SEASON_ICON[data.season] || Leaf

  return (
    <m.div
      className="dash-ritu-card"
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.4, delay: 0.15 }}
    >
      <div className="dash-ritu-head">
        <span className="dash-ritu-emoji"><SeasonIcon size={22} strokeWidth={2} /></span>
        <div className="dash-ritu-head-text">
          <div className="dash-ritu-title"><Trans i18nKey="ui.dashboard.ritu" defaults={"{{english_name}} · {{season}} Ritu"} values={{ english_name: data.english_name, season: data.season }} /></div>
          {data.focus && <div className="dash-ritu-sub">{data.focus}</div>}
          {data.dosha_unknown && (
            <div className="dash-ritu-sub">{tr('ui.dashboard.rituNotPersonal', 'General advice for this season. Take the dosha assessment to make it yours.')}</div>
          )}
        </div>
        {data.risk_level && (
          <span className={`dash-ritu-risk dash-ritu-risk--${data.risk_level}`}>
            {data.dominant_dosha && data.dominant_dosha !== 'none' ? `${data.dominant_dosha} season` : `${data.risk_level} risk`}
          </span>
        )}
      </div>
      {(favour.length > 0 || avoid.length > 0) && (
        <div className="dash-ritu-cols">
          {favour.length > 0 && (
            <div className="dash-ritu-col">
              <span className="dash-ritu-col-label dash-ritu-favour">{tr('ui.dashboard.favour', '✓ Favour')}</span>
              <ul>{favour.map((f, i) => <li key={i}>{f}</li>)}</ul>
            </div>
          )}
          {avoid.length > 0 && (
            <div className="dash-ritu-col">
              <span className="dash-ritu-col-label dash-ritu-avoid">{tr('ui.dashboard.avoid', '✕ Avoid')}</span>
              <ul>{avoid.map((f, i) => <li key={i}>{f}</li>)}</ul>
            </div>
          )}
        </div>
      )}
      {withheld.length > 0 && (
        <p className="dash-ritu-withheld">{withheld.length === 1
          ? tr('ui.dashboard.rituWithheldOne', '1 seasonal suggestion for this Ritu was left out because it names a food you should avoid.')
          : tr('ui.dashboard.rituWithheldMany', '{{count}} seasonal suggestions for this Ritu were left out because they name a food you should avoid.', { count: withheld.length })}</p>
      )}
    </m.div>
  )
}

// Stagger animation variants for plan cards grid
const gridContainer = {
  hidden: {},
  show: {
    transition: { staggerChildren: 0.07, delayChildren: 0.1 }
  }
}
const gridItem = {
  hidden: { opacity: 0, y: 24, scale: 0.97 },
  show:   { opacity: 1, y: 0,  scale: 1, transition: { duration: 0.45, ease: [0.16, 1, 0.3, 1] } }
}

function fireConfetti() {
  confetti({ particleCount: 80, spread: 70, origin: { y: 0.5 }, colors: ['#5cab74', '#e6a23c', '#fb923c', '#4ade80'] })
}

function getTimeOfDay() {
  const h = new Date().getHours()
  if (h < 12) return 'morning'
  if (h < 17) return 'afternoon'
  return 'evening'
}

function computeVikritiTrend(history, dominant) {
  if (!history || history.length < 2 || !dominant) return null
  const recent = history.slice(-3)
  const scores = recent.map(h => h.scores?.[dominant] ?? 50)
  const avg = (a) => a.reduce((s, v) => s + v, 0) / a.length
  const older = avg(scores.slice(0, Math.ceil(scores.length / 2)))
  const newer = avg(scores.slice(Math.floor(scores.length / 2)))
  const delta = newer - older
  if (delta < -3) return 'improving'
  if (delta > 3)  return 'worsening'
  return 'stable'
}

function VikritiTrendBadge({ trend, confidence, checkinCount }) {
  if (!trend && !confidence) return null
  const trendConfig = {
    improving: { label: tr('ui.dashboard.imbalanceEasing', '↓ Imbalance easing'), color: '#5cab74' },
    worsening: { label: tr('ui.dashboard.imbalanceRising', '↑ Imbalance rising'), color: '#fb923c' },
    stable:    { label: tr('ui.dashboard.holdingSteady', '~ Holding steady'),   color: '#94a3b8' },
  }
  const tc = trendConfig[trend]
  const confidenceLabel =
    confidence >= 80 ? 'High confidence' :
    confidence >= 55 ? 'Medium confidence' :
    confidence >= 40 ? 'Early reading' : 'Getting started'
  const confidenceColor =
    confidence >= 80 ? '#5cab74' :
    confidence >= 55 ? '#fbbf24' : '#94a3b8'

  return (
    <div className="dash-vikriti-badges">
      {tc && (
        <span className="dash-vikriti-badge" style={{ color: tc.color, borderColor: tc.color + '44' }}>
          {tc.label}
        </span>
      )}
      {confidence != null && (
        <span className="dash-vikriti-badge" style={{ color: confidenceColor, borderColor: confidenceColor + '44' }}
          title={checkinCount ? (checkinCount === 1 ? tr('ui.dashboard.basedOnCheckInOne', 'Based on 1 check-in') : tr('ui.dashboard.basedOnCheckInMany', 'Based on {{count}} check-ins', { count: checkinCount })) : undefined}
        >
          {confidenceLabel} {confidence != null ? `· ${confidence}%` : ''}
        </span>
      )}
    </div>
  )
}

// ── Dosha Balance Gauge — replaced by DoshaArcRings component ─
function DoshaGauge({ dosha, doshaScores }) {
  if (!dosha) return null
  const scores = doshaScores && (doshaScores.vata || doshaScores.pitta || doshaScores.kapha)
    ? doshaScores
    : null
  if (!scores) return null
  return (
    <DoshaArcRings
      dominantDosha={dosha.toLowerCase()}
      scores={scores}
      size={180}
    />
  )
}

// ── Plans set up ──────────────────────────────────────────────
// This counts how many of the seven areas have a plan. It was titled "Wellness
// Score" with a percentage, which reads as a measure of the person's health; a
// patient with five plans and a worsening condition scored 71%. It says what it
// counts now, and the ring shows the count rather than a percentage.
function PlanProgressCard({ completedCount, total }) {
  const score = Math.round((completedCount / total) * 100)
  const circumference = 2 * Math.PI * 38
  const offset = circumference - (circumference * score / 100)

  return (
    <div className="dash-health-score-card">
      <div className="dash-health-score-ring-wrap">
        <svg width="96" height="96" viewBox="0 0 96 96">
          <circle cx="48" cy="48" r="38" fill="none" stroke="var(--border-subtle)" strokeWidth="6" />
          <m.circle
            cx="48" cy="48" r="38" fill="none"
            stroke="url(#hgGrad)" strokeWidth="6"
            strokeLinecap="round"
            strokeDasharray={circumference}
            initial={{ strokeDashoffset: circumference }}
            animate={{ strokeDashoffset: offset }}
            transition={{ duration: 1.4, delay: 0.2, ease: [0.16, 1, 0.3, 1] }}
            transform="rotate(-90 48 48)"
          />
          <defs>
            <linearGradient id="hgGrad" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor="var(--ayura-teal)" />
              <stop offset="100%" stopColor="var(--ayura-violet)" />
            </linearGradient>
          </defs>
        </svg>
        <div className="dash-health-score-label">
          <span className="dash-health-score-val">{completedCount}/{total}</span>
          <span className="dash-health-score-sub">plans</span>
        </div>
      </div>
      <div className="dash-health-score-info">
        <div className="dash-health-score-title">{tr('ui.dashboard.plansSetUp', 'Plans set up')}</div>
        <div className="dash-health-score-desc">
          {completedCount === total
            ? tr('ui.dashboard.allAreasHaveAPlan', 'All {{total}} areas have a plan.', { total })
            : tr('ui.dashboard.ofAreasHaveAPlan', '{{completedCount}} of {{total}} areas have a plan. Add another from the list below.', { completedCount, total })}
        </div>
      </div>
    </div>
  )
}

// ── Prakriti Rescore Banner ───────────────────────────────────
// Prakriti locks after the first assessment, so a user scored by the superseded
// v1 algorithm cannot fix their constitution by retaking — the server discards
// the new Prakriti. It now makes an exception for stale scoring versions, but
// that is invisible unless we say so here: the raw quiz answers were never
// stored before v2, so recomputing on their behalf is impossible.
function PrakritiRescoreBanner() {
  const [dismissed, setDismissed] = useState(false)
  const navigate = useNavigate()
  if (dismissed) return null
  return (
    <m.div
      className="dash-verify-banner dash-rescore-banner"
      initial={{ opacity: 0, y: -8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -8 }}
      transition={{ duration: 0.3 }}
    >
      <span className="dash-verify-icon"><RefreshCw size={18} strokeWidth={2} /></span>
      <div className="dash-verify-body"><Trans i18nKey="ui.dashboard.n0WeVeImprovedHow" defaults={"<0>We've improved how constitutions are scored.</0> Your Prakriti was calculated with an earlier version that could overstate a secondary dosha. Retake the 5-minute assessment to update it."} components={[<strong />]} /></div>
      <button className="dash-verify-btn" onClick={() => navigate('/dosha-quiz')}>{tr('ui.dashboard.retake', 'Retake')}</button>
      <button className="dash-verify-dismiss" onClick={() => setDismissed(true)} aria-label={tr('ui.dashboard.dismiss', 'Dismiss')}>✕</button>
    </m.div>
  )
}

// ── Email Verification Banner ─────────────────────────────────
function VerifyEmailBanner({ email }) {
  const [sent, setSent] = useState(false)
  const [dismissed, setDismissed] = useState(false)
  if (dismissed) return null
  async function resend() {
    try {
      await authAPI.resendVerification(email)
      setSent(true)
    } catch {
      toast.error(tr('ui.dashboard.couldNotResendTryAgain', 'Could not resend. Try again in a moment.'))
    }
  }
  return (
    <m.div
      className="dash-verify-banner"
      initial={{ opacity: 0, y: -8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -8 }}
      transition={{ duration: 0.3 }}
    >
      <span className="dash-verify-icon"><Mail size={18} strokeWidth={2} /></span>
      <div className="dash-verify-body"><Trans i18nKey="ui.dashboard.n0VerifyYourEmailTo" defaults={"<0>Verify your email to unlock plan generation.</0> Check your inbox at <1>{{email}}</1>."} values={{ email }} components={[<strong />, <em />]} /></div>
      {sent ? (
        <span className="dash-verify-sent">{tr('ui.dashboard.sent', 'Sent ✓')}</span>
      ) : (
        <button className="dash-verify-btn" onClick={resend}>{tr('ui.dashboard.resend', 'Resend')}</button>
      )}
      <button className="dash-verify-dismiss" onClick={() => setDismissed(true)} aria-label={tr('ui.dashboard.dismiss', 'Dismiss')}>✕</button>
    </m.div>
  )
}

// ── Plan Feedback Card ────────────────────────────────────────
function PlanFeedbackCard({ planType, onDone }) {
  const queryClient = useQueryClient()
  const [status, setStatus] = useState('idle')

  async function submit(improved) {
    setStatus('submitting')
    try {
      const res = await profileAPI.planFeedback({ plan_type: planType, improved })
      queryClient.setQueryData(['auth-user'], (old) => old ? { ...old, data: res.data } : old)
      onDone()
    } catch {
      setStatus('idle')
    }
  }

  return (
    <m.div
      className="dash-feedback-card"
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
    >
      <p className="dash-feedback-q"><Trans i18nKey="ui.dashboard.itSBeen2Weeks" defaults={"It's been 2 weeks — is your <0>{{planType}}</0> plan working for you?"} values={{ planType }} components={[<strong />]} /></p>
      <div className="dash-feedback-btns">
        <button
          type="button"
          className="btn btn-primary btn-sm"
          disabled={status === 'submitting'}
          onClick={() => submit(true)}
        >
          {tr('ui.dashboard.yesImproving', 'Yes, improving')}
        </button>
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          disabled={status === 'submitting'}
          onClick={() => submit(false)}
        >
          {tr('ui.dashboard.notYet', 'Not yet')}
        </button>
      </div>
    </m.div>
  )
}

// ── Re-assessment Trigger Card ─────────────────────────────────
function ReassessmentCard({ onDismiss }) {
  return (
    <m.div
      className="dash-reassess-card"
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
    >
      <div className="dash-reassess-icon"><RefreshCw size={20} strokeWidth={2} /></div>
      <div className="dash-reassess-body">
        <strong>{tr('ui.dashboard.yourPlansHavenTBeen', 'Your plans haven\'t been hitting the mark')}</strong>
        <p>{tr('ui.dashboard.yourDoshaProfileMayNeed', 'Your dosha profile may need updating — this happens when life circumstances, stress levels, or seasons change significantly.')}</p>
      </div>
      <div className="dash-reassess-actions">
        <Link to="/dosha-quiz" className="btn btn-primary btn-sm">{tr('ui.dashboard.reassessMyDosha', 'Reassess My Dosha →')}</Link>
        <button type="button" className="btn btn-secondary btn-sm" onClick={onDismiss}>{tr('ui.dashboard.notNow', 'Not now')}</button>
      </div>
    </m.div>
  )
}

// ── Adverse-reaction report modal ─────────────────────────────
function ReactionModal({ planType, onClose }) {
  const [item, setItem] = useState('')
  const [reaction, setReaction] = useState('')
  const [severity, setSeverity] = useState('moderate')
  const [submitting, setSubmitting] = useState(false)

  async function submit(e) {
    e.preventDefault()
    if (!item.trim() || !reaction.trim()) return
    setSubmitting(true)
    try {
      await plansAPI.reportReaction(planType, { item: item.trim(), reaction: reaction.trim(), severity })
      toast.success(tr('ui.dashboard.reactionLoggedToYourHealth', 'Reaction logged to your health timeline.'))
      onClose()
    } catch {
      toast.error(tr('ui.dashboard.couldNotLogTheReaction', 'Could not log the reaction. Please try again.'))
      setSubmitting(false)
    }
  }

  return (
    <div className="dash-reaction-overlay" onClick={onClose}>
      <m.form
        className="dash-reaction-modal"
        onClick={e => e.stopPropagation()}
        onSubmit={submit}
        initial={{ opacity: 0, scale: 0.96, y: 10 }}
        animate={{ opacity: 1, scale: 1, y: 0 }}
        transition={{ duration: 0.25 }}
      >
        <h3 className="dash-reaction-title"><Trans i18nKey="ui.dashboard.reportAReaction" defaults={"Report a reaction — {{planType}}"} values={{ planType }} /></h3>
        <p className="dash-reaction-sub">{tr('ui.dashboard.tellUsWhatYouTook', 'Tell us what you took or did and what you noticed. This is logged to your health timeline; a severe reaction prompts a profile re-assessment.')}</p>

        <label>{tr('ui.dashboard.whatDidYouTakeOr', 'What did you take or do?')}</label>
        <input value={item} onChange={e => setItem(e.target.value)} placeholder={tr('ui.dashboard.eGTriphalaAtNight', 'e.g. Triphala at night')} maxLength={200} />

        <label>{tr('ui.dashboard.whatReactionDidYouNotice', 'What reaction did you notice?')}</label>
        <textarea rows={3} value={reaction} onChange={e => setReaction(e.target.value)} placeholder={tr('ui.dashboard.eGMildStomachCramps', 'e.g. mild stomach cramps the next morning')} maxLength={500} />

        <label>{tr('ui.dashboard.severity', 'Severity')}</label>
        <div className="dash-reaction-sev">
          {['mild', 'moderate', 'severe'].map(s => (
            <button type="button" key={s} className={`dash-reaction-sev-btn${severity === s ? ' active' : ''}`} onClick={() => setSeverity(s)}>
              {s}
            </button>
          ))}
        </div>

        <div className="dash-reaction-actions">
          <button type="submit" className="btn btn-primary" disabled={submitting || !item.trim() || !reaction.trim()}>
            {submitting ? tr('ui.dashboard.logging', 'Logging…') : tr('ui.dashboard.logReaction', 'Log reaction')}
          </button>
          <button type="button" className="btn btn-secondary" onClick={onClose}>{tr('ui.dashboard.cancel', 'Cancel')}</button>
        </div>
      </m.form>
    </div>
  )
}

// ── Main Dashboard ────────────────────────────────────────────
const Dashboard = () => {
  const { user } = useContext(AuthContext)
  const navigate = useNavigate()
  // Gate the plan-open "expand" transition: skip it for reduced-motion users and
  // low-power/mobile devices (where full-view transform anims have historically
  // caused GPU raster softness — see the mobile-blur incidents).
  const reducedMotion = useReducedMotion()
  const lowPower      = useLowPowerMode()
  const smoothViewer  = !reducedMotion && !lowPower
  const [viewingPlan, setViewingPlan]     = useState(null)
  const [viewingType, setViewingType]     = useState(null)
  const [generating,  setGenerating]      = useState({})
  // Regenerate asks once. A single click replaced a four-week diet plan (and its
  // meal logs' plan) with no way back; the first click now arms the button for a
  // few seconds and only a second click rebuilds.
  const [confirmRegen, setConfirmRegen]   = useState(null)
  useEffect(() => {
    if (!confirmRegen) return
    const t = setTimeout(() => setConfirmRegen(null), 4000)
    return () => clearTimeout(t)
  }, [confirmRegen])
  const [prefModalConfig, setPrefModalConfig] = useState({ isOpen: false, typeId: null })
  const [showCheckin, setShowCheckin]     = useState(true)
  const [feedbackDone, setFeedbackDone]   = useState(false)
  const [doshaValidationDismissed, setDoshaValidationDismissed] = useState(false)
  const [reassessmentDismissed, setReassessmentDismissed] = useState(false)
  const [reactionFor, setReactionFor] = useState(null)

  const queryClient = useQueryClient()

  const { data: plans = {}, isLoading: plansLoading } = useQuery({
    queryKey: ['plans-history'],
    queryFn: async () => {
      const res = await plansAPI.getHistory(50)
      const entries = res.data?.items ?? res.data ?? []
      const latest = {}
      for (const entry of entries) {
        const t = entry.plan_type
        if (!latest[t] && t !== 'holistic') latest[t] = { data: entry.plan_data, created_at: entry.created_at }
      }
      return latest
    }
  })

  const generateMutation = useMutation({
    mutationFn: async ({ typeId, forceRegenerate = false }) => {
      // No dosha yet ("Not sure" at onboarding, assessment skipped): every plan but
      // remedies needs one, and the server refuses rather than assume Vata. Asked
      // here so nobody fills in a preferences form only to be turned away.
      if (!user?.dominant_dosha && typeId !== 'remedies') throw new Error('NO_DOSHA')
      // 0. Check if preferences are set for this feature
      const prefRes = await preferencesAPI.getFeature(typeId)
      if (!prefRes.data.is_set) {
        const err = new Error("PREF_REQUIRED")
        err.typeId = typeId
        throw err
      }

      // 1. Synchronous Generation
      const res = await API.post(`/plans/${typeId}`, { force_regenerate: forceRegenerate })
      
      return { typeId, data: res.data }
    },
    onMutate: ({ typeId }) => {
      setGenerating(prev => ({ ...prev, [typeId]: true }))
      toast.loading(tr('ui.dashboard.generatingYourPlan', 'Generating your {{typeId}} plan…', { typeId }), { id: `gen-${typeId}` })
    },
    onSuccess: (result) => {
      const isFirstPlan = Object.keys(plans).length === 0
      // A new gym or yoga plan changes which days clash.
      queryClient.invalidateQueries({ queryKey: ['plans', 'week-load'] })
      // The new plan is built from today's health details, so it is no longer stale.
      queryClient.invalidateQueries({ queryKey: ['plans', 'freshness'] })
      queryClient.setQueryData(['plans-history'], old => ({
        ...old,
        [result.typeId]: { data: result.data, created_at: new Date().toISOString() }
      }))
      toast.success(tr('ui.dashboard.planReady', '{{value}} plan ready! ✦', { value: result.typeId.charAt(0).toUpperCase() + result.typeId.slice(1) }), { id: `gen-${result.typeId}` })
      // The activation moment. plan_type is a feature name (gym/yoga/diet), not
      // health data; the plan body itself is never sent.
      track(EVENTS.PLAN_GENERATED, { plan_type: result.typeId, is_first_plan: isFirstPlan })
      // Confetti on first plan generation
      if (isFirstPlan) fireConfetti()
    },
    onError: (err, { typeId }) => {
      if (err.message === 'NO_DOSHA' || err.response?.status === 409) {
        toast.error(tr('ui.dashboard.takeAssessmentFirst', 'Take the dosha assessment first: your plans are built on your constitution.'), {
          id: `gen-${typeId}`,
          action: { label: tr('ui.dashboard.takeAssessment', 'Take it now'), onClick: () => navigate('/dosha-quiz') },
        })
        return
      }
      if (err.message === "PREF_REQUIRED") {
        toast.dismiss(`gen-${typeId}`)
        setPrefModalConfig({ isOpen: true, typeId: err.typeId })
        return
      }
      if (err.response?.status === 429) {
        toast.error(tr('ui.dashboard.rateLimitExceededPleaseWait', 'Rate Limit Exceeded. Please wait a minute before requesting another sensitive medical plan.'), { id: `gen-${typeId}` })
        return
      }
      toast.error(tr('ui.dashboard.failedToGeneratePlan', 'Failed to generate {{typeId}} plan. {{value}}', { typeId, value: err.response?.data?.detail || 'Please try again.' }), { id: `gen-${typeId}` })
    },
    onSettled: (_data, _err, { typeId }) => {
      setGenerating(prev => ({ ...prev, [typeId]: false }))
    }
  })

  const generatePlan = (typeId, forceRegenerate = false) => generateMutation.mutate({ typeId, forceRegenerate })

  const nowMs = new Date().getTime()

  const needsCheckin = useMemo(() => {
    if (!user?.vikriti_scores) return false
    if (!user?.last_vikriti_checkin) return true
    const daysSince = (nowMs - new Date(user.last_vikriti_checkin).getTime()) / (1000 * 60 * 60 * 24)
    return daysSince >= 7
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.vikriti_scores, user?.last_vikriti_checkin])

  const feedbackTarget = useMemo(() => {
    if (feedbackDone) return null
    for (const [type, plan] of Object.entries(plans)) {
      if (!plan?.created_at) continue
      const days = (nowMs - new Date(plan.created_at).getTime()) / (1000 * 60 * 60 * 24)
      if (days >= 14 && !user?.last_plan_feedback) return type
    }
    return null
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [feedbackDone, plans, user?.last_plan_feedback])

  const showDoshaValidation = useMemo(() => {
    if (doshaValidationDismissed) return false
    if (!user?.vikriti_dominant) return false
    if (user?.last_dosha_validation) return false
    // When the assessment was taken; `updated_at` moved on any profile edit and was
    // never sent anyway.
    const assessedAt = user?.dosha_assessed_at
    if (!assessedAt) return false
    const daysSince = (nowMs - new Date(assessedAt).getTime()) / (1000 * 60 * 60 * 24)
    return daysSince >= 14
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [doshaValidationDismissed, user?.vikriti_dominant, user?.last_dosha_validation, user?.dosha_assessed_at])

  const showReassessment = useMemo(() =>
    !reassessmentDismissed && (
      (user?.plan_not_working_streak || 0) >= 3 ||
      user?.needs_reassessment === true
    ),
  [reassessmentDismissed, user?.plan_not_working_streak, user?.needs_reassessment]
  )

  const doshaBadgeColor = DOSHA_COLOR[user?.dominant_dosha?.toLowerCase()] || DOSHA_COLOR.default
  const initials        = user?.name ? user.name.split(' ').map(w => w[0]).join('').slice(0,2).toUpperCase() : 'AY'
  const completedCount  = Object.keys(plans).length

  // ── Plan viewer ────────────────────────────────────────────
  if (viewingPlan) {
    return (
      <m.div
        className="dash-viewer-container"
        // Reads as the tapped plan card expanding into the full page. Transform +
        // opacity only (domAnimation-safe, no layout engine); origin-top so it
        // grows from where the card list was. Instant for reduced-motion/low-power.
        initial={smoothViewer ? { opacity: 0, scale: 0.965, y: 10 } : false}
        animate={{ opacity: 1, scale: 1, y: 0 }}
        transition={{ type: 'spring', stiffness: 320, damping: 30, mass: 0.8 }}
        style={{ transformOrigin: 'top center' }}
      >
        {/* The dashboard's own h1 (the greeting) is not rendered while a plan is
            open, and every plan view's sections are h3s under this h2 title. */}
        <h1 className="sr-only">{tr('ui.dashboard.yourWellnessPlans', 'Your wellness plans')}</h1>
        <div className="dash-viewer-back-bar">
          <button className="dash-back-btn" onClick={() => { setViewingPlan(null); setViewingType(null) }}>
            {tr('ui.dashboard.backToDashboard', '← Back to Dashboard')}
          </button>
          <h2 className="dash-viewer-title">
            {PLAN_TYPES.filter(t => t.id === viewingType).map(T => (
              <React.Fragment key={T.id}>
                <T.Icon size={20} strokeWidth={1.8} style={{ color: T.color, verticalAlign: '-3px', marginRight: 8 }} />
                {T.title}
              </React.Fragment>
            ))}
          </h2>
        </div>
        <SectionBoundary
          fallbackMessage="This plan couldn't render. The data may be in an unexpected format."
          onBack={() => { setViewingPlan(null); setViewingType(null) }}
        >
          <Suspense fallback={<div className="skeleton-plan-card" style={{ minHeight: 320 }} />}>
            <PlanViewer
              plan={viewingPlan}
              planType={viewingType}
              // A check-in that adds an injury asks for the plan to be rebuilt
              // around it; the new plan replaces this one on the dashboard.
              onRegenerate={() => {
                const type = viewingType
                setViewingPlan(null); setViewingType(null)
                generatePlan(type, true)
              }}
              // A plan changed in place (a swapped meal, rebuilt diet weeks): kept in
              // the cached history too, so reopening it does not show the old one.
              onPlanChange={(next) => {
                const type = viewingType
                setViewingPlan(next)
                queryClient.setQueryData(['plans-history'], old => (old?.[type]
                  ? { ...old, [type]: { ...old[type], data: next } } : old))
              }}
            />
          </Suspense>
        </SectionBoundary>
      </m.div>
    )
  }

  return (
    <div className="dash-content-container">
      <PreferencesModal 
        isOpen={prefModalConfig.isOpen} 
        typeId={prefModalConfig.typeId}
        onClose={() => setPrefModalConfig({ isOpen: false, typeId: null })}
        onSubmitSuccess={() => {
          const tId = prefModalConfig.typeId
          setPrefModalConfig({ isOpen: false, typeId: null })
          generatePlan(tId)
        }}
      />

      <AnimatePresence>
        {reactionFor && (
          <ReactionModal planType={reactionFor} onClose={() => setReactionFor(null)} />
        )}
      </AnimatePresence>

      {/* ── Email verification banner ── */}
      {user?.auth_provider === 'local' && user?.is_verified === false && (
        <VerifyEmailBanner email={user.email} />
      )}

      {/* ── Prakriti rescore prompt (superseded scoring version) ── */}
      {user?.prakriti_recompute_available && <PrakritiRescoreBanner />}

      {/* The theme toggle that used to live here — a lone pill in an otherwise
          empty full-width band above the hero — now sits in the sidebar brand
          row (MainLayout.jsx), where it is reachable from every page. */}

      {/* ── Hero Card ── */}
      <m.div
        className="dash-hero-card"
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.5 }}
      >
        <div className="dash-hero-left">
          <div
            className="dash-hero-avatar"
            style={{
              background: `linear-gradient(135deg, ${doshaBadgeColor}44, ${doshaBadgeColor}22)`,
              border: `1px solid ${doshaBadgeColor}44`,
              color: doshaBadgeColor,
            }}
          >
            {initials}
          </div>
          <div>
            <h1 className="dash-hero-greeting">{(() => {
              // One whole greeting per time of day: "Good {{value}}" put the English
              // word "evening" inside every translation.
              const name = user?.name?.split(' ')[0] || tr('ui.dashboard.there', 'there')
              const parts = { components: [<span key="n" className="dash-hero-name" />], values: { name } }
              const tod = getTimeOfDay()
              return tod === 'morning'
                ? <Trans i18nKey="ui.dashboard.goodMorning" defaults={"Good morning, <0>{{name}}</0>"} {...parts} />
                : tod === 'afternoon'
                  ? <Trans i18nKey="ui.dashboard.goodAfternoon" defaults={"Good afternoon, <0>{{name}}</0>"} {...parts} />
                  : <Trans i18nKey="ui.dashboard.goodEvening" defaults={"Good evening, <0>{{name}}</0>"} {...parts} />
            })()}</h1>
            <p className="dash-hero-sub">
              {user?.dominant_dosha ? (
                <>{tr('ui.dashboard.yourDominantDoshaIs', 'Your dominant dosha is')}{' '}<span className="dash-dosha-tag" style={{ color: doshaBadgeColor }}>{user.dominant_dosha}</span></>
              ) : (
                tr('ui.dashboard.yourPersonalisedWellnessPlatform', 'Your personalised wellness platform')
              )}
            </p>
            <VikritiTrendBadge
              trend={computeVikritiTrend(user?.vikriti_history, user?.vikriti_dominant)}
              confidence={user?.dosha_confidence}
              checkinCount={user?.checkin_count}
            />
            {user?.ojas_level && (
              <div className={`dash-ojas-pill ojas-${user.ojas_level}`}>
                <span className="dash-ojas-icon">✦</span>
                <span>{tr('ui.dashboard.ojasLine', 'Ojas: {{level}}', { level: user.ojas_level === 'high' ? tr('ui.dashboard.ojasHigh', 'High — Strong Immunity') : user.ojas_level === 'medium' ? tr('ui.dashboard.ojasMedium', 'Medium — Fair Vitality') : tr('ui.dashboard.ojasLow', 'Low — Depleted') })}{user.ojas_score != null ? ` (${user.ojas_score}/100)` : ''}</span>
              </div>
            )}
          </div>
        </div>

        <div className="dash-hero-right" style={{ display: 'flex', gap: 20, alignItems: 'center', flexWrap: 'wrap' }}>
          {user?.dominant_dosha && <DoshaGauge dosha={user.dominant_dosha} doshaScores={user.dosha_scores} />}
          {/* The score ring is hidden until there is a score worth showing. At
              zero it rendered a "0% COMPLETE — 0 of 7 plans generated" dial as
              the first thing a new user ever saw, which reads as a report of
              failure rather than a starting point. The first-run prompt below
              takes its place. */}
          {completedCount > 0 && <PlanProgressCard completedCount={completedCount} total={PLAN_TYPES.length} />}
        </div>
      </m.div>

      {/* ── First-run prompt (replaces the zeroed score ring) ── */}
      {!plansLoading && completedCount === 0 && (
        <EmptyState
          className="empty-state--inline"
          icon={Sparkles}
          title={tr('ui.dashboard.letSBuildYourFirst', 'Let\'s build your first plan')}
          description={tr('ui.dashboard.pickAnyAreaBelowAnd', '{{value}} Pick any area below and Ayura will craft a plan around it — most people start with diet or daily routine.', { value: user?.dominant_dosha
            ? `Your ${user.dominant_dosha} constitution is on file.`
            : 'Your profile is set up.' })}
          actions={
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => document.getElementById('dash-plans')?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
            >
              {tr('ui.dashboard.chooseAnArea', 'Choose an area →')}
            </button>
          }
        />
      )}

      {/* ── Not yet assessed: plans run on onboarding's quick dosha guess ── */}
      <DoshaAssessCard />

      {/* ── Streak Card ── */}
      <StreakCard />

      {/* ── Ritucharya (seasonal) Card ── */}
      <RitucharyaCard />

      {/* ── No lab results yet: an optional invitation ── */}
      <LabNudgeCard />

      {/* ── Weekly check-in prompt → the unified Check-In screen ── */}
      {needsCheckin && showCheckin && (
        <div className="vci-card" style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap' }}>
          <span className="vci-pulse" />
          <div style={{ flex: 1, minWidth: 200 }}>
            <div className="vci-title">{tr('ui.dashboard.timeForYourWeeklyCheck', 'Time for your weekly check-in')}</div>
            <p className="vci-sub" style={{ margin: '2px 0 0' }}>{tr('ui.dashboard.aQuickSnapshotRefinesYour', 'A quick snapshot refines your Vikriti and fine-tunes your plans.')}</p>
          </div>
          <Link to="/checkin" className="btn btn-primary" style={{ whiteSpace: 'nowrap' }}>{tr('ui.dashboard.checkInNow', 'Check in now →')}</Link>
          <button type="button" className="vci-dismiss" onClick={() => setShowCheckin(false)} aria-label={tr('ui.dashboard.dismiss', 'Dismiss')}>✕</button>
        </div>
      )}

      {/* ── 14-day plan feedback ── */}
      {feedbackTarget && (
        <PlanFeedbackCard planType={feedbackTarget} onDone={() => setFeedbackDone(true)} />
      )}

      {/* ── 14-day dosha validation ── */}
      {showDoshaValidation && (
        <DoshaValidationCard
          vikritiDominant={user.vikriti_dominant}
          onDone={() => setDoshaValidationDismissed(true)}
        />
      )}

      {/* ── Re-assessment suggestion ── */}
      {showReassessment && (
        <ReassessmentCard onDismiss={() => setReassessmentDismissed(true)} />
      )}

      {/* ── Plans section ── */}
      {/* id is the scroll target for the first-run prompt's "Choose an area" CTA. */}
      <div className="dash-plans-header" id="dash-plans">
        <h2 className="dash-plans-title">{tr('ui.dashboard.yourWellnessPlans2', 'Your Wellness Plans')}</h2>
        <p className="dash-plans-sub">{tr('ui.dashboard.generateOrViewYourAi', 'Generate or view your AI-crafted Ayurvedic plans')}</p>
      </div>

      {/* Staggered card grid — skeletons while history loads so a returning
          user never sees their generated plans flash as empty "Generate" cards. */}
      {plansLoading ? (
        <div className="dash-plans-grid" aria-hidden="true">
          {PLAN_TYPES.map((type) => (
            <div key={type.id} className="skeleton-plan-card" style={{ minHeight: 210, gap: 14 }}>
              <div className="skeleton" style={{ width: 44, height: 44, borderRadius: 12 }} />
              <div className="skeleton" style={{ width: '62%', height: 18, borderRadius: 6, marginTop: 4 }} />
              <div className="skeleton" style={{ width: '100%', height: 12, borderRadius: 6 }} />
              <div className="skeleton" style={{ width: '80%', height: 12, borderRadius: 6 }} />
              <div className="skeleton" style={{ width: '100%', height: 40, borderRadius: 12, marginTop: 'auto' }} />
            </div>
          ))}
        </div>
      ) : (
      <m.div
        className="dash-plans-grid"
        variants={gridContainer}
        initial="hidden"
        animate="show"
      >
        {PLAN_TYPES.map((type) => (
          <m.div
            key={type.id}
            className={`dash-plan-card${plans[type.id] ? ' has-plan' : ''}`}
            variants={gridItem}
            whileHover={{ y: -5, transition: { duration: 0.2 } }}
          >
            <div className="dash-plan-card-header">
              <div className="dash-plan-icon-wrap" style={{ color: type.color, background: type.bg }}>
                <type.Icon size={22} strokeWidth={1.7} />
              </div>
              {plans[type.id] && <span className="dash-plan-ready-badge">{tr('ui.dashboard.ready', '✦ Ready')}</span>}
            </div>

            <h3 className="dash-plan-name">{type.title}</h3>
            {plans[type.id] ? (
              <p className="dash-plan-preview">{extractPreview(plans[type.id].data) || type.desc}</p>
            ) : (
              <p className="dash-plan-desc">{type.desc}</p>
            )}
            {plans[type.id]?.created_at && (
              <span className="dash-plan-timestamp"><Trans i18nKey="ui.dashboard.updated" defaults={"↻ Updated {{created_at}}"} values={{ created_at: formatRelativeTime(plans[type.id].created_at) }} /></span>
            )}

            <div className="dash-plan-actions">
              {plans[type.id] ? (
                <div className="dash-plan-action-row">
                  <button
                    className="dash-plan-view-btn"
                    onClick={() => REMEDY_PAGE_PATH[type.id]
                      ? navigate(REMEDY_PAGE_PATH[type.id])
                      : (setViewingPlan(plans[type.id].data), setViewingType(type.id))}
                  >
                    {tr('ui.dashboard.viewPlan', 'View Plan →')}
                  </button>
                  <button
                    className={`dash-plan-regen-btn${confirmRegen === type.id ? ' confirming' : ''}`}
                    onClick={() => {
                      if (REMEDY_PAGE_PATH[type.id]) return navigate(REMEDY_PAGE_PATH[type.id])
                      if (confirmRegen !== type.id) return setConfirmRegen(type.id)
                      setConfirmRegen(null)
                      generatePlan(type.id, true)
                    }}
                    disabled={generating[type.id]}
                    title={confirmRegen === type.id ? tr('ui.dashboard.clickAgainToRebuildThis', 'Click again to rebuild this plan') : tr('ui.dashboard.regenerate', 'Regenerate')}
                    aria-label={confirmRegen === type.id
                      ? tr('ui.dashboard.confirmRebuildYourPlanFrom', 'Confirm: rebuild your {{title}} plan from scratch', { title: type.title })
                      : tr('ui.dashboard.regeneratePlan', 'Regenerate {{title}} plan', { title: type.title })}
                  >
                    {generating[type.id] ? '…' : confirmRegen === type.id ? tr('ui.dashboard.rebuild', 'Rebuild?') : '↻'}
                  </button>
                  {/* The form only ever opened when nothing was saved, so once a
                      feature had preferences there was no way back to them: every
                      field added since — gym injuries, working weights — was out of
                      reach for anyone who had already answered once. */}
                  {!REMEDY_PAGE_PATH[type.id] && (
                    <button
                      className="dash-plan-prefs-btn"
                      onClick={() => setPrefModalConfig({ isOpen: true, typeId: type.id })}
                      disabled={generating[type.id]}
                      title={tr('ui.dashboard.editPreferences', 'Edit preferences')}
                      aria-label={tr('ui.dashboard.editPreferences2', 'Edit {{title}} preferences', { title: type.title })}
                    >
                      <SlidersHorizontal size={15} strokeWidth={2} />
                    </button>
                  )}
                  <button
                    className="dash-plan-react-btn"
                    onClick={() => setReactionFor(type.id)}
                    title={tr('ui.dashboard.reportAReaction2', 'Report a reaction')}
                    aria-label={tr('ui.dashboard.reportAReaction2', 'Report a reaction')}
                  >
                    <TriangleAlert size={15} strokeWidth={2} />
                  </button>
                </div>
              ) : (
                <button
                  className="dash-plan-generate-btn"
                  onClick={() => REMEDY_PAGE_PATH[type.id]
                    ? navigate(REMEDY_PAGE_PATH[type.id])
                    : generatePlan(type.id)}
                  disabled={generating[type.id]}
                >
                  {generating[type.id] ? (
                    <><span className="spinner" style={{ width: '16px', height: '16px', borderWidth: '2px' }} />{' '}{tr('ui.dashboard.generating', 'Generating…')}</>
                  ) : REMEDY_PAGE_PATH[type.id] ? (type.id === 'medicines' ? tr('ui.dashboard.openMedicines', '✦ Open Medicines') : tr('ui.dashboard.openRemedies', '✦ Open Remedies')) : tr('ui.dashboard.generatePlan', '✦ Generate Plan')}
                </button>
              )}
            </div>
          </m.div>
        ))}
      </m.div>
      )}

      {/* ── Quick nav cards ── */}
      <div className="dash-quick-nav">
        {[
          { label: tr('ui.dashboard.aiChat', 'AI Chat'),   Icon: MessageCircle, path: '/chat',     desc: tr('ui.dashboard.askYourWellnessAdvisorAnything', 'Ask your wellness advisor anything') },
          { label: tr('ui.dashboard.timeline', 'Timeline'),  Icon: TrendingUp,    path: '/timeline', desc: tr('ui.dashboard.trackYourHealthProgress', 'Track your health progress') },
          { label: tr('ui.dashboard.checkIn', 'Check-In'),  Icon: CircleCheck,   path: '/checkin',  desc: tr('ui.dashboard.logTodaySEnergyMood', 'Log today\'s energy & mood') },
        ].map((item, i) => (
          <m.div key={item.path} initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, delay: 0.3 + i * 0.1 }}>
            <Link to={item.path} className="dash-quick-card">
              <span className="dash-quick-icon"><item.Icon size={20} strokeWidth={2} /></span>
              <div className="dash-quick-info">
                <div className="dash-quick-label">{item.label}</div>
                <div className="dash-quick-desc">{item.desc}</div>
              </div>
              <span className="dash-quick-arrow">→</span>
            </Link>
          </m.div>
        ))}
      </div>
    </div>
  )
}

export default Dashboard
