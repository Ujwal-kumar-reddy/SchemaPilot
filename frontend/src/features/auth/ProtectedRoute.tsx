import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from './AuthProvider'

type Destination = { pathname: string; hash: string; search?: string }
type NavigationState = { destination?: Destination; notice?: string }

export function getDestination(state: NavigationState | null) {
  const target = state?.destination
  if (target && (['/workspace/risk', '/workspace/models'].includes(target.pathname)
    || /^\/workspace\/(?:schema|investigations|migrations)\/[0-9a-f-]{36}$/i.test(target.pathname))) {
    return { pathname: target.pathname, search: typeof target.search === 'string' && target.search.startsWith('?') ? target.search : '' }
  }
  return target && (target.pathname === '/workspace' || target.pathname === '/dashboard')
    ? { pathname: '/workspace', hash: typeof target.hash === 'string' ? target.hash : '' }
    : '/workspace'
}

export function SessionStatus() {
  const { session, retry } = useAuth()

  return (
    <main className="site-width session-status" id="main-content" tabIndex={-1}>
      {session.kind === 'unavailable' ? (
        <>
          <h1>Session check unavailable</h1>
          <p role="alert">SchemaPilot could not verify your session. Try again to continue.</p>
          <button className="button button-primary" type="button" onClick={retry}>Try again</button>
        </>
      ) : (
        <>
          <h1>Checking your session</h1>
          <p role="status">Connecting to SchemaPilot…</p>
        </>
      )}
    </main>
  )
}

export function ProtectedRoute() {
  const { session } = useAuth()
  const { pathname, hash, search } = useLocation()

  if (session.kind === 'guest') {
    const state: NavigationState = { destination: { pathname, hash, search }, notice: session.notice }
    return <Navigate to="/login" replace state={state} />
  }

  return session.kind === 'authenticated' ? <Outlet /> : <SessionStatus />
}
