import { ArrowLeft, ArrowRight, Database, Eye, EyeOff } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, Navigate, useLocation } from 'react-router-dom'
import { Brand } from '../components/Brand'
import { ThemeButton } from '../components/Theme'
import { useAuth } from '../features/auth/AuthProvider'
import { getDestination } from '../features/auth/ProtectedRoute'
import { authErrorMessage, type AuthMode } from '../services/auth'

type FormErrors = { email?: string; password?: string }

export function AuthPage({ mode }: { mode: AuthMode }) {
  const { session, authenticate } = useAuth()
  const location = useLocation()
  const form = useRef<HTMLFormElement>(null)
  const main = useRef<HTMLElement>(null)
  const [errors, setErrors] = useState<FormErrors>({})
  const [message, setMessage] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [showPassword, setShowPassword] = useState(false)
  const registration = mode === 'register'
  const destination = getDestination(location.state)
  const title = registration ? 'Create an account' : 'Sign in'

  useEffect(() => {
    main.current?.focus({ preventScroll: true })
  }, [])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (submitting) return
    const data = new FormData(event.currentTarget)
    const email = String(data.get('email') ?? '').trim()
    const password = String(data.get('password') ?? '')
    const length = Array.from(password).length
    const next: FormErrors = {}
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/u.test(email)) next.email = 'Enter a valid email address.'
    if (length === 0) next.password = 'Enter your password.'
    if (registration && length > 0 && length < 15) next.password = 'Use at least 15 characters.'
    if (length > 128) next.password = 'Use at most 128 characters.'
    setErrors(next)
    setMessage('')
    if (next.email || next.password) {
      form.current?.querySelector<HTMLInputElement>(next.email ? '#auth-email' : '#auth-password')?.focus()
      return
    }

    setSubmitting(true)
    try {
      await authenticate(mode, { email, password })
    } catch (error) {
      setMessage(authErrorMessage(error))
      setSubmitting(false)
    }
  }

  if (session.kind === 'authenticated') {
    return <Navigate to={destination} replace state={{ notice: session.notice }} />
  }

  return (
    <>
      <header className="site-header">
        <div className="site-width auth-header">
          <Brand />
          <div className="header-actions">
            <Link className="home-link" to="/"><ArrowLeft size={15} aria-hidden="true" /> Home</Link>
            <ThemeButton />
          </div>
        </div>
      </header>
      <main id="main-content" ref={main} tabIndex={-1} className="site-width auth-layout">
        <section className="auth-card" aria-labelledby="auth-title">
          <p className="section-kicker">SchemaPilot workspace</p>
          <h1 id="auth-title">{title}</h1>
          <p className="auth-intro">
            {registration ? 'Use your email to set up a SchemaPilot account.' : 'Continue to your SchemaPilot workspace.'}
          </p>
          {typeof location.state?.notice === 'string' && <p className="auth-notice" role="status">{location.state.notice}</p>}
          {session.kind === 'checking' && <p className="auth-pending" role="status">Checking for an existing session…</p>}
          {message && <p className="auth-error" role="alert">{message}</p>}

          <form ref={form} noValidate onSubmit={submit} className="auth-form">
            <div className="auth-field">
              <label htmlFor="auth-email">Email address</label>
              <input id="auth-email" name="email" type="email" autoComplete="email"
                autoCapitalize="none" spellCheck={false} required aria-invalid={!!errors.email}
                aria-describedby={errors.email ? 'email-error' : undefined} />
              {errors.email && <p className="field-error" id="email-error">{errors.email}</p>}
            </div>
            <div className="auth-field">
              <label htmlFor="auth-password">Password</label>
              <div className="password-input">
                <input id="auth-password" name="password" type={showPassword ? 'text' : 'password'}
                  autoComplete={registration ? 'new-password' : 'current-password'}
                  required aria-invalid={!!errors.password}
                  aria-describedby={errors.password ? 'password-error' : registration ? 'password-hint' : undefined} />
                <button type="button" aria-label={showPassword ? 'Hide password' : 'Show password'}
                  className="icon-button" onClick={() => setShowPassword(!showPassword)}>
                  {showPassword ? <EyeOff size={18} aria-hidden="true" /> : <Eye size={18} aria-hidden="true" />}
                </button>
              </div>
              {errors.password
                ? <p className="field-error" id="password-error">{errors.password}</p>
                : registration && <p id="password-hint">Use 15 to 128 characters.</p>}
            </div>
            <button className="button button-primary auth-submit" type="submit"
              disabled={submitting || session.kind === 'checking'}>
              {submitting ? (registration ? 'Creating account…' : 'Signing in…') : title}
              {!submitting && <ArrowRight size={16} aria-hidden="true" />}
            </button>
          </form>
          <p className="auth-switch">
            {registration ? 'Already have an account? ' : 'New to SchemaPilot? '}
            <Link to={registration ? '/login' : '/register'} state={{ destination: location.state?.destination }}>
              {registration ? 'Sign in' : 'Create an account'}
            </Link>
          </p>
        </section>
        <aside className="auth-aside" aria-label="About the workspace">
          <span className="feature-icon"><Database size={22} aria-hidden="true" /></span>
          <h2>Review database changes in one workspace.</h2>
          <p>Return to your workspace to check service status and follow your migration work as it becomes available.</p>
        </aside>
      </main>
    </>
  )
}
