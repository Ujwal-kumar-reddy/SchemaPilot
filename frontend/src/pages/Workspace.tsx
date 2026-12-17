import { ArrowLeft, FolderGit2, GitCompareArrows, History, LayoutGrid, LogOut, Settings, ShieldCheck } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { Brand } from '../components/Brand'
import { SystemStatus } from '../components/SystemStatus'
import { ThemeButton } from '../components/Theme'
import { useAuth } from '../features/auth/AuthProvider'
import { RepositoryPanel } from '../features/repositories/RepositoryPanel'
import WorkspaceAnalytics, { DemoPanel } from '../features/workspace/WorkspaceAnalytics'
import { authErrorMessage } from '../services/auth'

export function Workspace() {
  const { session, signOut } = useAuth()
  const location = useLocation()
  const main = useRef<HTMLElement>(null)
  const [signingOut, setSigningOut] = useState(false)
  const [signOutError, setSignOutError] = useState('')
  const [revision, setRevision] = useState(0)
  const [demoRevision, setDemoRevision] = useState(0)

  useEffect(() => {
    if (location.hash) {
      document.getElementById(location.hash.slice(1))?.scrollIntoView()
    } else {
      main.current?.focus({ preventScroll: true })
    }
  }, [location.hash])

  async function leaveWorkspace() {
    setSigningOut(true)
    setSignOutError('')
    try {
      await signOut()
    } catch (error) {
      setSignOutError(authErrorMessage(error))
      setSigningOut(false)
    }
  }

  return (
    <div className="workspace">
      <header className="workspace-header">
        <Brand />
        <div className="header-actions">
          <Link className="home-link workspace-home" to="/" aria-label="Home"><ArrowLeft size={15} aria-hidden="true" /> <span>Home</span></Link>
          <ThemeButton />
          <button className="button button-outline signout-button" type="button" aria-label={signingOut ? 'Signing out' : 'Sign out'}
            disabled={signingOut} onClick={() => { void leaveWorkspace() }}>
            <LogOut size={16} aria-hidden="true" /> <span>{signingOut ? 'Signing out…' : 'Sign out'}</span>
          </button>
        </div>
      </header>

      <aside className="workspace-sidebar">
        <p className="section-kicker">Workspace</p>
        <nav aria-label="Workspace sections">
          <a className="overview-link" href="#main-content"><LayoutGrid size={18} aria-hidden="true" /> Overview</a>
          <a href="#repositories"><FolderGit2 size={18} aria-hidden="true" /> Repositories</a>
          <Link to="#analyses"><GitCompareArrows size={18} aria-hidden="true" /> Analytics</Link>
          <Link to="#history"><History size={18} aria-hidden="true" /> Migration history</Link>
          <a href="#risk"><ShieldCheck size={18} aria-hidden="true" /> Risk summary</a>
          <Link to="#settings"><Settings size={18} aria-hidden="true" /> Settings</Link>
        </nav>
      </aside>

      <main id="main-content" ref={main} className="workspace-main" tabIndex={-1}>
        <div className="workspace-heading">
          <h1>Workspace overview</h1>
          <p>Track schema changes, review risks, and prepare migrations for approval.</p>
        </div>
        {typeof location.state?.notice === 'string' && <p role="status" className="auth-notice workspace-feedback">{location.state.notice}</p>}
        {signOutError && <p role="alert" className="auth-error workspace-feedback">{signOutError}</p>}
        <div className="workspace-grid">
          <WorkspaceAnalytics revision={revision} historyOnly={location.hash === '#history'} />
          <DemoPanel onUpdate={() => { setRevision((n) => n + 1); setDemoRevision((n) => n + 1) }} />
          <RepositoryPanel onChange={() => setRevision((n) => n + 1)} revision={demoRevision} />
          <section className="workspace-panel empty-panel" id="risk" aria-labelledby="risk-label">
            <div className="panel-heading panel-title"><ShieldCheck size={18} aria-hidden="true" /><h2 id="risk-label">Risk summary</h2></div>
            <div className="empty-content">
              <h3>Review migration risks</h3><p>Compare two snapshots and inspect their rule-based findings.</p>
              <Link className="button button-outline button-small risk-dashboard-link" to="/workspace/risk">Open risk analysis</Link>
              <Link className="button button-outline button-small risk-dashboard-link" to="/workspace/models">Model evaluation</Link>
            </div>
          </section>
          <section className="workspace-panel analytics-panel" id="settings" aria-labelledby="settings-title">
            <h2 id="settings-title">Settings</h2>
            <div className="settings-row"><div><h3>Appearance</h3><p>Theme preference is saved in this browser.</p></div><ThemeButton inSettings /></div>
            {session.kind === 'authenticated' && <div className="settings-row"><div><h3>Account</h3>
              <p className="account-email">{session.profile.email}</p></div>
              <button type="button" className="button button-outline button-small" disabled={signingOut}
                onClick={() => { void leaveWorkspace() }}>{signingOut ? 'Signing out…' : 'End session'}</button></div>}
          </section>
          <SystemStatus />
        </div>
      </main>
    </div>
  )
}
