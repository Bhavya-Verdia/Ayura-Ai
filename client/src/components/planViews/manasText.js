import { tr } from '../../lib/tr'

// Translated copies of engine/manas.py's notes. The server's English is the
// fallback, so a note the server adds before this file knows it still shows.

export function manasGuidanceText(feature, guidance) {
  if (!guidance) return null
  const texts = {
    'yoga.rajas': tr('ui.manas.yogaRajas2', 'Your answers lean Rajasika: an active, driven mind. Unless a condition in your plan calls for a stronger breath, your breathwork ends with a slow, calming one rather than a fast pumping one. The final relaxation matters as much as the poses: do not cut it.'),
    'yoga.tamas': tr('ui.manas.yogaTamas', 'Your answers lean Tamasika: a heavy, slow-to-start mind. Practise in the morning if you can, keep your eyes open in standing poses, and treat the final relaxation as rest, not sleep.'),
    'routine.rajas': tr('ui.manas.routineRajas', 'Your answers lean Rajasika. Your routine adds a longer wind-down and short pauses in the working day, to settle an active mind.'),
    'routine.tamas': tr('ui.manas.routineTamas', 'Your answers lean Tamasika. Your routine adds a firmer, brighter start to the day and no day sleep, to lift a heavy mind.'),
  }
  return texts[`${feature}.${guidance.guna}`] || guidance.note
}

export function manasSlotText(slot) {
  if (!slot?.manas_note) return null
  const texts = {
    'rajas.wind_down': tr('ui.manas.slotRajasWindDown', 'Rajas: screens off an hour before bed, not at bedtime. Five minutes of Bhramari or slow breathing, and write tomorrow\'s tasks down so the mind can let go of them.'),
    'rajas.work': tr('ui.manas.slotRajasWork', 'Rajas: a two-minute pause between tasks keeps the drive from running you.'),
    'tamas.morning_routine': tr('ui.manas.slotTamasMorning', 'Tamas: up at the first alarm, no snooze. Daylight in the first fifteen minutes: open the curtains or step outside.'),
    'tamas.rest': tr('ui.manas.slotTamasRest', 'Tamas: sit, do not lie down. Day sleep (Divaswapna) deepens Tamas.'),
  }
  return texts[slot.manas_note_key] || slot.manas_note
}
