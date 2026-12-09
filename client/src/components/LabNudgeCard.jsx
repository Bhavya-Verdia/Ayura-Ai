import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { FlaskConical, X } from 'lucide-react'
import { labsAPI } from '../api/client'
import { tr } from '../lib/tr'

const DISMISS_KEY = 'ayura.labNudgeDismissed'

function dismissedAlready() {
  try { return localStorage.getItem(DISMISS_KEY) === '1' } catch { return false }
}

// Shown on the Dashboard to someone who has recorded no lab results: an invitation,
// never a requirement. Plans are built the same way without results; a result only
// makes them stricter (services/lab_plan_rules). Dismissed once, it stays away.
export default function LabNudgeCard() {
  const [dismissed, setDismissed] = useState(dismissedAlready)
  const { data, isSuccess } = useQuery({
    // Same key and payload as the Progress page's LabResults, so they share a cache.
    queryKey: ['labs'],
    queryFn: () => labsAPI.list().then(r => r.data),
    staleTime: 60 * 1000,
    enabled: !dismissed,
  })
  const none = isSuccess && Array.isArray(data?.history) && data.history.length === 0
  if (dismissed || !none) return null

  function dismiss() {
    try { localStorage.setItem(DISMISS_KEY, '1') } catch { /* private mode */ }
    setDismissed(true)
  }

  return (
    <aside className="lab-nudge-card" aria-labelledby="lab-nudge-title">
      <FlaskConical className="lab-nudge-icon" size={22} strokeWidth={2} aria-hidden="true" />
      <div className="lab-nudge-body">
        <h3 id="lab-nudge-title" className="lab-nudge-title">{tr('ui.labNudge.title', 'Have a recent blood test?')}</h3>
        <p className="lab-nudge-text">{tr('ui.labNudge.text', 'Add it to make your plans safer. A result such as HbA1c, kidney function or blood pressure lets your diet, workouts and herbs follow the right precautions. You can upload a photo or PDF of the report. Optional, and nothing changes without it.')}</p>
        <Link to="/progress#labs" className="lab-nudge-cta">{tr('ui.labNudge.cta', 'Add lab results')}</Link>
      </div>
      <button type="button" className="lab-nudge-close" onClick={dismiss}
        aria-label={tr('ui.labNudge.dismiss', 'Not now, hide this')}>
        <X size={16} />
      </button>
    </aside>
  )
}
