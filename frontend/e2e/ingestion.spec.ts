import { randomUUID } from 'node:crypto'
import { expect, test } from '@playwright/test'
import type { Repository } from '../src/services/repositories'

const live = Boolean(process.env.PLAYWRIGHT_LIVE_URL)
const fixtureZip = Buffer.from(
  'UEsDBBQAAAAIAKMFjl2vPEBGKAAAACYAAAANAAAAZGIvc2NoZW1hLnNxbHMOcnUMcVUIcXTycVWoyiyIT8usKCktSlXQyExRyMwrSU1PLdK0BgBQSwECFAAUAAAACACjBY5drzxARigAAAAmAAAADQAAAAAAAAAAAAAAgAEAAAAAZGIvc2NoZW1hLnNxbFBLBQYAAAAAAQABADsAAABTAAAAAAA=',
  'base64',
)
test.describe.configure({ timeout: 75_000 })

test('uploads SQL and ZIP, shows an inventory and deletes an import', async ({ page, request, isMobile }) => {
  const imports: Repository[] = []
  const email = `schemapilot-ingest-${randomUUID()}@example.com`
  if (live) {
    test.info().annotations.push({ type: 'phase_3_test_email', description: email })
    const session = await page.request.post('/api/v1/auth/register', {
      headers: { Origin: new URL(process.env.PLAYWRIGHT_LIVE_URL!).origin },
      data: { email, password: 'schema pilot ingestion fixture phrase' },
    })
    expect(session.status()).toBe(201)
    expect(await request.get('/api/v1/repositories').then((response) => response.status())).toBe(401)
  } else {
    await page.route('**/api/v1/users/me', (route) => route.fulfill({ json: {
      id: 'fixture-user', email, expires_at: new Date(Date.now() + 3_600_000).toISOString(),
    } }))
    await page.route('**/api/v1/health/**', (route) => route.fulfill({ json: { status: 'ok', database: 'ok' } }))
    await page.route('**/api/v1/github/connection', (route) => route.fulfill({ json: { configured: false, connected: false } }))
    await page.route('**/api/v1/repositories/options', (route) => route.fulfill({ json: { sql_bytes: 1048576, zip_bytes: 8388608 } }))
    await page.route('**/api/v1/repositories', (route) => route.fulfill({ json: imports }))
    await page.route('**/api/v1/repositories/uploads/*', (route) => {
      const kind = new URL(route.request().url()).pathname.endsWith('/sql') ? 'sql' : 'zip'
      const name = decodeURIComponent(route.request().headers()['x-upload-name'])
      if (name === 'invalid.sql') return route.fulfill({
        status: 422, json: { detail: { message: 'The file does not start with recognizable SQL content.' } },
      })
      const repo: Repository = {
        id: randomUUID(), name, source: kind, status: 'ready', file_count: 1, total_bytes: 38, created_at: new Date().toISOString(),
        github_full_name: null, github_commit: null, github_private: null,
      }
      imports.unshift(repo)
      return route.fulfill({ status: 201, json: repo })
    })
    await page.route(/\/api\/v1\/repositories\/[^/]+\/files$/, (route) => {
      const id = new URL(route.request().url()).pathname.split('/').at(-2)
      const item = imports.find((value) => value.id === id)
      return route.fulfill({ json: [{
        id: 'fixture-file', path: item?.source === 'zip' ? 'db/schema.sql' : item?.name,
        kind: 'sql', size: 38, sha256: 'a'.repeat(64),
      }] })
    })
    await page.route(/\/api\/v1\/repositories\/[^/]+$/, (route) => {
      if (route.request().method() !== 'DELETE') return route.fallback()
      const id = new URL(route.request().url()).pathname.split('/').at(-1)
      const index = imports.findIndex((value) => value.id === id)
      if (index >= 0) imports.splice(index, 1)
      return route.fulfill({ status: 204 })
    })
  }

  if (isMobile) await page.setViewportSize({ width: 320, height: 760 })
  await page.goto('/workspace#repositories')
  const region = page.getByRole('region', { name: 'Repositories', exact: true })
  await expect(region.getByRole('heading', { name: 'No repositories yet' })).toBeVisible()
  const sql = region.getByLabel('Choose SQL file', { exact: true })
  await sql.setInputFiles({ name: 'invalid.sql', mimeType: 'application/sql', buffer: Buffer.from('invalid data') })
  await region.getByRole('button', { name: 'Upload SQL' }).click()
  await expect(region.getByRole('alert')).toContainText('recognizable SQL')
  await sql.setInputFiles({ name: 'schema.sql', mimeType: 'application/sql', buffer: Buffer.from('CREATE TABLE fixture (id integer);') })
  await region.getByRole('button', { name: 'Upload SQL' }).click()
  await expect(region.getByText('Imported schema.sql.')).toBeVisible()
  await expect(region.getByRole('list', { name: 'File inventory' }).getByText('schema.sql')).toBeVisible()
  await region.getByLabel('Choose Project ZIP', { exact: true }).setInputFiles({
    name: 'project.zip', mimeType: 'application/zip', buffer: fixtureZip,
  })
  await region.getByRole('button', { name: 'Upload ZIP' }).click()
  await expect(region.getByText('Imported project.zip.')).toBeVisible()
  await expect(region.getByText('db/schema.sql')).toBeVisible()
  await region.getByRole('button', { name: 'Delete schema.sql' }).click()
  await region.getByRole('button', { name: 'Delete import' }).click()
  await expect(region.getByText('Deleted schema.sql.')).toBeVisible()
  await expect(region.getByRole('heading', { name: 'schema.sql' })).toHaveCount(0)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
    await page.evaluate(() => innerWidth),
  )
})

test('requires explicit confirmation for a private GitHub selection', async ({ page }) => {
  test.skip(live, 'A real GitHub App grant is separate from the local Compose browser test.')
  await page.route('**/api/v1/users/me', (route) => route.fulfill({ json: {
    id: 'fixture-user', email: 'engineer@example.com', expires_at: new Date(Date.now() + 3_600_000).toISOString(),
  } }))
  await page.route('**/api/v1/health/**', (route) => route.fulfill({ json: { status: 'ok', database: 'ok' } }))
  await page.route('**/api/v1/github/connection', (route) => route.fulfill({ json: { configured: true, connected: true } }))
  const state = 'a'.repeat(43)
  await page.route('**/api/v1/github/connection/complete', (route) => {
    expect(route.request().postDataJSON()).toEqual({ state, code: 'fixture-code' })
    return route.fulfill({ json: { configured: true, connected: true } })
  })
  await page.route('**/api/v1/github/repositories', (route) => route.fulfill({ json: [
    { id: 10, full_name: 'org/postgres', private: true },
  ] }))
  await page.route('**/api/v1/repositories/options', (route) => route.fulfill({ json: { sql_bytes: 1048576, zip_bytes: 8388608 } }))
  await page.route('**/api/v1/repositories', (route) => route.fulfill({ json: [] }))
  await page.route('**/api/v1/repositories/github', (route) => {
    expect(route.request().postDataJSON()).toEqual({ repository_id: 10, allow_private: true })
    return route.fulfill({ status: 403, json: { detail: { message: 'GitHub did not authorize access.' } } })
  })
  await page.goto(`/github/callback?state=${state}&code=fixture-code`)
  await expect(page).toHaveURL(/\/workspace#repositories$/)
  await page.getByLabel('Repository', { exact: true }).selectOption('10')
  const submit = page.getByRole('button', { name: 'Import repository', exact: true })
  await expect(submit).toBeDisabled()
  await page.getByRole('checkbox', { name: /I authorize SchemaPilot/ }).check()
  await expect(submit).toBeEnabled()
  await submit.click()
  await expect(page.getByRole('region', { name: 'Repositories' }).getByRole('alert')).toHaveText('GitHub did not authorize access.')
})
