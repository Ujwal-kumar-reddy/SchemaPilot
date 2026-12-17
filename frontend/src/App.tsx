import { lazy, Suspense, useEffect } from 'react'
import { Link, Route, Routes, useLocation } from 'react-router-dom'
import { Brand } from './components/Brand'
import { ThemeProvider } from './components/Theme'
import { AuthProvider } from './features/auth/AuthProvider'
import { ProtectedRoute } from './features/auth/ProtectedRoute'
import { AuthPage } from './pages/AuthPage'
import { GitHubCallback } from './pages/GitHubCallback'
import { Landing } from './pages/Landing'

const SchemaExplorer = lazy(() => import('./pages/SchemaExplorer'))
const MigrationRisk = lazy(() => import('./pages/MigrationRisk'))
const ModelEvaluation = lazy(() => import('./pages/ModelEvaluation'))
const Investigation = lazy(() => import('./pages/Investigation'))
const MigrationWorkspace = lazy(() => import('./pages/MigrationWorkspace'))
const Workspace = lazy(() => import('./pages/Workspace').then((module) => ({ default: module.Workspace })))

function WorkspaceRoute() {
  return <Suspense fallback={<main id="main-content" className="site-width session-status"><p role="status">Loading workspace…</p></main>}>
    <Workspace />
  </Suspense>
}

function RoutePosition() {
  const { pathname, hash } = useLocation()

  useEffect(() => {
    const titles: Record<string, string> = {
      '/workspace': 'Workspace',
      '/dashboard': 'Workspace',
      '/login': 'Sign in',
      '/register': 'Create an account',
      '/github/callback': 'Connect GitHub',
      '/workspace/risk': 'Migration Risk Analysis',
      '/workspace/models': 'ML model evaluation',
    }
    const title = pathname.startsWith('/workspace/investigations/') ? 'AI migration investigation'
      : pathname.startsWith('/workspace/migrations/') ? 'Migration review'
      : pathname.startsWith('/workspace/schema/') ? 'Schema explorer' : titles[pathname]
    document.title = title ? `${title} | SchemaPilot` : 'SchemaPilot | Database migration intelligence'

    if (!hash) {
      window.scrollTo(0, 0)
      document.getElementById('main-content')?.focus({ preventScroll: true })
    }
  }, [pathname, hash])

  return null
}

export function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <a className="skip-link" href="#main-content">Skip to content</a>
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/login" element={<AuthPage key="login" mode="login" />} />
          <Route path="/register" element={<AuthPage key="register" mode="register" />} />
          <Route element={<ProtectedRoute />}>
            <Route path="/workspace" element={<WorkspaceRoute />} />
            <Route path="/dashboard" element={<WorkspaceRoute />} />
            <Route path="/workspace/risk" element={<Suspense fallback={
              <main id="main-content" className="site-width session-status"><p role="status">Loading migration risk…</p></main>
            }><MigrationRisk /></Suspense>} />
            <Route path="/workspace/models" element={<Suspense fallback={
              <main id="main-content" className="site-width session-status"><p role="status">Loading the model workspace…</p></main>
            }><ModelEvaluation /></Suspense>} />
            <Route path="/workspace/investigations/:analysisId" element={<Suspense fallback={
              <main id="main-content" className="site-width session-status"><p role="status">Loading investigation workspace…</p></main>
            }><Investigation /></Suspense>} />
            <Route path="/workspace/migrations/:analysisId" element={<Suspense fallback={
              <main id="main-content" className="site-width session-status"><p role="status">Loading migration review…</p></main>
            }><MigrationWorkspace /></Suspense>} />
            <Route path="/workspace/schema/:repositoryId" element={<Suspense fallback={
              <main id="main-content" className="site-width session-status"><p role="status">Loading schema explorer…</p></main>
            }><SchemaExplorer /></Suspense>} />
            <Route path="/github/callback" element={<GitHubCallback />} />
          </Route>
          <Route path="*" element={
            <main id="main-content" tabIndex={-1} className="site-width missing-page">
              <Brand />
              <h1>Page not found</h1>
              <Link className="button button-primary" to="/">Back to home</Link>
            </main>
          } />
        </Routes>
        <RoutePosition />
      </AuthProvider>
    </ThemeProvider>
  )
}
