import { expect, test } from '@playwright/test'

test('navigates, renders service state and persists theme across desktop and mobile', async ({ page, isMobile }) => {
  await page.route('**/api/v1/users/me', (route) => route.fulfill({ json: {
    id: 'workspace-user', email: 'engineer@example.com',
    expires_at: new Date(Date.now() + 3600_000).toISOString(),
  } }))
  await page.route('**/api/v1/health/live', (route) => route.fulfill({ json: { status: 'ok' } }))
  await page.route('**/api/v1/health/ready', (route) => route.fulfill({
    json: { status: 'ok', database: 'ok' },
  }))
  await page.route('**/api/v1/repositories', (route) => route.fulfill({ json: [] }))
  await page.route('**/api/v1/repositories/options', (route) => route.fulfill({ json: { sql_bytes: 1048576, zip_bytes: 8388608 } }))
  await page.route('**/api/v1/github/connection', (route) => route.fulfill({ json: { configured: false, connected: false } }))
  await page.route('**/api/v1/workspace/analytics?*', (route) => route.fulfill({ json: {
    repositories: [], counts: { repository: 0, snapshot: 0, comparison: 0, assessment: 0, migration: 0, validated: 0, investigation: 0 },
    severity: { critical: 0, high: 0, medium: 0, low: 0, informational: 0 },
    sandbox: { passed: 0, failed: 0, unavailable: 0, cleanup_failed: 0 }, activity: [], next_offset: null,
  } }))

  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toContainText('before you ship.')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
    await page.evaluate(() => window.innerWidth),
  )
  const workspaceLink = page.getByRole('main').getByRole('link', { name: 'Open workspace' })
  if (isMobile) {
    await workspaceLink.tap()
  } else {
    await workspaceLink.focus()
    await workspaceLink.press('Enter')
  }
  await expect(page).toHaveURL(/\/workspace$/)
  await expect(page.getByRole('main')).toBeFocused()
  await expect(page.getByRole('region', { name: 'System status' }).getByText('Ready')).toBeVisible()
  await page.getByRole('navigation', { name: 'Workspace sections' }).getByRole('link', { name: 'Migration history' }).click()
  await expect(page).toHaveURL(/#history$/)
  await expect(page.getByRole('heading', { name: 'No migration history yet' })).toBeInViewport()

  await page.getByRole('button', { name: 'Switch to dark theme' }).click()
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
    await page.evaluate(() => window.innerWidth),
  )
})
