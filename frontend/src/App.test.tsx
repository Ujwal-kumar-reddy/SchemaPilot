import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { expect, test, vi } from 'vitest'
import { App } from './App'

function renderRoute(path: string) {
  return render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>)
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status })
}

function profile() {
  return json({ id: 'engineer', email: 'engineer@example.com', expires_at: new Date(Date.now() + 3600_000).toISOString() })
}

function repositories(url: string) {
  if (url.endsWith('/repositories')) return json([])
  if (url.endsWith('/repositories/options')) return json({ sql_bytes: 1048576, zip_bytes: 8388608 })
  if (url.endsWith('/github/connection')) return json({ configured: false, connected: false })
}

function healthPanel() {
  return within(screen.getByRole('region', { name: 'System status' }))
}

test('opens the workspace from the landing page and renders a successful health response', async () => {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url.endsWith('/me')) return profile()
    return repositories(url) ?? (url.endsWith('/live') ? json({ status: 'ok' }) : json({ status: 'ok', database: 'ok' }))
  }))

  renderRoute('/')
  expect(screen.getByText('Sample schema')).toBeVisible()
  fireEvent.click(within(screen.getByRole('main')).getByRole('link', { name: 'Open workspace' }))
  expect(await screen.findByRole('heading', { name: 'Workspace overview' })).toBeVisible()
  expect(await screen.findByRole('heading', { name: 'No repositories yet' })).toBeVisible()
  expect(await healthPanel().findByText('Ready')).toBeVisible()
  expect(screen.getByText('Online', { exact: true })).toBeVisible()
})

test('reports a failed database check and refreshes when the database recovers', async () => {
  let databaseAvailable = false
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url.endsWith('/me')) return profile()
    const ingestion = repositories(url)
    if (ingestion) return ingestion
    if (url.endsWith('/live')) return json({ status: 'ok' })
    return databaseAvailable
      ? json({ status: 'ok', database: 'ok' })
      : json({ status: 'unavailable', database: 'unavailable' }, 503)
  }))

  renderRoute('/workspace')
  await screen.findByRole('heading', { name: 'Workspace overview' })
  expect(await healthPanel().findByText('Unavailable', { exact: true })).toBeVisible()
  databaseAvailable = true
  fireEvent.click(screen.getByRole('button', { name: 'Refresh' }))
  expect(await healthPanel().findByText('Ready', { exact: true })).toBeVisible()
})

test('shows an error without guessing database state when the API is unreachable', async () => {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url.endsWith('/me')) return profile()
    const ingestion = repositories(url)
    if (ingestion) return ingestion
    throw new TypeError('Failed to fetch')
  }))

  renderRoute('/workspace')
  expect(await screen.findByText('Unreachable', { exact: true })).toBeVisible()
  expect(screen.getByText('Unknown', { exact: true })).toBeVisible()
  expect(screen.getByText('Start the API service, then refresh.')).toBeVisible()
})

test('uses a persisted theme preference and saves the next choice', () => {
  localStorage.setItem('schemapilot.theme', 'dark')

  renderRoute('/')
  expect(document.documentElement.dataset.theme).toBe('dark')
  fireEvent.click(screen.getByRole('button', { name: 'Switch to light theme' }))
  expect(document.documentElement.dataset.theme).toBe('light')
  expect(localStorage.getItem('schemapilot.theme')).toBe('light')
})

test('shows a recovery link on an unknown route', () => {
  renderRoute('/missing')
  expect(screen.getByRole('heading', { name: 'Page not found' })).toBeVisible()
  expect(screen.getByRole('link', { name: 'Back to home' })).toHaveAttribute('href', '/')
})
