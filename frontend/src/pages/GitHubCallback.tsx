import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { repositoryApi, repositoryError } from '../services/repositories'

export function GitHubCallback() {
  const navigate = useNavigate()
  const started = useRef(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (started.current) return
    started.current = true
    const params = new URLSearchParams(window.location.search)
    const state = params.get('state')
    const code = params.get('code')
    window.history.replaceState(window.history.state, '', window.location.pathname)
    if (!state || !code || params.has('error')) {
      setError('GitHub did not authorize the connection. Return to the workspace to try again.')
      return
    }
    repositoryApi.githubComplete(state, code).then(() => {
      navigate('/workspace#repositories', { replace: true, state: { notice: 'GitHub connected. Choose a repository to import.' } })
    }).catch((failure) => setError(repositoryError(failure)))
  }, [navigate])

  return (
    <main className="site-width session-status" id="main-content" tabIndex={-1}>
      <h1>Connect GitHub</h1>
      {error ? (
        <><p role="alert">{error}</p><Link className="button button-primary" to="/workspace#repositories">Return to workspace</Link></>
      ) : <p role="status">Completing GitHub authorization…</p>}
    </main>
  )
}
