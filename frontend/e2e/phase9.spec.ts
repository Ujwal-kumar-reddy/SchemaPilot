import { randomUUID } from 'node:crypto'
import { createRequire } from 'node:module'
import { expect, test, type Page } from '@playwright/test'
import type { AxeResults } from 'axe-core'

const require = createRequire(import.meta.url)
const live = process.env.PLAYWRIGHT_LIVE_URL
const widths = [320, 375, 768, 1024, 1440, 1920]

async function viewportAudit(page: Page, label: string) {
  const original = page.viewportSize()
  for (const width of widths) {
    await page.setViewportSize({ width, height: 900 })
    expect.soft(await page.evaluate(() => document.documentElement.scrollWidth), label + ' at ' + width).toBeLessThanOrEqual(width)
  }
  if (original) await page.setViewportSize(original)
}

async function accessibility(page: Page, label: string) {
  await page.addScriptTag({ path: require.resolve('axe-core/axe.min.js') })
  const result = await page.evaluate(async () => {
    const axe = (window as unknown as { axe: typeof import('axe-core') }).axe
    return axe.run({ runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] } })
  }) as AxeResults
  expect.soft(result.violations.map((item) => ({ id: item.id, nodes: item.nodes.map((node) => node.target) })), label).toEqual([])
}

test('shows analytics failure and recovers to a genuine empty state', async ({ page }) => {
  let failure = true
  await page.route('**/api/v1/users/me', (route) => route.fulfill({ json: {
    id: 'workspace-test-user', email: 'engineer@example.com', expires_at: new Date(Date.now() + 3600_000).toISOString(),
  } }))
  await page.route('**/api/v1/workspace/analytics?*', (route) => failure
    ? route.fulfill({ status: 503, json: { detail: { message: 'Analytics unavailable.' } } })
    : route.fulfill({ json: {
      repositories: [], counts: { repository: 0, snapshot: 0, comparison: 0, assessment: 0, migration: 0, investigation: 0, validated: 0 },
      severity: { critical: 0, high: 0, medium: 0, low: 0, informational: 0 },
      sandbox: { passed: 0, failed: 0, unavailable: 0, cleanup_failed: 0 }, activity: [], next_offset: null,
    } }))
  await page.goto('/workspace')
  await expect(page.getByRole('alert').filter({ hasText: 'Analytics unavailable.' })).toBeVisible()
  failure = false
  await page.getByRole('button', { name: 'Retry analytics' }).click()
  await expect(page.getByRole('heading', { name: 'No matching activity' })).toBeVisible()
})

test('reviews the real fictional demo, downloads reports and audits the workspace', async ({ page, isMobile }) => {
  test.skip(!live, 'Requires the live Phase 9 backend.')
  test.setTimeout(180_000)
  for (const [path, name] of [['/', 'Landing'], ['/login', 'Login'], ['/register', 'Registration']]) {
    await page.goto(path)
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    await viewportAudit(page, name)
    await accessibility(page, name)
  }
  const email = 'schemapilot-phase9-' + randomUUID() + '@example.com'
  test.info().annotations.push({ type: 'phase_9_test_email', description: email })
  const origin = new URL(live!).origin
  const signUp = await page.request.post('/api/v1/auth/register', {
    headers: { Origin: origin }, data: { email, password: 'phase nine browser fixture only' },
  })
  expect(signUp.status()).toBe(201)
  await page.goto('/workspace')
  await expect(page.getByRole('heading', { name: 'No matching activity' })).toBeVisible()
  await page.getByRole('button', { name: 'Open demo project' }).click()
  await expect(page.getByRole('link', { name: 'Add a booking note', exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Saved snapshots 0' })).toBeVisible()
  await page.getByRole('checkbox', { name: 'Include demo' }).check()
  await expect(page.getByRole('button', { name: 'Saved snapshots 5' })).toBeVisible()
  await page.getByLabel('Period').selectOption('7')
  await expect(page.getByRole('button', { name: 'Saved snapshots 5' })).toBeVisible()
  await page.getByRole('link', { name: 'Add a booking note', exact: true }).click()
  await expect(page.getByText('public.bookings.notes', { exact: true })).toBeVisible()
  await viewportAudit(page, 'Schema comparison')
  await accessibility(page, 'Schema comparison')
  const schemaPdf = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Download PDF report' }).click()
  const pdf = await schemaPdf
  expect(pdf.suggestedFilename()).toBe('schemapilot-schema-comparison.pdf')
  if (!isMobile && process.env.PHASE9_CAPTURE === '1') await pdf.saveAs('../.venv/phase9-schema-report.pdf')

  await page.getByRole('button', { name: 'Explorer', exact: true }).click()
  await page.getByRole('button', { name: 'Tables and relationships' }).click()
  await page.getByRole('button', { name: 'public.bookings', exact: true }).click()
  await expect(page.getByRole('region', { name: 'Table details' })).toBeVisible()
  await viewportAudit(page, 'Schema explorer')
  await accessibility(page, 'Schema explorer table view')
  await page.getByRole('button', { name: 'Comparison', exact: true }).click()
  await page.getByRole('link', { name: 'Analyze migration risk' }).click()
  await page.getByRole('button', { name: 'Run risk analysis' }).click()
  await expect(page.getByRole('link', { name: 'Open migration review' })).toBeVisible()
  const riskURL = page.url()
  await viewportAudit(page, 'Risk assessment')
  await accessibility(page, 'Risk assessment')
  await page.getByRole('link', { name: 'Open AI investigation' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'AI migration investigation' })).toBeVisible()
  await viewportAudit(page, 'AI investigation')
  await accessibility(page, 'AI investigation')

  await page.goto(riskURL)
  await page.getByRole('link', { name: 'Open migration review' }).click()
  await page.getByRole('button', { name: 'Generate draft' }).click()
  await expect(page.getByRole('textbox', { name: 'Forward SQL' })).toBeVisible()
  await viewportAudit(page, 'Migration editor')
  await accessibility(page, 'Migration editor')
  await page.getByRole('button', { name: 'Validation', exact: true }).click()
  await page.getByRole('button', { name: 'Validate SQL' }).click()
  await expect(page.getByText(/Static result · passed/)).toBeVisible()
  await viewportAudit(page, 'Sandbox validation')
  await accessibility(page, 'Sandbox validation')
  await page.getByRole('button', { name: 'Review', exact: true }).click()
  const download = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Download JSON report' }).click()
  expect((await download).suggestedFilename()).toBe('schemapilot-migration-validation.json')
  const migrationURL = page.url()
  await page.goto('/workspace/models')
  await expect(page.getByRole('heading', { name: 'Experiment history' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Stress holdout and error analysis' })).toBeVisible()
  const decisionTree = page.getByRole('region', { name: 'Experiment comparison' }).getByRole('row').filter({ hasText: 'Decision tree · stress' })
  await expect(decisionTree.getByRole('cell', { name: '0.389', exact: true })).toBeVisible()
  await viewportAudit(page, 'Experimental ML')
  await accessibility(page, 'ML evaluation')
  await page.goto('/workspace#history')
  await page.getByRole('checkbox', { name: 'Include demo' }).check()
  await expect(page.getByRole('heading', { name: 'Migration drafts' })).toBeVisible()
  await expect(page.getByRole('link', { name: /Baseline → Add a booking note/ })).toBeVisible({ timeout: 15_000 })
  await viewportAudit(page, 'Workspace, repositories, history and settings')
  await accessibility(page, 'Workspace light theme')
  await page.getByRole('button', { name: 'Switch to dark theme' }).click()
  await accessibility(page, 'Workspace dark theme')

  if (process.env.PHASE9_CAPTURE === '1') {
    if (isMobile) {
      await page.setViewportSize({ width: 390, height: 844 })
      await page.goto(migrationURL)
      await expect(page.getByRole('textbox', { name: 'Forward SQL' })).toBeVisible()
      await page.screenshot({ path: '../docs/screenshots/phase9-migration-mobile.png', fullPage: true, animations: 'disabled' })
    } else {
      const demo = await (await page.request.post('/api/v1/workspace/demo', { headers: { Origin: origin } })).json()
      const destructive = { before: demo.baseline, after: demo.scenarios[1].snapshot_id }
      expect((await page.request.post('/api/v1/schema/comparisons', { headers: { Origin: origin }, data: destructive })).ok()).toBeTruthy()
      expect((await page.request.post('/api/v1/risk/analyses', { headers: { Origin: origin }, data: destructive })).ok()).toBeTruthy()
      await page.setViewportSize({ width: 1440, height: 1080 })
      await page.goto('/workspace')
      await page.getByRole('button', { name: 'Switch to light theme' }).click()
      await page.getByRole('checkbox', { name: 'Include demo' }).check()
      await expect(page.getByRole('button', { name: 'Completed comparisons 2' })).toBeVisible()
      await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }))
      await page.screenshot({ path: '../docs/screenshots/phase9-dashboard-desktop.png', animations: 'disabled' })
    }
  }
})
