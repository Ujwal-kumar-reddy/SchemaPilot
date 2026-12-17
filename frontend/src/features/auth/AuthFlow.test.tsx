import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { expect, test, vi } from 'vitest'
import { App } from '../../App'

const email = 'engineer@example.com'
const password = 'sample password for tests'
const profile = () => ({ id: 'user-id', email, expires_at: new Date(Date.now() + 3_600_000).toISOString() })
const error = (message: string, status: number) => new Response(JSON.stringify({ detail: { message } }), { status })
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })

function open(path: string) {
  return render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>)
}

function fillForm(address: string, phrase: string) {
  fireEvent.change(screen.getByLabelText('Email address'), { target: { value: address } })
  fireEvent.change(screen.getByLabelText('Password', { exact: true }), { target: { value: phrase } })
}

function submit(name: string) {
  fireEvent.click(screen.getByRole('button', { name }))
}

test('redirects an unauthorized dashboard to sign in and keeps the workspace private', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => error('Sign in to continue.', 401)))
  open('/dashboard')
  expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeVisible()
  expect(screen.queryByRole('heading', { name: 'Workspace overview' })).not.toBeInTheDocument()
})

test('validates registration and creates a session with success feedback', async () => {
  const fetcher = vi.fn(async (url: string) => {
    if (url.endsWith('/me')) return error('Sign in to continue.', 401)
    if (url.endsWith('/register')) return json(profile(), 201)
    return json({ status: 'ok', database: 'ok' })
  })
  vi.stubGlobal('fetch', fetcher)
  open('/register')
  const create = await screen.findByRole('button', { name: 'Create an account' })
  await screen.findByRole('link', { name: 'Sign in' })
  await vi.waitFor(() => expect(create).toBeEnabled())
  fillForm('invalid', 'short')
  submit('Create an account')
  expect(screen.getByText('Enter a valid email address.')).toBeVisible()
  expect(screen.getByText('Use at least 15 characters.')).toBeVisible()
  expect(screen.getByLabelText('Email address')).toHaveFocus()
  expect(fetcher.mock.calls.some(([url]) => url.endsWith('/register'))).toBe(false)

  fillForm(email, password)
  submit('Create an account')
  expect(await screen.findByText('Your account is ready.')).toBeVisible()
  expect(screen.getByText(email)).toBeVisible()
})

test('shows loading and invalid credentials then allows a successful retry', async () => {
  let complete: ((response: Response) => void) | undefined
  let attempts = 0
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url.endsWith('/me')) return error('Sign in to continue.', 401)
    if (url.endsWith('/login')) {
      attempts += 1
      if (attempts === 1) return new Promise<Response>((resolve) => { complete = resolve })
      return json(profile())
    }
    return json({ status: 'ok', database: 'ok' })
  }))
  open('/workspace')
  await screen.findByRole('heading', { name: 'Sign in' })
  fillForm(email, password)
  submit('Sign in')
  expect(screen.getByRole('button', { name: 'Signing in…' })).toBeDisabled()
  complete?.(error('Email or password is incorrect.', 401))
  expect(await screen.findByRole('alert')).toHaveTextContent('Email or password is incorrect.')
  expect(screen.getByLabelText('Password', { exact: true })).toHaveAttribute('type', 'password')
  fireEvent.click(screen.getByRole('button', { name: 'Show password' }))
  expect(screen.getByLabelText('Password', { exact: true })).toHaveAttribute('type', 'text')
  submit('Sign in')
  expect(await screen.findByText('You’re signed in.')).toBeVisible()
})

test('restores a cookie session and sign-out clears the protected view', async () => {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url.endsWith('/me')) return json(profile())
    if (url.endsWith('/logout')) return new Response(null, { status: 204 })
    return json({ status: 'ok', database: 'ok' })
  }))
  open('/workspace')
  expect(await screen.findByRole('heading', { name: 'Workspace overview' })).toBeVisible()
  const toolbar = screen.getByRole('banner')
  fireEvent.click(within(toolbar).getByRole('button', { name: 'Sign out' }))
  expect(await screen.findByText('You’re signed out.')).toBeVisible()
  expect(screen.queryByText(email)).not.toBeInTheDocument()
})

test('shows a retry state instead of opening the workspace when session verification fails', async () => {
  const fetcher = vi.fn()
    .mockRejectedValueOnce(new TypeError('Failed to fetch'))
    .mockImplementation(async (url: string) => url.endsWith('/me') ? json(profile()) : json({ status: 'ok', database: 'ok' }))
  vi.stubGlobal('fetch', fetcher)
  open('/workspace')
  expect(await screen.findByRole('heading', { name: 'Session check unavailable' })).toBeVisible()
  submit('Try again')
  expect(await screen.findByRole('heading', { name: 'Workspace overview' })).toBeVisible()
})
