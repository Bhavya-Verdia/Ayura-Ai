import { test, expect } from '@playwright/test'

// The app-wide `user` (AuthContext.mapProfileToUser) carried only seven fields from
// the first commit until 2026-12, while the Dashboard read vikriti_scores,
// last_vikriti_checkin, prakriti_recompute_available, dosha_scores and more from it.
// Every card below was written, reviewed and never once rendered. Mocked API.

const days = (n) => new Date(Date.now() - n * 864e5).toISOString()
const BASE = {
  id: 'e2e-user', name: 'Asha', email: 'asha@ayura.test', onboarding_complete: true,
  is_admin: false, dominant_dosha: 'pitta', vikriti_dominant: 'pitta',
  dosha_scores: { vata: 25, pitta: 50, kapha: 25 },
  vikriti_scores: { vata: 30, pitta: 45, kapha: 25 },
}

async function dashboardWith(page, profile) {
  await page.addInitScript(() => { try { localStorage.setItem('ayura.returningUser', '1') } catch { /* */ } })
  await page.route((url) => url.pathname.startsWith('/api/'), (route) => {
    if (route.request().url().includes('/profile/me')) return route.fulfill({ json: { ...BASE, ...profile } })
    return route.fulfill({ json: {} })
  })
  await page.goto('/dashboard')
}

test('the weekly check-in prompt appears a week after the last check-in', async ({ page }) => {
  await dashboardWith(page, { last_vikriti_checkin: days(10) })
  await expect(page.getByText('Time for your weekly check-in')).toBeVisible()
})

test('the dosha percentages are the assessed ones', async ({ page }) => {
  await dashboardWith(page, {})
  await expect(page.getByText('Kapha', { exact: true }).first()).toBeVisible()
  await expect(page.locator('body')).toContainText('50')
})

test('the dosha validation card waits 14 days after the assessment', async ({ page }) => {
  await dashboardWith(page, { dosha_assessed_at: days(20) })
  await expect(page.locator('.dvc-card')).toBeVisible()
})

test('the rescore banner shows when the stored Prakriti predates the scorer', async ({ page }) => {
  await dashboardWith(page, { prakriti_recompute_available: true })
  await expect(page.getByText(/improved how constitutions are scored/)).toBeVisible()
})
