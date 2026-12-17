import {
  createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode,
} from 'react'
import {
  endSession, getSession, submitCredentials, type AuthMode, type Credentials, type SessionProfile,
} from '../../services/auth'

type SessionState =
  | { kind: 'checking' | 'unavailable' }
  | { kind: 'guest'; notice?: string }
  | { kind: 'authenticated'; profile: SessionProfile; notice?: string }

type AuthContextValue = {
  session: SessionState
  retry: () => void
  authenticate: (mode: AuthMode, credentials: Credentials) => Promise<void>
  signOut: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<SessionState>({ kind: 'checking' })
  const check = useRef<AbortController | null>(null)

  const verify = useCallback(async () => {
    check.current?.abort()
    const controller = new AbortController()
    check.current = controller
    try {
      const profile = await getSession(controller.signal)
      if (!controller.signal.aborted) {
        setSession(profile ? { kind: 'authenticated', profile } : { kind: 'guest' })
      }
    } catch {
      if (!controller.signal.aborted) setSession({ kind: 'unavailable' })
    }
  }, [])

  useEffect(() => {
    const onFocus = () => { void verify() }
    void verify()
    window.addEventListener('focus', onFocus)
    return () => {
      window.removeEventListener('focus', onFocus)
      check.current?.abort()
    }
  }, [verify])

  useEffect(() => {
    if (session.kind !== 'authenticated') return
    const duration = Math.max(1000, session.profile.expiresInMs)
    const timer = window.setTimeout(() => { void verify() }, duration)
    return () => window.clearTimeout(timer)
  }, [session, verify])

  function retry() {
    setSession({ kind: 'checking' })
    void verify()
  }

  async function authenticate(mode: AuthMode, credentials: Credentials) {
    const profile = await submitCredentials(mode, credentials)
    check.current?.abort()
    const notice = mode === 'register' ? 'Your account is ready.' : 'You’re signed in.'
    setSession({ kind: 'authenticated', profile, notice })
  }

  async function signOut() {
    await endSession()
    check.current?.abort()
    setSession({ kind: 'guest', notice: 'You’re signed out.' })
  }

  return <AuthContext.Provider value={{ session, retry, authenticate, signOut }}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth requires an AuthProvider')
  return context
}
