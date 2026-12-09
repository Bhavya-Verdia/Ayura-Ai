import { useQuery } from '@tanstack/react-query'
import { RefreshCw } from 'lucide-react'
import { plansAPI } from '../../api/client'
import { tr } from '../../lib/tr'

// "Your health details changed since this plan was made" (server:
// services/plan_freshness). Shown only on the feature's latest plan, and only when an
// input that feature actually reads has moved.

const titleCase = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : '')

function changedText(key, f) {
  const names = {
    conditions: tr('ui.planStale.conditions', 'your health conditions'),
    medications: tr('ui.planStale.medications', 'your medicines'),
    allergies: tr('ui.planStale.allergies', 'your allergies'),
    pregnancy: tr('ui.planStale.pregnancy', 'your pregnancy status'),
    injuries: tr('ui.planStale.injuries', 'your injuries'),
    vikriti: tr('ui.planStale.vikriti', 'your current imbalance (Vikriti)'),
    prakriti: tr('ui.planStale.prakriti', 'your constitution (Prakriti)'),
    agni: tr('ui.planStale.agni', 'your digestion (Agni)'),
    ama: tr('ui.planStale.ama', 'your Ama level'),
    ojas: tr('ui.planStale.ojas', 'your Ojas level'),
    weight_bucket: tr('ui.planStale.weight', 'your weight'),
    lab_flags: tr('ui.planStale.labs', 'your lab results'),
    manas: tr('ui.planStale.manas', 'your mental constitution (Manas)'),
    season: f?.season
      ? tr('ui.planStale.seasonFromTo', 'the season ({{from}} → {{to}})', {
        from: titleCase(f.season.built_for), to: titleCase(f.season.now) })
      : tr('ui.planStale.season', 'the season'),
    gym_yoga: tr('ui.planStale.gymYoga', 'your gym or yoga plan'),
  }
  return names[key] || key
}

export function PlanStaleNote({ planType, planIds, onRegenerate }) {
  const { data } = useQuery({
    queryKey: ['plans', 'freshness'],
    queryFn: () => plansAPI.freshness().then(r => r.data),
    staleTime: 30 * 1000,
  })
  const f = data?.[planType]
  if (!f?.stale) return null
  // Only on the plan the verdict is about: an older plan from history is not it.
  const ids = (planIds || []).filter(Boolean)
  if (ids.length && !ids.includes(f.plan_id)) return null

  return (
    <div className="plan-stale-note" role="status">
      <RefreshCw size={15} strokeWidth={2} aria-hidden="true" />
      <p>
        {tr('ui.planStale.text2', 'Changed since this plan was made: {{what}}. The plan does not reflect it yet.', {
          what: f.changed.map(k => changedText(k, f)).join(', '),
        })}
      </p>
      {onRegenerate && (
        <button type="button" className="btn btn-primary btn-sm" onClick={onRegenerate}>
          {tr('ui.planStale.update', 'Update the plan')}
        </button>
      )}
    </div>
  )
}
