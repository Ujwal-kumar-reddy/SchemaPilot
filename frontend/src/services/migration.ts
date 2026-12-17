export type Status = 'draft' | 'generated' | 'under_review' | 'validated' | 'approved' | 'exported' | 'rejected'
export type Check = { id: string; kind: string; object_name: string; expectation: string; result: 'not_run' | 'passed' | 'failed' }
export type Diagnostic = {
  rule_id: string; severity: 'error' | 'warning' | 'info'; evidence: string; recommendation: string
  statement?: string | null; object_name?: string | null
}
export type StaticReport = {
  status: 'passed' | 'failed'; syntax: 'accepted_subset' | 'rejected'; statements: number; findings: Diagnostic[]
  compiled_sql: string; compiled_rollback: string | null; review_digest: string; tests: Check[]
}
export type Sandbox = {
  status: string; executed: boolean; target_matches: boolean | null; rollback: 'not_run' | 'passed' | 'failed'
  cleaned_up: boolean | null; tests: Check[]; findings: Diagnostic[]
}
export type Summary = { id: string; analysis_id: string; status: Status; current_version: number; created_at: string }
type Version = {
  version: number; status: Status; sql: string; reviewed_rollback: string | null; validation: StaticReport | null; sandbox: Sandbox | null
}
export type Draft = Summary & {
  generated_sql: string; generated_rollback: string | null; baseline_sql: string | null; target_sql: string | null
  generation_notes: string[]; rollback_limitations: string[]; versions: number[]; version: Version; sandbox_available: boolean
  events: { action: string; status: Status; created_at: string; version: number }[]
  changes: { id: string; name: string; change: string; object_type: string }[]
  risks: { id: string; severity: string; rule_name: string; subject: { name: string }; mitigation: string
    evidence: { paths: { tables: { name: string }[] }[] } }[]
}

const root = '/api/v1/migrations'
const route = (id: string) => `/drafts/${encodeURIComponent(id)}`

async function response(path: string, signal: AbortSignal, body?: object) {
  const result = await fetch(root + path, {
    credentials: 'same-origin', cache: 'no-store', signal: AbortSignal.any([signal, AbortSignal.timeout(45_000)]),
    ...(body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}),
  })
  if (!result.ok) {
    const detail = await result.json().catch(() => null)
    throw new Error(typeof detail?.detail?.message === 'string' ? detail.detail.message : 'The migration workspace request failed.')
  }
  return result
}

async function json<T>(path: string, signal: AbortSignal, body?: object): Promise<T> {
  return (await response(path, signal, body)).json()
}

export const migrationApi = {
  list: (analysis: string, signal: AbortSignal) => json<Summary[]>(`/analyses/${encodeURIComponent(analysis)}`, signal),
  create: (analysis: string, signal: AbortSignal) => json<Draft>('/drafts', signal, { analysis_id: analysis }),
  get: (id: string, signal: AbortSignal, version?: number) => json<Draft>(route(id) + (version ? `?version=${version}` : ''), signal),
  save: (id: string, version: number, sql: string, rollback: string, reviewed: boolean, signal: AbortSignal) =>
    json<Draft>(route(id) + '/versions', signal, {
      current_version: version, sql, reviewed_rollback: rollback || null, rollback_reviewed: reviewed,
    }),
  review: (id: string, version: number, status: 'under_review' | 'approved' | 'rejected', signal: AbortSignal) =>
    json<Draft>(route(id) + '/review', signal, { version, status }),
  validate: (id: string, version: number, signal: AbortSignal) =>
    json<StaticReport>(route(id) + '/validate', signal, { version }),
  sandbox: (id: string, version: number, reviewDigest: string, rollback: boolean, signal: AbortSignal) =>
    json<Sandbox>(route(id) + '/sandbox', signal, { version, review_digest: reviewDigest, approved: true, check_rollback: rollback }),
  tests: (id: string, version: number, signal: AbortSignal) =>
    json<Check[]>(route(id) + '/tests?version=' + version, signal),
  export: (id: string, version: number, direction: 'forward' | 'rollback', signal: AbortSignal) =>
    response(`${route(id)}/export/${direction}`, signal, { version }).then((result) => result.blob()),
}
