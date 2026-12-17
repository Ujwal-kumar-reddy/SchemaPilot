export type Repository = {
  id: string
  name: string
  source: 'sql' | 'zip' | 'github' | 'demo'
  status: 'ready'
  file_count: number
  total_bytes: number
  created_at: string
  github_full_name: string | null
  github_commit: string | null
  github_private: boolean | null
}

export type SourceFile = {
  id: string
  path: string
  kind: 'sql' | 'alembic' | 'sqlalchemy' | 'configuration' | 'schema_document'
  size: number
  sha256: string
}

export type GitHubRepository = { id: number; full_name: string; private: boolean }
export type GitHubConnection = { configured: boolean; connected: boolean }
export type UploadLimits = { sql_bytes: number; zip_bytes: number }
export type UploadKind = 'sql' | 'zip'

function failure(raw: string, status: number) {
  try {
    const body = JSON.parse(raw)
    if (typeof body?.detail?.message === 'string') return new Error(body.detail.message)
  } catch {
    // The reverse proxy can reject requests before reaching the API.
  }
  if (status === 413) return new Error('The upload exceeds the permitted size.')
  if (status === 401) return new Error('Your session has expired. Sign in again.')
  return new Error('The request could not be completed. Try again.')
}

async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const deadline = AbortSignal.timeout(70_000)
  const response = await fetch(`/api/v1${path}`, {
    ...options,
    credentials: 'same-origin',
    cache: 'no-store',
    signal: options.signal ? AbortSignal.any([options.signal, deadline]) : deadline,
  })
  if (!response.ok) throw failure(await response.text(), response.status)
  if (response.status === 204) return undefined as T
  return response.json()
}

export const repositoryApi = {
  list: (signal?: AbortSignal) => api<Repository[]>('/repositories', { signal }),
  limits: (signal?: AbortSignal) => api<UploadLimits>('/repositories/options', { signal }),
  files: (id: string, signal?: AbortSignal) => api<SourceFile[]>(`/repositories/${id}/files`, { signal }),
  remove: (id: string) => api<void>(`/repositories/${id}`, { method: 'DELETE' }),
  githubStatus: (signal?: AbortSignal) => api<GitHubConnection>('/github/connection', { signal }),
  githubConnect: () => api<{ authorization_url: string }>('/github/connection', { method: 'POST' }),
  githubDisconnect: () => api<void>('/github/connection', { method: 'DELETE' }),
  githubComplete: (state: string, code: string) => api<GitHubConnection>('/github/connection/complete', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ state, code }),
  }),
  githubRepositories: (signal?: AbortSignal) => api<GitHubRepository[]>('/github/repositories', { signal }),
  githubImport: (repositoryId: number, allowPrivate: boolean) => api<Repository>('/repositories/github', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ repository_id: repositoryId, allow_private: allowPrivate }),
  }),
}

export function uploadRepository(kind: UploadKind, file: File, progress: (percent: number | null) => void) {
  return new Promise<Repository>((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `/api/v1/repositories/uploads/${kind}`)
    xhr.timeout = 120_000
    xhr.setRequestHeader('X-Upload-Name', encodeURIComponent(file.name))
    xhr.setRequestHeader('Content-Type', kind === 'sql' ? 'application/sql' : 'application/zip')
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) progress(Math.min(99, Math.round(event.loaded / event.total * 100)))
    }
    xhr.upload.onload = () => progress(null)
    xhr.onload = () => {
      if (xhr.status !== 201) return reject(failure(xhr.responseText, xhr.status))
      try {
        resolve(JSON.parse(xhr.responseText) as Repository)
      } catch {
        reject(new Error('The server returned an unexpected upload response. Refresh the repository list.'))
      }
    }
    xhr.onerror = () => reject(new Error('The upload connection was interrupted. Try again.'))
    xhr.ontimeout = () => reject(new Error('The upload timed out. Refresh the repository list before retrying.'))
    xhr.send(file)
  })
}

export function repositoryError(error: unknown) {
  if (error instanceof TypeError || error instanceof DOMException) {
    return 'The repository service could not be reached. Try again.'
  }
  return error instanceof Error ? error.message : 'The repository request failed.'
}
