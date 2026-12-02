/* Answers from the public dosha test on /dosha-test, waiting for an account.
 *
 * A visitor who takes the test and then signs up must not answer the same 22
 * questions again: that is the drop-off the public test exists to remove. The
 * answers stay in this browser only (never sent anywhere until the signed-in quiz
 * submits them) and expire after 30 days. DoshaQuiz reads them, starts at the
 * first question they do not cover, and clears them once its assessment is saved.
 */
import { TRAIT_QUESTIONS } from './questions'

const KEY = 'ayura_pending_traits'
const MAX_AGE_MS = 30 * 24 * 60 * 60 * 1000
const ANSWER = /^(vata|pitta|kapha|sama)(\+(vata|pitta|kapha|sama))?$/
const VALID_IDS = new Set(TRAIT_QUESTIONS.map((q) => q.id))

export function savePendingTraits(traits) {
  try {
    localStorage.setItem(KEY, JSON.stringify({ traits, at: Date.now() }))
  } catch { /* private mode: the signed-in quiz just asks again */ }
}

export function readPendingTraits() {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) || 'null')
    if (!raw || typeof raw.traits !== 'object' || Date.now() - (raw.at || 0) > MAX_AGE_MS) return null
    // Only known questions with well-formed answers: this is user-writable storage.
    const traits = Object.fromEntries(
      Object.entries(raw.traits).filter(([k, v]) => VALID_IDS.has(k) && typeof v === 'string' && ANSWER.test(v)),
    )
    return Object.keys(traits).length ? traits : null
  } catch {
    return null
  }
}

export function clearPendingTraits() {
  try { localStorage.removeItem(KEY) } catch { /* nothing to clear */ }
}
