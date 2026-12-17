import { randomUUID } from 'node:crypto'
import { expect, test, type Page } from '@playwright/test'

const liveURL = process.env.PLAYWRIGHT_LIVE_URL
test.describe.configure({ timeout: 100_000 })
test.use({ actionTimeout: 12_000, colorScheme: 'light' })

async function extract(page: Page, origin: string, label: string, sql: string) {
  const filename = `risk-${label.toLowerCase()}.sql`
  const uploaded = await page.request.post('/api/v1/repositories/uploads/sql', {
    headers: { Origin: origin, 'Content-Type': 'application/sql', 'X-Upload-Name': filename },
    data: sql,
  })
  expect(uploaded.status()).toBe(201)
  const repository = (await uploaded.json()).id as string
  await page.goto(`/workspace/schema/${repository}`)
  await page.getByLabel('Snapshot label').fill(label)
  await page.getByRole('checkbox', { name: filename, exact: true }).check()
  await page.getByRole('button', { name: 'Extract snapshot' }).click()
  await expect(page.getByText(`Saved snapshot “${label}”.`)).toBeVisible()
}

test('reviews migration findings, filters evidence, exports and visits the affected table', async ({ page, isMobile }) => {
  test.skip(!liveURL, 'Requires a running Compose API and PostgreSQL.')
  const origin = new URL(liveURL!).origin
  const email = `schemapilot-risk-${randomUUID()}@example.com`
  test.info().annotations.push({ type: 'phase_5_test_email', description: email })
  const registered = await page.request.post('/api/v1/auth/register', {
    headers: { Origin: origin }, data: { email, password: 'schema pilot migration risk test phrase' },
  })
  expect(registered.status()).toBe(201)
  if (isMobile) await page.setViewportSize({ width: 320, height: 760 })

  await extract(page, origin, 'Before', `
    CREATE TABLE parent (id bigint PRIMARY KEY, previous text DEFAULT 'old');
    CREATE TABLE child (parent_id bigint REFERENCES parent(id));
    CREATE INDEX child_lookup ON child(parent_id);
  `)
  await extract(page, origin, 'After', `
    CREATE TABLE parent (id integer PRIMARY KEY);
    CREATE TABLE child (parent_id bigint REFERENCES parent(id));
  `)
  await page.getByRole('button', { name: 'Comparison', exact: true }).click()
  await page.getByRole('combobox', { name: 'Before', exact: true }).selectOption({ label: 'risk-before.sql · Before' })
  await page.getByRole('combobox', { name: 'After', exact: true }).selectOption({ label: 'risk-after.sql · After' })
  await page.getByRole('button', { name: 'Compare selected versions' }).click()
  await page.getByRole('link', { name: /analy[sz]e migration risk/i }).click()
  await expect(page.getByRole('heading', { name: 'Migration Risk Analysis' })).toBeVisible()
  await page.getByRole('button', { name: 'Run risk analysis' }).click()
  await expect(page.getByText('Rule-based assessment', { exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'High', exact: true })).toBeVisible()
  await expect(page.getByText('migration-features.v1', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Switch to dark theme' }).click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')

  await page.getByLabel('Severity', { exact: true }).selectOption('high')
  await page.getByLabel('Rule category').selectOption('integrity')
  await page.getByLabel('Search findings').fill('no-matching-object')
  await expect(page.getByText('No findings match these filters.')).toBeVisible()
  await page.getByLabel('Search findings').fill('referenced column')
  const finding = page.locator('.risk-finding').filter({ hasText: 'Referenced column changed' })
  await finding.locator('summary').click()
  await expect(finding.getByRole('heading', { name: 'Observed dependency paths' })).toBeVisible()
  await expect(finding.getByText('public.child → public.parent', { exact: true })).toBeVisible()
  await expect(finding.getByText(/risk-before.sql · line/).first()).toBeVisible()
  await expect(finding.getByText('Recommended mitigation', { exact: true })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth))

  const href = await page.getByRole('link', { name: 'Export JSON report' }).getAttribute('href')
  expect(href).toBeTruthy()
  const report = await page.request.get(href!)
  expect(report.status()).toBe(200)
  expect(report.headers()['content-disposition']).toMatch(/^attachment;/)
  const data = await report.json()
  expect(data.format).toBe('schemapilot.migration-risk.v1')
  expect(data.findings.some((item: { rule_id: string }) => item.rule_id === 'REFERENCED_COLUMN_CHANGED')).toBe(true)

  await page.reload()
  await expect(page.getByRole('heading', { name: 'High', exact: true })).toBeVisible()
  await page.locator('.risk-finding').filter({ hasText: 'Referenced column changed' }).locator('summary').click()
  await page.locator('.risk-finding').filter({ hasText: 'Referenced column changed' }).getByRole('link', { name: 'View affected table' }).click()
  await expect(page.getByRole('region', { name: 'Table details' }).getByRole('heading', { name: 'public.parent' })).toBeVisible()
})
