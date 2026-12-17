export type SessionProfile = {
  id: string
  email: string
  expires_at: string
  expiresInMs: number
}

export type Credentials = { email: string; password: string }
export type AuthMode = 'login' | 'register'

export class AuthRequestError extends Error {
  constructor(readonly status: number, message: string) {
    super(message)
  }
}

async function request(path: string, options: RequestInit = {}) {
  const timeout = AbortSignal.timeout(8000)
  const signal = options.signal ? AbortSignal.any([options.signal, timeout]) : timeout
  const response = await fetch(`/api/v1${path}`, {
    ...options,
    credentials: 'same-origin',
    cache: 'no-store',
    signal,
  })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    const message = typeof body?.detail?.message === 'string'
      ? body.detail.message
      : 'The service could not complete the request. Try again.'
    throw new AuthRequestError(response.status, message)
  }
  return response
}

async function readProfile(response: Response): Promise<SessionProfile> {
  const profile = await response.json()
  if (typeof profile?.id !== 'string' || typeof profile.email !== 'string'
    || typeof profile.expires_at !== 'string' || !Number.isFinite(Date.parse(profile.expires_at))) {
    throw new Error('Invalid session profile')
  }
  const serverTime = Date.parse(response.headers.get('date') ?? '')
  const expiresInMs = Date.parse(profile.expires_at) - (Number.isFinite(serverTime) ? serverTime : Date.now())
  return { id: profile.id, email: profile.email, expires_at: profile.expires_at, expiresInMs }
}

export async function getSession(signal: AbortSignal): Promise<SessionProfile | null> {
  try {
    return await readProfile(await request('/users/me', { signal }))
  } catch (error) {
    if (error instanceof AuthRequestError && error.status === 401) return null
    throw error
  }
}

export async function submitCredentials(mode: AuthMode, credentials: Credentials) {
  const response = await request(`/auth/${mode}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(credentials),
  })
  return readProfile(response)
}

export async function endSession() {
  await request('/auth/logout', { method: 'POST' })
}

export function authErrorMessage(error: unknown) {
  return error instanceof AuthRequestError
    ? error.message
    : 'The authentication service could not be reached. Try again.'
}
