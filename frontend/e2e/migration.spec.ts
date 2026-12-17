import { randomUUID } from 'node:crypto'
import { expect, test, type Page } from '@playwright/test'

const liveURL = process.env.PLAYWRIGHT_LIVE_URL
test.use({ actionTimeout: 15_000, colorScheme: 'light' })
test.describe.configure({ timeout: 150_000 })

async function capture(page: Page, origin: string, label: string, sql: string) {
  const uploaded = await page.request.post('/api/v1/repositories/uploads/sql', {
    headers: { Origin: origin, 'Content-Type': 'application/sql', 'X-Upload-Name': label + '.sql' }, data: sql,
  })
  expect(uploaded.status()).toBe(201)
  const repo = (await uploaded.json()).id
  const path = '/api/v1/repositories/' + repo + '/files'
  const listing = await page.request.get(path)
  expect(listing.status()).toBe(200)
  const response = await page.request.post('/api/v1/schema/repositories/' + repo + '/extract', {
    headers: { Origin: origin }, data: { label, file_ids: [(await listing.json())[0].id] },
  })
  expect(response.status()).toBe(201)
  return { repository: repo as string, snapshot: (await response.json()).snapshot.id as string }
}

test('edits, reviews, validates in disposable PostgreSQL, and exports a real migration', async ({ page, isMobile }) => {
  test.skip(!liveURL || process.env.PLAYWRIGHT_SANDBOX_ENABLED !== '1', 'Requires the Phase 8 API and a dedicated PostgreSQL sandbox.')
  const origin = new URL(liveURL!).origin
  const email = 'schemapilot-migration-' + randomUUID() + '@example.com'
  const password = 'phase ten migration review browser test'
  test.info().annotations.push({ type: 'phase_8_test_email', description: email })
  if (isMobile) await page.setViewportSize({ width: 320, height: 760 })
  await page.goto('/register')
  await page.getByLabel('Email address', { exact: true }).fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Create an account' }).click()
  await expect(page.getByRole('heading', { name: 'Workspace overview' })).toBeVisible()
  await page.getByRole('button', { name: 'Sign out', exact: true }).click()
  await page.getByLabel('Email address', { exact: true }).fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Workspace overview' })).toBeVisible()
  const before = await capture(page, origin, 'prior migration', 'CREATE TABLE accounts(id int PRIMARY KEY);')
  const after = await capture(page, origin, 'target migration', 'CREATE TABLE accounts(id int PRIMARY KEY, active boolean DEFAULT true);')
  const schema = '/workspace/schema/' + after.repository
  await page.goto(schema + '?snapshot=' + after.snapshot)
  await expect(page.getByRole('region', { name: 'Schema dependency graph' })).toBeVisible()
  await page.getByRole('button', { name: 'Tables and relationships' }).click()
  await page.getByRole('button', { name: 'public.accounts', exact: true }).click()
  await expect(page.getByRole('region', { name: 'Table details' })).toContainText('active')
  await page.goto(schema + '?' + new URLSearchParams({ view: 'compare', before: before.snapshot, after: after.snapshot, run: '1' }))
  await expect(page.getByText('public.accounts.active', { exact: true })).toBeVisible()
  await page.getByRole('link', { name: 'Analyze migration risk' }).click()
  await page.getByRole('button', { name: 'Run risk analysis' }).click()
  await expect(page.getByRole('link', { name: 'Open migration review' })).toBeVisible()
  const assessmentURL = page.url()
  const analysis = new URL(assessmentURL).searchParams.get('analysis')
  expect(analysis).toBeTruthy()
  if (process.env.PLAYWRIGHT_ML_ENABLED === '1') {
    await page.getByRole('button', { name: 'Get experimental prediction' }).click()
    await expect(page.getByText('Low risk score', { exact: true })).toBeVisible({ timeout: 15_000 })
    await page.getByRole('region', { name: 'ML risk classification' }).getByRole('link', { name: 'Model evaluation' }).click()
    await expect(page.getByRole('heading', { name: 'Experiment history' })).toBeVisible()
    await page.goto(assessmentURL)
  }
  await page.getByRole('link', { name: 'Open AI investigation' }).click()
  await expect(page.getByRole('button', { name: 'Start investigation' })).toBeDisabled()
  const scope = '/api/v1/investigations/analyses/' + analysis
  const headers = { Origin: origin }
  const data = { consent: false, consent_version: 'investigation-disclosure.v1' }
  expect((await page.request.post(scope, { headers, data })).status()).toBe(403)
  const provider = await (await page.request.get('/api/v1/investigations/provider')).json()
  if (provider.configuration === 'unconfigured') {
    await expect(page.getByText('Groq is not configured on this deployment.')).toBeVisible()
    expect((await page.request.post(scope, { headers, data: { ...data, consent: true } })).status()).toBe(503)
  }
  await page.goto(assessmentURL)
  await page.getByRole('link', { name: 'Open migration review' }).click()
  await expect(page.getByRole('heading', { name: 'Migration review' })).toBeVisible()
  await page.getByRole('button', { name: 'Generate draft' }).click()
  const editor = page.getByRole('textbox', { name: 'Forward SQL' })
  await expect(editor).toContainText('ADD COLUMN')
  await page.getByText('Rollback review', { exact: true }).click()
  await page.getByRole('button', { name: 'Copy suggestion into rollback editor' }).click()
  await page.getByLabel('I reviewed this rollback SQL.').check()
  await editor.fill('-- Reviewed SQL\n' + (await editor.innerText()).trim())
  await page.getByRole('button', { name: 'SQL comparison' }).click()
  await expect(page.getByLabel('SQL changes')).toContainText('+ -- Reviewed SQL')
  await page.getByRole('button', { name: 'Editor', exact: true }).click()
  await page.getByRole('button', { name: 'Save draft version' }).click()
  await expect(page.getByText('Draft version saved.')).toBeVisible()
  await page.getByRole('button', { name: 'Review', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Export forward SQL' })).toBeDisabled()
  await page.getByRole('button', { name: 'Start review' }).click()
  await expect(page.getByText('Status · under review')).toBeVisible()
  await page.getByRole('button', { name: 'Validation', exact: true }).click()
  await page.getByRole('button', { name: 'Validate SQL' }).click()
  await expect(page.getByText(/Static result · passed/)).toBeVisible()
  await expect(page.getByRole('button', { name: 'Run sandbox validation' })).toBeDisabled()
  await page.getByLabel('I approve running this saved version in the disposable sandbox.').check()
  await page.getByLabel('Also test the human-reviewed rollback.').check()
  await page.getByRole('button', { name: 'Run sandbox validation' }).click()
  await expect(page.getByText(/Target catalog · matches · Rollback · passed · Cleanup · verified/)).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText('Existing rows and clients')).toBeVisible()
  await page.getByRole('button', { name: 'Switch to dark theme' }).click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth))
  await page.getByRole('button', { name: 'Review', exact: true }).click()
  await page.getByRole('button', { name: 'Approve reviewed SQL' }).click()
  await expect(page.getByText('Status · approved')).toBeVisible()
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('button', { name: 'Export forward SQL' }).click(),
  ])
  expect(download.suggestedFilename()).toBe('migration-2-forward.sql')
  await expect(page.getByText('Status · exported')).toBeVisible()
  for (const format of ['PDF', 'JSON', 'CSV']) {
    const [report] = await Promise.all([
      page.waitForEvent('download'),
      page.getByRole('button', { name: 'Download ' + format + ' report' }).click(),
    ])
    expect(report.suggestedFilename()).toBe('schemapilot-migration-validation.' + format.toLowerCase())
  }
  await page.getByRole('link', { name: 'Open migration investigation' }).click()
  await expect(page.getByLabel('Migration investigation focus')).toBeVisible()
  await page.goto('/workspace')
  await page.getByRole('button', { name: 'Sign out', exact: true }).click()
  await expect(page).toHaveURL(/\/login$/)
  expect((await page.request.get('/api/v1/users/me')).status()).toBe(401)
})
