import { Wind, Flame, Waves } from 'lucide-react'

export const DOSHA_COLORS = {
  vata: 'var(--vata-color, #a08cf0)',
  pitta: 'var(--pitta-color, #fb923c)',
  kapha: 'var(--kapha-color, #5cab74)',
  satva: '#10b981',
  rajas: '#f59e0b',
  tamas: '#6366f1',
}

export const DOSHA_LABELS = { vata: 'Vata', pitta: 'Pitta', kapha: 'Kapha', satva: 'Satva', rajas: 'Rajas', tamas: 'Tamas' }
export const DOSHA_ICONS = { vata: Wind, pitta: Flame, kapha: Waves }

export const DOSHA_GUNAS = {
  vata:  ['Ruksha (dry)', 'Laghu (light)', 'Sheeta (cold)', 'Khara (rough)', 'Chala (mobile)'],
  pitta: ['Ushna (hot)', 'Tikshna (sharp)', 'Sara (flowing)', 'Laghu (light)', 'Snigdha (glossy)'],
  kapha: ['Guru (heavy)', 'Manda (slow)', 'Snigdha (oily)', 'Sthira (stable)', 'Sheeta (cold)'],
}

export const CHARAKA_REFS = {
  vata:      'Charaka Samhita, Vimana Sthana 8 — Prakriti Prakarana',
  pitta:     'Charaka Samhita, Vimana Sthana 8 — Prakriti Prakarana',
  kapha:     'Charaka Samhita, Vimana Sthana 8 — Prakriti Prakarana',
  tridoshic: 'Ashtanga Hridayam, Sharira Sthana 3 — Sama Tridosha type',
}

export const CLASSICAL_TYPE_DISPLAY = {
  vata:        'Vata Prakriti',
  pitta:       'Pitta Prakriti',
  kapha:       'Kapha Prakriti',
  vata_pitta:  'Vata-Pitta Prakriti (Dvidoshaja)',
  pitta_vata:  'Pitta-Vata Prakriti (Dvidoshaja)',
  pitta_kapha: 'Pitta-Kapha Prakriti (Dvidoshaja)',
  kapha_pitta: 'Kapha-Pitta Prakriti (Dvidoshaja)',
  vata_kapha:  'Vata-Kapha Prakriti (Dvidoshaja)',
  kapha_vata:  'Kapha-Vata Prakriti (Dvidoshaja)',
  tridoshic:   'Sama Tridosha Prakriti (Sannipata)',
}

export const AMA_COLORS = {
  none:     'var(--ayura-teal, #5cab74)',
  low:      'var(--ayura-teal, #5cab74)',
  mild:     'var(--ayura-amber, #f59e0b)',
  moderate: '#fb923c',
  high:     '#f87171',
}

// Generated from the instrument: the priority label is derived from each answer's
// scoring weight, so it cannot disagree with how the answer is actually counted.
export { TRAIT_PRIORITY_LABEL, TRAIT_DISPLAY_NAMES } from './instrument.generated'
