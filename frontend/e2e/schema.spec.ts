import { randomUUID } from 'node:crypto'
import { expect, test, type Page } from '@playwright/test'

const liveURL = process.env.PLAYWRIGHT_LIVE_URL
test.describe.configure({ timeout: 100_000 })
test.use({ actionTimeout: 12_000, colorScheme: 'light' })

async function upload(page: Page, origin: string, name: string, text: string) {
  const response = await page.request.post('/api/v1/repositories/uploads/sql', {
    headers: { Origin: origin, 'Content-Type': 'application/sql', 'X-Upload-Name': name }, data: text,
  })
  expect(response.status()).toBe(201)
  return (await response.json()).id as string
}

async function extract(page: Page, repo: string, file: string, label: string) {
  await page.goto(`/workspace/schema/${repo}`)
  await page.getByRole('heading', { name: 'Schema explorer' }).waitFor()
  await page.getByLabel('Snapshot label').fill(label)
  await page.getByRole('checkbox', { name: file, exact: true }).check()
  await page.getByRole('button', { name: 'Extract snapshot' }).click()
  await expect(page.getByText(`Saved snapshot “${label}”.`)).toBeVisible()
  await expect(page.getByRole('region', { name: 'Schema dependency graph' })).toBeVisible()
}

test('extracts real uploads, visualizes dependencies and opens a comparison finding', async ({ page, isMobile }) => {
  test.skip(!liveURL, 'Requires a running Compose API and PostgreSQL.')
  const origin = new URL(liveURL!).origin
  const email = `schemapilot-schema-${randomUUID()}@example.com`
  test.info().annotations.push({ type: 'phase_4_test_email', description: email })
  const registered = await page.request.post('/api/v1/auth/register', {
    headers: { Origin: origin }, data: { email, password: 'schema pilot visualization test phrase' },
  })
  expect(registered.status()).toBe(201)
  if (isMobile) await page.setViewportSize({ width: 320, height: 760 })
  const before = await upload(page, origin, 'schema-before.sql', `
    CREATE TABLE customers (id bigint PRIMARY KEY);
    CREATE TABLE orders (id bigint PRIMARY KEY, customer_id bigint REFERENCES customers(id), status text DEFAULT 'new');
  `)
  const after = await upload(page, origin, 'schema-after.sql', `
    CREATE TABLE customers (id bigint PRIMARY KEY);
    CREATE TABLE orders (id bigint PRIMARY KEY, customer_id bigint NOT NULL REFERENCES customers(id), status text DEFAULT 'open');
    CREATE INDEX orders_status ON orders(status);
    CREATE VIEW open_orders AS SELECT id FROM orders;
  `)
  if (!isMobile) {
    await page.goto('/workspace#repositories')
    const uploaded = page.getByRole('listitem').filter({ has: page.getByRole('heading', { name: 'schema-before.sql', exact: true }) })
    await uploaded.getByRole('link', { name: 'Explore schema' }).click()
    await expect(page).toHaveURL(new RegExp(`/workspace/schema/${before}$`))
  }
  await extract(page, before, 'schema-before.sql', 'Before')
  await extract(page, after, 'schema-after.sql', 'After')
  await expect(page.locator('.react-flow__node')).toHaveCount(2)
  await expect(page.locator('.react-flow__edge')).toHaveCount(1)
  await page.getByRole('button', { name: 'Expand public.orders', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Collapse public.orders', exact: true })).toBeVisible()
  await page.getByLabel('Search tables').fill('not-a-table')
  await expect(page.getByText('No tables match this search.')).toBeVisible()
  await page.getByLabel('Search tables').fill('')
  await page.getByLabel('Relationships').selectOption('orm')
  await expect(page.locator('.react-flow__edge')).toHaveCount(0)
  await page.getByLabel('Relationships').selectOption('all')
  await expect(page.locator('.react-flow__edge')).toHaveCount(1)
  await page.getByLabel('Inspect table').selectOption({ label: 'public.orders' })
  await expect(page.locator('.schema-related')).toHaveCount(2)
  const details = page.getByRole('region', { name: 'Table details' })
  await expect(details.getByRole('row').filter({ hasText: 'customer_id' }).getByText('Required', { exact: true })).toBeVisible()
  await details.getByLabel('Find a path to').selectOption({ label: 'public.customers' })
  await expect(details.getByText('public.orders → public.customers')).toBeVisible()
  await page.getByText('Parsing diagnostics (1)').click()
  await expect(page.getByText(/Statement form VIEW/)).toBeVisible()
  await page.getByRole('button', { name: 'Switch to dark theme' }).click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await page.getByRole('button', { name: 'Comparison', exact: true }).click()
  await page.getByRole('combobox', { name: 'Before', exact: true }).selectOption({ label: 'schema-before.sql · Before' })
  await page.getByRole('combobox', { name: 'After', exact: true }).selectOption({ label: 'schema-after.sql · After' })
  await page.getByRole('button', { name: 'Compare selected versions' }).click()
  await page.getByLabel('Change type').selectOption('modified')
  const finding = page.getByRole('listitem').filter({ has: page.getByText('public.orders.status', { exact: true }) })
  await finding.getByRole('button', { name: 'Inspect change' }).click()
  await expect(finding.getByText(/schema-before.sql · line/)).toBeVisible()
  await expect(finding.getByText(/schema-after.sql · line/)).toBeVisible()
  await finding.getByRole('button', { name: 'View table' }).click()
  await expect(page.getByRole('region', { name: 'Table details' }).getByRole('heading', { name: 'public.orders' })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth))
})
