import { randomUUID } from 'node:crypto'
import { expect, test, type Page } from '@playwright/test'

const liveURL = process.env.PLAYWRIGHT_LIVE_URL
const enabled = process.env.PLAYWRIGHT_ML_ENABLED === '1'
test.use({ actionTimeout: 15_000, colorScheme: 'light' })
test.describe.configure({ timeout: 95_000 })

async function snapshot(page: Page, origin: string, label: string, sql: string) {
  const upload = await page.request.post('/api/v1/repositories/uploads/sql', {
    headers: { Origin: origin, 'Content-Type': 'application/sql', 'X-Upload-Name': label + '.sql' },
    data: sql,
  })
  expect(upload.status()).toBe(201)
  const repo = (await upload.json()).id
  const inventory = await page.request.get('/api/v1/repositories/' + repo + '/files')
  expect(inventory.status()).toBe(200)
  const source = (await inventory.json())[0].id
  const schema = await page.request.post('/api/v1/schema/repositories/' + repo + '/extract', {
    headers: { Origin: origin }, data: { label, file_ids: [source], dialect: 'postgres' },
  })
  expect(schema.status()).toBe(201)
  return (await schema.json()).snapshot.id
}

test('inspects the actual model release and an independent experimental prediction', async ({ page, isMobile }) => {
  test.skip(!liveURL || !enabled, 'Requires Compose with experimental inference explicitly enabled.')
  const origin = new URL(liveURL!).origin
  const email = 'schemapilot-ml-' + randomUUID() + '@example.com'
  test.info().annotations.push({ type: 'phase_6_test_email', description: email })
  const account = await page.request.post('/api/v1/auth/register', {
    headers: { Origin: origin }, data: { email, password: 'schemapilot experimental ml browser phrase' },
  })
  expect(account.status()).toBe(201)
  if (isMobile) await page.setViewportSize({ width: 320, height: 760 })
  const before = await snapshot(page, origin, 'baseline', 'CREATE TABLE customers(id int PRIMARY KEY);')
  const after = await snapshot(page, origin, 'proposal', 'CREATE TABLE customers(id int PRIMARY KEY, nickname text);')
  const response = await page.request.post('/api/v1/risk/analyses', {
    headers: { Origin: origin }, data: { before, after },
  })
  expect(response.status()).toBe(200)
  const analysis = await response.json()

  await page.goto('/workspace/risk?analysis=' + analysis.id)
  await expect(page.getByText('Rule-based assessment', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Get experimental prediction' }).click()
  const experimental = page.getByRole('region', { name: 'ML risk classification' })
  await expect(experimental.getByRole('heading', { name: /^(Low|Medium|High) risk$/ })).toBeVisible({ timeout: 25_000 })
  await experimental.getByText('Prediction explanation', { exact: true }).click()
  await expect(experimental.getByText(/Permutation Shapley estimates/)).toBeVisible()
  await expect(experimental.getByText(/scores express association/i)).toBeVisible()
  await expect(experimental.getByText(/Use deterministic findings as the primary assessment/)).toBeVisible()
  await experimental.getByRole('link', { name: 'Model evaluation' }).click()
  await expect(page.getByRole('heading', { name: 'ML model evaluation' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Confusion matrix' })).toBeVisible({ timeout: 25_000 })
  await expect(page.getByRole('heading', { name: 'Global SHAP feature importance' })).toBeVisible()
  await page.getByLabel('Partition').selectOption('validation')
  await expect(page.getByRole('table').first().getByRole('rowheader', { name: 'Dummy baseline' })).toBeVisible()
  await page.getByRole('button', { name: 'Switch to dark theme' }).click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth))
})
