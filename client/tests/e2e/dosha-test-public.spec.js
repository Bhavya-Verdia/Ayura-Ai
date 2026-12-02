import { test, expect } from '@playwright/test'
import { TRAIT_QUESTIONS, MANASA_TRAIT_IDS } from '../../src/pages/doshaQuiz/questions.js'

/* The dosha test on /dosha-test, with no account, and its hand-off into the
 * signed-in quiz. Mocked API: the scoring endpoint is held to the engine by
 * server/tests/test_dosha_public.py, this checks the screen around it. */

const PUBLIC_COUNT = TRAIT_QUESTIONS.filter((q) => !MANASA_TRAIT_IDS.includes(q.id)).length
const isApiUrl = (url) => url.pathname.startsWith('/api/')
// No analytics from a test run (see dosha-quiz-funnel.spec.js).
const isPostHog = (url) => /posthog/.test(url.pathname) || url.hostname.endsWith('posthog.com')

const PREVIEW = {
  prakriti: { vata: 55, pitta: 31, kapha: 14 },
  prakriti_dominant: 'vata',
  prakriti_secondary: 'pitta',
  constitution_type: 'vata',
  confidence: 'high',
  primary_gunas: [],
  contradictions: [],
  scoring_version: 3,
}

async function anonymous(page, previews) {
  await page.route(isPostHog, (route) => route.fulfill({ status: 200, contentType: 'application/javascript', body: 'export default {}' }))
  await page.route(isApiUrl, (route) => {
    const url = route.request().url()
    if (url.includes('/public/dosha-preview')) {
      previews.push(route.request().postDataJSON())
      return route.fulfill({ json: PREVIEW })
    }
    return route.fulfill({ status: 401, json: { detail: 'Not authenticated' } })
  })
}

test('the test runs on the page with no account, and the answers wait for sign-up', async ({ page }) => {
  const previews = []
  await anonymous(page, previews)
  await page.goto('/dosha-test')
  await page.getByRole('button', { name: /Start the test/ }).click()

  for (let i = 0; i < PUBLIC_COUNT; i++) {
    await expect(page.locator('.pdq-count')).toHaveText(`Question ${i + 1} of ${PUBLIC_COUNT}`)
    await page.locator('.pdq-option').first().click()
  }

  await expect(page.getByRole('heading', { name: 'You are Vata' })).toBeVisible()
  await expect(page.locator('.pdq-bar-pct').first()).toHaveText('55%')
  expect(previews).toHaveLength(1)
  expect(Object.keys(previews[0].physical_traits)).toHaveLength(PUBLIC_COUNT)

  const kept = await page.evaluate(() => JSON.parse(localStorage.getItem('ayura_pending_traits')))
  expect(Object.keys(kept.traits)).toHaveLength(PUBLIC_COUNT)
  await expect(page.getByRole('link', { name: /Get my free plan/ })).toHaveAttribute('href', '/register')
  await expect(page.getByRole('link', { name: /Read about Vata/ })).toHaveAttribute('href', '/vata')
})

test('the signed-in quiz continues from the carried answers', async ({ page }) => {
  await page.route(isPostHog, (route) => route.fulfill({ status: 200, contentType: 'application/javascript', body: 'export default {}' }))
  await page.route(isApiUrl, (route) => {
    if (route.request().url().includes('/profile/me')) {
      return route.fulfill({ json: { id: 'e2e', name: 'E2E', email: 'e2e@ayura.test', onboarding_complete: true, prakriti_locked: false } })
    }
    return route.fulfill({ json: {} })
  })
  await page.addInitScript((ids) => {
    const traits = Object.fromEntries(ids.map((id) => [id, 'vata']))
    localStorage.setItem('ayura_pending_traits', JSON.stringify({ traits, at: Date.now() }))
  }, TRAIT_QUESTIONS.filter((q) => !MANASA_TRAIT_IDS.includes(q.id)).map((q) => q.id))
  await page.goto('/dosha-quiz')
  await expect(page.getByText(`Question ${PUBLIC_COUNT + 1} of ${TRAIT_QUESTIONS.length}`)).toBeVisible()
  await expect(page.getByText(/answers from the free dosha test are kept/)).toBeVisible()
})

test('a dosha page and its German copy render', async ({ page }) => {
  await anonymous(page, [])
  await page.goto('/pitta')
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Pitta dosha')
  await expect(page.locator('link[rel="alternate"][hreflang="de"]')).toHaveAttribute('href', 'https://ayuraai.in/de/pitta')
  await page.goto('/de/pitta')
  await expect(page.locator('html')).toHaveAttribute('lang', 'de')
  await expect(page.locator('link[rel="canonical"]')).toHaveAttribute('href', 'https://ayuraai.in/de/pitta')
})
