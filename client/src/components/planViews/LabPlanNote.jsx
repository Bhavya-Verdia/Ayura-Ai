import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { FlaskConical, AlertTriangle } from 'lucide-react'
import { labsAPI } from '../../api/client'
import { tr } from '../../lib/tr'

// What the user's recent lab results change in this plan (server:
// services/lab_plan_rules). A plan made stricter by a result says which result; a
// result recorded after the plan was made says the plan does not reflect it yet.

function fmtDate(iso) {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

// The server's condition keys, named on screen in the reader's language.
function appliesAs(f) {
  const names = {
    diabetes_type2: tr('ui.labPlan.cond.diabetes', 'diabetes'),
    hypertension: tr('ui.labPlan.cond.hypertension', 'high blood pressure'),
    chronic_kidney_disease: tr('ui.labPlan.cond.kidney', 'kidney disease'),
    anemia: tr('ui.labPlan.cond.anaemia', 'anaemia'),
    hypothyroidism: tr('ui.labPlan.cond.hypothyroid', 'an underactive thyroid'),
    hyperthyroidism: tr('ui.labPlan.cond.hyperthyroid', 'an overactive thyroid'),
    high_cholesterol: tr('ui.labPlan.cond.cholesterol', 'high cholesterol'),
    hypertriglyceridemia: tr('ui.labPlan.cond.triglycerides', 'high triglycerides'),
    gout: tr('ui.labPlan.cond.gout', 'high uric acid (gout diet)'),
    vitamin_d_deficiency: tr('ui.labPlan.cond.vitaminD', 'vitamin D deficiency'),
    b12_deficiency: tr('ui.labPlan.cond.b12', 'vitamin B12 deficiency'),
    high_potassium: tr('ui.labPlan.cond.potassium', 'high potassium (potassium-rich foods held back)'),
  }
  return names[f.condition || f.flag] || f.applies_as
}

function newerThan(recordedAt, generatedAt) {
  if (!recordedAt || !generatedAt) return false
  const a = Date.parse(recordedAt)
  const b = Date.parse(generatedAt)
  return Number.isFinite(a) && Number.isFinite(b) && a > b
}

export function LabPlanNote({ planType, generatedAt }) {
  const { data } = useQuery({
    // Under ['labs'] so recording or deleting a result refreshes it.
    queryKey: ['labs', 'plan-effects'],
    queryFn: () => labsAPI.planEffects().then(r => r.data),
    staleTime: 5 * 60 * 1000,
  })
  if (!data) return null
  const blocked = (data.blocked_features || []).includes(planType)
  const findings = (data.findings || []).filter(f => !f.already_declared)
  if (!blocked && findings.length === 0) return null

  return (
    <div className={`lab-plan-note${blocked ? ' lab-plan-note--urgent' : ''}`} role={blocked ? 'alert' : 'note'}>
      {blocked && (
        <p className="lab-plan-note-urgent">
          <AlertTriangle size={15} strokeWidth={2.2} aria-hidden="true" />
          <span>{tr('ui.labPlan.urgent', 'A recent result ({{tests}}) is in the range where a doctor should see you today. We are not making new plans of this kind until you add a newer result. Follow this plan only if your doctor agrees.', { tests: (data.urgent || []).map(u => `${u.label} ${u.value} ${u.unit}`).join(', ') })}</span>
        </p>
      )}
      {findings.length > 0 && (
        <>
          <p className="lab-plan-note-head">
            <FlaskConical size={14} strokeWidth={2} aria-hidden="true" />
            <span>{tr('ui.labPlan.head', 'Your lab results make this plan stricter')}</span>
          </p>
          <ul className="lab-plan-note-list">
            {findings.map(f => (
              <li key={`${f.test}-${f.applies_as}`}>
                {tr('ui.labPlan.finding2', 'Follows the rules for {{condition}}: your {{test}} was {{value}} {{unit}} on {{date}}.', {
                  condition: appliesAs(f), test: f.label, value: f.value, unit: f.unit,
                  date: fmtDate(f.taken_on),
                })}
                {newerThan(f.recorded_at, generatedAt) && (
                  <strong className="lab-plan-note-stale">{' '}{tr('ui.labPlan.stale', 'Added after this plan was made: regenerate the plan to apply it.')}</strong>
                )}
              </li>
            ))}
          </ul>
          <p className="lab-plan-note-foot">
            {tr('ui.labPlan.foot', 'A single result is not a diagnosis; your doctor confirms it. A newer normal result lifts these rules.')}{' '}
            <Link to="/progress" className="lab-plan-note-link">{tr('ui.labPlan.manage', 'Your lab results')}</Link>
          </p>
        </>
      )}
    </div>
  )
}
