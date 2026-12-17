import { Github } from 'lucide-react'
import { useEffect, useState } from 'react'
import { repositoryApi, repositoryError, type GitHubConnection, type GitHubRepository, type Repository } from '../../services/repositories'

export function GitHubImport({ onImport }: { onImport: (repository: Repository) => void }) {
  const [connection, setConnection] = useState<GitHubConnection | null>(null)
  const [repositories, setRepositories] = useState<GitHubRepository[] | null>(null)
  const [selected, setSelected] = useState('')
  const [allowPrivate, setAllowPrivate] = useState(false)
  const [busy, setBusy] = useState<'connect' | 'import' | 'disconnect' | null>(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const repository = repositories?.find((item) => String(item.id) === selected)

  useEffect(() => {
    const controller = new AbortController()
    repositoryApi.githubStatus(controller.signal).then(async (status) => {
      if (controller.signal.aborted) return
      setConnection(status)
      if (status.connected) {
        const choices = await repositoryApi.githubRepositories(controller.signal)
        if (!controller.signal.aborted) setRepositories(choices)
      }
    }).catch((failure) => {
      if (!controller.signal.aborted) setError(repositoryError(failure))
    })
    return () => controller.abort()
  }, [attempt])

  async function connect() {
    setBusy('connect')
    setError('')
    try {
      const response = await repositoryApi.githubConnect()
      const redirect = new URL(response.authorization_url)
      if (redirect.origin !== 'https://github.com' || redirect.pathname !== '/login/oauth/authorize') {
        throw new Error('The GitHub authorization URL is invalid.')
      }
      window.location.assign(redirect)
    } catch (failure) {
      setError(repositoryError(failure))
      setBusy(null)
    }
  }

  async function disconnect() {
    setBusy('disconnect')
    setError('')
    try {
      await repositoryApi.githubDisconnect()
      setConnection({ configured: true, connected: false })
      setRepositories(null)
      setSelected('')
      setAllowPrivate(false)
    } catch (failure) {
      setError(repositoryError(failure))
    } finally {
      setBusy(null)
    }
  }

  async function importSelected() {
    if (!repository || (repository.private && !allowPrivate)) return
    setBusy('import')
    setError('')
    try {
      onImport(await repositoryApi.githubImport(repository.id, allowPrivate))
      setSelected('')
      setAllowPrivate(false)
    } catch (failure) {
      setError(repositoryError(failure))
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="ingest-method">
      <h3><Github size={17} aria-hidden="true" /> GitHub</h3>
      {error && <p role="alert" className="ingest-error">{error}</p>}
      {!connection && !error && <p role="status">Checking GitHub availability…</p>}
      {!connection && error && <button type="button" className="button button-outline button-small" onClick={() => {
        setError('')
        setAttempt((current) => current + 1)
      }}>Retry GitHub</button>}
      {connection && !connection.configured && <p>GitHub imports need a read-only GitHub App configured by the server owner.</p>}
      {connection?.configured && !connection.connected && (
        <>
          <p>Authorize the App to choose from repositories you can access.</p>
          <button className="button button-outline button-small" type="button" disabled={!!busy} onClick={() => { void connect() }}>
            {busy === 'connect' ? 'Opening GitHub…' : 'Connect GitHub'}
          </button>
        </>
      )}
      {connection?.connected && (
        <>
          {!repositories && !error && <p role="status">Loading accessible repositories…</p>}
          {repositories?.length === 0 && <p>No repositories are available. Install the App on a repository and reconnect.</p>}
          {!!repositories?.length && (
            <>
              <label htmlFor="github-repository">Repository</label>
              <select id="github-repository" value={selected} disabled={!!busy} onChange={(event) => {
                setSelected(event.currentTarget.value)
                setAllowPrivate(false)
              }}>
                <option value="">Select a repository</option>
                {repositories.map((item) => (
                  <option value={item.id} key={item.id}>{item.full_name}{item.private ? ' (private)' : ''}</option>
                ))}
              </select>
              {repository?.private && (
                <label className="private-consent">
                  <input type="checkbox" checked={allowPrivate} disabled={!!busy}
                    onChange={(event) => setAllowPrivate(event.currentTarget.checked)} />
                  I authorize SchemaPilot to copy database-related files from this private repository.
                </label>
              )}
              <button className="button button-primary button-small" type="button"
                disabled={!repository || (repository.private && !allowPrivate) || !!busy}
                onClick={() => { void importSelected() }}>
                {busy === 'import' ? 'Processing GitHub files…' : 'Import repository'}
              </button>
            </>
          )}
          <button className="button button-outline button-small" type="button" disabled={!!busy}
            onClick={() => { void disconnect() }}>Disconnect GitHub</button>
        </>
      )}
    </div>
  )
}
