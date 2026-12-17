import { randomUUID } from 'node:crypto'
import { expect, test, type Page } from '@playwright/test'

const password = 'schema pilot browser test phrase'
const live = Boolean(process.env.PLAYWRIGHT_LIVE_URL)
test.describe.configure({ timeout: 60_000 })

async function form(page: Page, email: string, phrase: string, action: string) {
  await page.getByLabel('Email address').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(phrase)
  await page.getByRole('button', { name: action, exact: true }).click()
}

test('registers, restores the session after reload, rejects bad credentials, signs in and signs out', async ({ page }) => {
  const email = `schemapilot-e2e-${randomUUID()}@example.com`
  if (live) test.info().annotations.push({ type: 'phase_2_test_email', description: email })
  if (!live) {
    let registered = false
    let signedIn = false
    const profile = { id: randomUUID(), email, expires_at: new Date(Date.now() + 3600_000).toISOString() }
    const denied = (message: string) => ({ status: 401, json: { detail: { message } } })
    await page.route('**/api/v1/users/me', (route) => route.fulfill(
      signedIn ? { json: profile } : denied('Sign in to continue.'),
    ))
    await page.route('**/api/v1/auth/register', (route) => {
      registered = true
      signedIn = true
      return route.fulfill({ status: 201, json: profile })
    })
    await page.route('**/api/v1/auth/login', (route) => {
      const submitted = route.request().postDataJSON()
      signedIn = registered && submitted.email === email && submitted.password === password
      return route.fulfill(signedIn ? { json: profile } : denied('Email or password is incorrect.'))
    })
    await page.route('**/api/v1/auth/logout', (route) => {
      signedIn = false
      return route.fulfill({ status: 204 })
    })
    await page.route('**/api/v1/health/**', (route) => route.fulfill({ json: { status: 'ok', database: 'ok' } }))
    await page.route('**/api/v1/repositories', (route) => route.fulfill({ json: [] }))
    await page.route('**/api/v1/repositories/options', (route) => route.fulfill({ json: { sql_bytes: 1048576, zip_bytes: 8388608 } }))
    await page.route('**/api/v1/github/connection', (route) => route.fulfill({ json: { configured: false, connected: false } }))
  }

  await page.goto('/dashboard#risk')
  await expect(page).toHaveURL(/\/login$/)
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  await page.getByRole('link', { name: 'Create an account' }).click()
  await expect(page.getByRole('heading', { name: 'Create an account' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Create an account' })).toBeEnabled()
  await form(page, email, 'short', 'Create an account')
  await expect(page.getByText('Use at least 15 characters.')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
    await page.evaluate(() => innerWidth),
  )
  await page.getByRole('button', { name: 'Switch to dark theme' }).click()
  await form(page, email, password, 'Create an account')
  await expect(page).toHaveURL(/\/workspace#risk$/)
  await expect(page.getByText('Your account is ready.')).toBeVisible()
  await expect(page.getByText(email, { exact: true })).toBeVisible()
  if (live) {
    const secure = new URL(page.url()).protocol === 'https:'
    const cookieName = secure ? '__Host-schemapilot_session' : 'schemapilot_session'
    const session = (await page.context().cookies()).find((cookie) => cookie.name === cookieName)
    expect(session).toMatchObject({ httpOnly: true, sameSite: 'Strict', path: '/', secure })
    expect(await page.evaluate(() => document.cookie)).not.toContain('schemapilot_session')
  }

  await page.reload()
  await expect(page.getByText(email, { exact: true })).toBeVisible()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await page.getByRole('button', { name: 'Sign out', exact: true }).click()
  await expect(page.getByText('You’re signed out.')).toBeVisible()
  await form(page, email, 'wrong', 'Sign in')
  await expect(page.getByRole('alert')).toHaveText('Email or password is incorrect.')
  await form(page, email, password, 'Sign in')
  await expect(page.getByRole('heading', { name: 'Workspace overview' })).toBeVisible()
  await page.getByRole('button', { name: 'Sign out', exact: true }).click()
  await expect(page.getByText('You’re signed out.')).toBeVisible()
  await page.goto('/workspace')
  await expect(page).toHaveURL(/\/login$/)
})
