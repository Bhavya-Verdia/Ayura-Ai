import { useQuery } from '@tanstack/react-query'
import { CalendarClock } from 'lucide-react'
import { plansAPI } from '../../api/client'
import { tr } from '../../lib/tr'

// Days where the gym plan's strength session and the yoga plan's strong session fall
// together (server: services/week_load). Shown on both plans; changes neither.

const DAY_KEYS = {
  Monday: 'monday', Tuesday: 'tuesday', Wednesday: 'wednesday', Thursday: 'thursday',
  Friday: 'friday', Saturday: 'saturday', Sunday: 'sunday',
}

function dayName(name) {
  const names = {
    monday: tr('ui.weekLoad.monday', 'Monday'), tuesday: tr('ui.weekLoad.tuesday', 'Tuesday'),
    wednesday: tr('ui.weekLoad.wednesday', 'Wednesday'), thursday: tr('ui.weekLoad.thursday', 'Thursday'),
    friday: tr('ui.weekLoad.friday', 'Friday'), saturday: tr('ui.weekLoad.saturday', 'Saturday'),
    sunday: tr('ui.weekLoad.sunday', 'Sunday'),
  }
  return names[DAY_KEYS[name]] || name
}

export function WeekLoadNote() {
  const { data } = useQuery({
    queryKey: ['plans', 'week-load'],
    queryFn: () => plansAPI.weekLoad().then(r => r.data),
    staleTime: 60 * 1000,
  })
  const days = (data?.clashes || []).map(c => dayName(c.day_name))
  if (!days.length) return null
  const easier = (data?.easier_days || []).map(dayName)
  return (
    <div className="week-load-note" role="note">
      <CalendarClock size={15} strokeWidth={2} aria-hidden="true" />
      <p>
        {tr('ui.weekLoad.clash', 'Hard on both plans the same day: {{days}}. A strength session and a strong yoga session together leave little to recover with. On those days, keep the yoga gentle or move it.', { days: days.join(', ') })}
        {easier.length > 0 && (
          <>{' '}{tr('ui.weekLoad.easier', 'Your gym recovery days suit it: {{days}}.', { days: easier.join(', ') })}</>
        )}
      </p>
    </div>
  )
}
