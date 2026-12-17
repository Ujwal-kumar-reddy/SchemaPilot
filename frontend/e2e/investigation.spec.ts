import { randomUUID } from 'node:crypto'
import { expect, test, type Page } from '@playwright/test'

const liveURL = process.env.PLAYWRIGHT_LIVE_URL
test.use({ actionTimeout: 15_000, colorScheme: 'light' })
test.describe.configure({ timeout: 95_000 })

async function snapshot(page: Page, origin: string, title: string, sql: string) {
  const uploaded = await page.request.post('/api/v1/repositories/uploads/sql', {
    headers: { Origin: origin, 'Content-Type': 'application/sql', 'X-Upload-Name': title + '.sql' }, data: sql,
  })
  expect(uploaded.status()).toBe(201)
  const repository = (await uploaded.json()).id
  const files = await page.request.get('/api/v1/repositories/' + repository + '/files')
  expect(files.status()).toBe(200)
  const source = (await files.json())[0].id
  const result = await page.request.post('/api/v1/schema/repositories/' + repository + '/extract', {
    headers: { Origin: origin }, data: { label: title, file_ids: [source] },
  })
  expect(result.status()).toBe(201)
  return (await result.json()).snapshot.id
}

test('consents, handles a provider failure, and inspects cited evidence on a real assessment', async ({ page, isMobile }) => {
  test.skip(!liveURL, 'Requires a live SchemaPilot assessment API. Groq responses are mocked in this browser test.')
  const origin = new URL(liveURL!).origin
  const email = 'schemapilot-ai-' + randomUUID() + '@example.com'
  test.info().annotations.push({ type: 'phase_7_test_email', description: email })
  const registered = await page.request.post('/api/v1/auth/register', {
    headers: { Origin: origin }, data: { email, password: 'schema pilot investigation browser testing' },
  })
  expect(registered.status()).toBe(201)
  if (isMobile) await page.setViewportSize({ width: 320, height: 750 })
  const before = await snapshot(page, origin, 'before', 'CREATE TABLE customer(id int, obsolete text);')
  const after = await snapshot(page, origin, 'after', 'CREATE TABLE customer(id int);')
  const response = await page.request.post('/api/v1/risk/analyses', { headers: { Origin: origin }, data: { before, after } })
  expect(response.status()).toBe(200)
  const analysis = (await response.json()).id
  const path = '/api/v1/investigations/analyses/' + analysis
  const assessment = '/workspace/risk?analysis=' + analysis
  await page.goto(assessment)
  await expect(page.getByText('Rule-based assessment', { exact: true })).toBeVisible()

  let attempts = 0
  const model = 'fixture-model'
  const evidence = { id: 'F1', description: 'Column removed', object_name: 'public.customer.obsolete',
    severity: 'high', finding_id: 'fixture-finding', source_locations: ['before.sql:1'] }
  const statement = { text: 'Check whether older writers still use the removed column.', evidence: ['F1', 'S1'] }
  await page.route('**/api/v1/investigations/provider', (route) =>
    route.fulfill({ json: { provider: 'groq', configuration: 'configured', availability: 'unverified', model } }))
  await page.route('**/api/v1/investigations/provider/check', (route) =>
    route.fulfill({ json: { provider: 'groq', configuration: 'configured', availability: 'available', model } }))
  let releaseProvider: () => void = () => undefined
  const providerGate = new Promise<void>((resolve) => { releaseProvider = resolve })
  await page.route('**' + path, async (route) => {
    if (route.request().method() === 'GET') {
      await route.fulfill({ json: attempts ? [{
        id: 'fixture-failed', created_at: '2026-12-14T09:00:00Z', model, finding_id: null, status: 'failed',
      }] : [] })
      return
    }
    attempts += 1
    const consent = route.request().postDataJSON()
    expect(consent).toMatchObject({ consent: true, consent_version: 'investigation-disclosure.v1' })
    if (attempts === 1) {
      await providerGate
      await route.fulfill({ status: 503, json: { detail: { message: 'Groq is temporarily unavailable.' } } })
      return
    }
    await route.fulfill({ status: 201, json: {
      id: randomUUID(), created_at: '2026-12-14T10:00:00Z', model, finding_id: null,
      summary: statement, confirmed_findings: [evidence], potential_impacts: [statement],
      supporting_evidence: [evidence], recommendations: [statement], migration_considerations: [statement],
      validation_steps: [statement], validation_queries: [], missing_information: ['Application writers were not verified.'],
      retrieved_sources: [{ id: 'S1', title: 'PostgreSQL · Modifying Tables', version: '17',
        url: 'https://www.postgresql.org/docs/17/ddl-alter.html', excerpt: 'Whatever data was in the column disappears.',
        verified_on: '2026-12-14', relevance: .8 }], limitations: ['AI-generated for review.'],
    } })
  })
  await page.getByRole('link', { name: 'Open AI investigation' }).click()
  await expect(page.getByRole('heading', { name: 'AI migration investigation' })).toBeVisible()
  await expect(page.getByText('Connection unverified')).toBeVisible()
  await page.getByRole('button', { name: 'Check connection' }).click()
  await expect(page.getByText('Groq model listed')).toBeVisible()
  const start = page.getByRole('button', { name: 'Start investigation' })
  const consent = page.getByRole('checkbox', { name: /I consent/ })
  await expect(start).toBeDisabled()
  await consent.check()
  await start.click()
  await expect(page.getByText('Investigating evidence…')).toBeVisible()
  releaseProvider()
  await expect(page.getByRole('alert')).toHaveText('Groq is temporarily unavailable.')
  await expect(page.getByText('Failed ·')).toBeVisible()
  await expect(start).toBeDisabled()
  await consent.check()
  await start.click()
  await expect(page.getByRole('heading', { name: 'Investigation summary' })).toBeVisible()
  await expect(page.getByText('Application writers were not verified.')).toBeVisible()
  await expect(page.getByRole('link', { name: /PostgreSQL · Modifying Tables/ })).toHaveAttribute('href', 'https://www.postgresql.org/docs/17/ddl-alter.html')
  await page.getByRole('link', { name: 'Evidence F1', exact: true }).first().click()
  await expect(page.locator('#investigation-evidence-F1')).toContainText('before.sql:1')
  await expect(page.getByRole('link', { name: 'Export JSON' })).toHaveAttribute('href', /\/export$/)
  await page.getByLabel('Regeneration reason').selectOption('validation_detail')
  await expect(page.getByRole('button', { name: 'Regenerate explanation' })).toBeDisabled()
  await page.getByRole('button', { name: 'Switch to dark theme' }).click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth))
  await page.getByRole('link', { name: 'Assessment', exact: true }).click()
  await expect(page.getByText('Rule-based assessment', { exact: true })).toBeVisible()
})
