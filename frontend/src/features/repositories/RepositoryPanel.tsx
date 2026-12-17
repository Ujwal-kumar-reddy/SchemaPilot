import { FileArchive, FileCode, FolderGit2, Trash2 } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import {
  repositoryApi, repositoryError, uploadRepository, type Repository, type SourceFile, type UploadKind, type UploadLimits,
} from '../../services/repositories'
import { GitHubImport } from './GitHubImport'

const launchers = [
  { kind: 'sql', label: 'SQL file', icon: FileCode },
  { kind: 'zip', label: 'Project ZIP', icon: FileArchive },
] as const

const kinds: Record<SourceFile['kind'], string> = {
  sql: 'SQL', alembic: 'Alembic', sqlalchemy: 'SQLAlchemy',
  configuration: 'Configuration', schema_document: 'Schema document',
}

function bytes(value: number) {
  if (value < 1024) return `${value} B`
  if (value < 1_048_576) return `${(value / 1024).toFixed(1)} KiB`
  return `${(value / 1_048_576).toFixed(1)} MiB`
}

function UploadForm({ kind, label, icon: Icon, maximum, onImport }: {
  kind: UploadKind; label: string; icon: typeof FileCode; maximum?: number; onImport: (repository: Repository) => void
}) {
  const [progress, setProgress] = useState<number | null | undefined>()
  const [error, setError] = useState('')
  const [fileName, setFileName] = useState('')
  const busy = progress !== undefined

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const form = event.currentTarget
    const file = new FormData(form).get('source')
    if (!(file instanceof File) || !file.name) {
      setError(`Choose a ${label.toLowerCase()} to upload.`)
      return
    }
    if (!file.name.toLowerCase().endsWith(`.${kind}`) || !file.size || (maximum !== undefined && file.size > maximum)) {
      setError(`Choose a nonempty .${kind} file${maximum ? ` no larger than ${bytes(maximum)}` : ''}.`)
      return
    }
    setError('')
    setProgress(0)
    try {
      const repository = await uploadRepository(kind, file, setProgress)
      onImport(repository)
      form.reset()
      setFileName('')
    } catch (failure) {
      setError(repositoryError(failure))
    } finally {
      setProgress(undefined)
    }
  }

  return (
    <form className="ingest-method" onSubmit={(event) => { void submit(event) }}>
      <h3><Icon size={17} aria-hidden="true" /> {label}</h3>
      <p>{kind === 'sql' ? 'Import one UTF-8 PostgreSQL SQL file.' : 'Inspect an archive for database-related files.'}
        {maximum !== undefined && ` Up to ${bytes(maximum)}.`}</p>
      <div className="file-picker">
        <input id={`upload-${kind}`} name="source" type="file" accept={`.${kind}`} disabled={busy}
          aria-label={`Choose ${label}`} onChange={(event) => {
            setFileName(event.currentTarget.files?.[0]?.name ?? '')
            setError('')
          }} />
        <label className="button button-outline button-small" htmlFor={`upload-${kind}`}>Choose file</label>
        <span title={fileName}>{fileName || 'No file chosen'}</span>
      </div>
      {error && <p role="alert" className="ingest-error">{error}</p>}
      <button className="button button-primary button-small" type="submit" disabled={busy || !fileName}>Upload {kind.toUpperCase()}</button>
      {typeof progress === 'number' && (
        <div className="upload-progress">
          <progress max={100} value={progress} aria-label={`${label} upload progress`} />
          <span>{progress}%</span>
        </div>
      )}
      {progress === null && <p role="status">Processing {label.toLowerCase()}…</p>}
    </form>
  )
}

function FileInventory({ id }: { id: string }) {
  const [files, setFiles] = useState<SourceFile[] | null>(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    repositoryApi.files(id, controller.signal).then((result) => {
      if (!controller.signal.aborted) setFiles(result)
    }).catch((failure) => {
      if (!controller.signal.aborted) setError(repositoryError(failure))
    })
    return () => controller.abort()
  }, [id, attempt])

  if (error) return <div className="ingest-inventory"><p role="alert">{error}</p>
    <button className="button button-outline button-small" type="button" onClick={() => { setError(''); setAttempt(attempt + 1) }}>Retry inventory</button>
  </div>
  if (!files) return <p role="status" className="ingest-inventory">Loading file inventory…</p>
  return <ul className="ingest-inventory" aria-label="File inventory">
    {files.map((file) => <li key={file.id}><code>{file.path}</code>
      <span>{kinds[file.kind]} · {bytes(file.size)}</span></li>)}
  </ul>
}

export function RepositoryPanel({ onChange, revision = 0 }: { onChange?: () => void; revision?: number }) {
  const [repositories, setRepositories] = useState<Repository[] | null>(null)
  const [limits, setLimits] = useState<UploadLimits>()
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [opened, setOpened] = useState<string | null>(null)
  const [confirming, setConfirming] = useState<string | null>(null)
  const [deleting, setDeleting] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    repositoryApi.list(controller.signal).then((result) => {
      if (!controller.signal.aborted) setRepositories(result)
    }).catch((failure) => {
      if (!controller.signal.aborted) setError(repositoryError(failure))
    })
    repositoryApi.limits(controller.signal).then(setLimits).catch(() => {})
    return () => controller.abort()
  }, [attempt, revision])

  function added(result: Repository) {
    if (repositories === null) {
      setAttempt((current) => current + 1)
    } else {
      setRepositories((current) => [result, ...(current ?? []).filter((item) => item.id !== result.id)])
    }
    setNotice(`Imported ${result.name}.`)
    setOpened(result.id)
    onChange?.()
  }

  async function remove(repo: Repository) {
    setDeleting(true)
    setError('')
    setNotice('')
    try {
      await repositoryApi.remove(repo.id)
      setRepositories((current) => current?.filter((item) => item.id !== repo.id) ?? [])
      setConfirming(null)
      if (opened === repo.id) setOpened(null)
      setNotice(`Deleted ${repo.name}.`)
      onChange?.()
    } catch (failure) {
      setError(repositoryError(failure))
    } finally {
      setDeleting(false)
    }
  }

  return (
    <section className="workspace-panel repository-panel" id="repositories" aria-labelledby="repositories-label">
      <div className="panel-heading panel-title"><FolderGit2 size={18} aria-hidden="true" /><h2 id="repositories-label">Repositories</h2></div>
      <div className="repository-body">
        <div className="ingest-methods">
          {launchers.map((item) => <UploadForm key={item.kind} {...item}
            maximum={item.kind === 'sql' ? limits?.sql_bytes : limits?.zip_bytes} onImport={added} />)}
          <GitHubImport onImport={added} />
        </div>
        {notice && <p role="status" className="auth-notice">{notice}</p>}
        {error && <div className="ingest-error"><p role="alert">{error}</p>{repositories === null && (
          <button type="button" className="button button-outline button-small" onClick={() => {
            setError('')
            setAttempt(attempt + 1)
          }}>Reload repositories</button>
        )}</div>}
        {repositories === null && !error && <p role="status" className="repository-empty">Loading repositories…</p>}
        {repositories?.length === 0 && <div className="repository-empty"><h3>No repositories yet</h3><p>Import a SQL file, project ZIP, or GitHub repository to see its file inventory.</p></div>}
        {!!repositories?.length && <ul className="repository-list" aria-label="Imported repositories">
          {repositories.map((repo) => (
            <li key={repo.id} className="repository-item">
              <div className="repository-summary">
                <div>
                  <h3>{repo.name}</h3>
                  <p>{repo.source === 'github' ? 'GitHub' : repo.source === 'demo' ? 'Fictional demo' : repo.source.toUpperCase()} · {repo.file_count} {repo.file_count === 1 ? 'file' : 'files'} · {bytes(repo.total_bytes)}
                    {repo.github_private ? ' · Private' : ''}{repo.github_commit && ` · ${repo.github_commit.slice(0, 7)}`}</p>
                </div>
                <span className="status-pill" data-state="ready">Ready</span>
                <Link className="button button-outline button-small" to={`/workspace/schema/${repo.id}`}>Explore schema</Link>
                <button className="button button-outline button-small" type="button" aria-expanded={opened === repo.id}
                  onClick={() => setOpened(opened === repo.id ? null : repo.id)}>{opened === repo.id ? 'Hide files' : 'View files'}</button>
                <button className="button button-outline button-small" type="button" aria-label={`Delete ${repo.name}`}
                  disabled={deleting} onClick={() => setConfirming(repo.id)}><Trash2 size={15} aria-hidden="true" /> Delete</button>
              </div>
              {confirming === repo.id && <div className="delete-confirmation">
                <p>Delete this import and all its stored files?</p>
                <button className="button button-outline button-small" type="button" disabled={deleting} onClick={() => setConfirming(null)}>Cancel</button>
                <button className="button button-primary button-small" type="button" disabled={deleting}
                  onClick={() => { void remove(repo) }}>{deleting ? 'Deleting…' : 'Delete import'}</button>
              </div>}
              {opened === repo.id && <FileInventory id={repo.id} />}
            </li>
          ))}
        </ul>}
      </div>
    </section>
  )
}
