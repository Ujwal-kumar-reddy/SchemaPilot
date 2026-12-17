type Status = 'available' | 'unavailable' | 'invalid_credentials' | 'model_unavailable' | 'rate_limited' | 'unverified'
  | 'permission_denied' | 'network_error' | 'timeout' | 'invalid_response' | 'request_rejected'
export type Provider = { provider: 'groq'; configuration: 'configured' | 'unconfigured'; availability: Status; model: string | null }
export type Reason = 'clarity' | 'validation_detail' | 'rollout_sequence'
export type MigrationFocus = 'sql_review' | 'rollback_limits' | 'test_scenarios'
export type DraftScope = { id: string; version: number }
export type Grounded = { text: string; evidence: string[] }
export type Evidence = {
  id: string; description: string; finding_id: string | null; object_name: string | null
  severity: string | null; source_locations: string[]
}
export type Citation = { id: string; title: string; url: string; version: string; excerpt: string; verified_on: string; relevance: number }
export type Saved = { id: string; created_at: string; finding_id: string | null; model: string
  status?: 'completed' | 'failed'
  draft_id?: string | null; draft_version?: number | null }
export type Report = Saved & {
  summary: Grounded; confirmed_findings: Evidence[]; potential_impacts: Grounded[]
  supporting_evidence: Evidence[]; recommendations: Grounded[]; migration_considerations: Grounded[]
  validation_steps: Grounded[]; validation_queries: { purpose: string; template: string }[]
  missing_information: string[]; retrieved_sources: Citation[]; limitations: string[]
}

const root = '/api/v1/investigations'
const path = (analysis: string) => `/analyses/${encodeURIComponent(analysis)}`

async function request<T>(route: string, signal: AbortSignal, body?: object): Promise<T> {
  const options: RequestInit = {
    credentials: 'same-origin', cache: 'no-store', signal: AbortSignal.any([signal, AbortSignal.timeout(36_000)]),
  }
  if (body) {
    options.method = 'POST'
    options.headers = { 'Content-Type': 'application/json' }
    options.body = JSON.stringify(body)
  }
  const response = await fetch(root + route, options)
  const data = await response.json().catch(() => null)
  if (!response.ok || !data) {
    throw new Error(typeof data?.detail?.message === 'string' ? data.detail.message : 'The investigation service could not complete the request.')
  }
  return data
}

export const investigationApi = {
  provider: (signal: AbortSignal) => request<Provider>('/provider', signal),
  check: (signal: AbortSignal) => request<Provider>('/provider/check', signal, {}),
  history: (analysis: string, signal: AbortSignal) => request<Saved[]>(path(analysis), signal),
  report: (analysis: string, id: string, signal: AbortSignal) => request<Report>(`${path(analysis)}/${encodeURIComponent(id)}`, signal),
  run: (analysis: string, finding: string | null, previous: string | null, reason: Reason | null, signal: AbortSignal,
    scope?: DraftScope, focus?: MigrationFocus) =>
    request<Report>(path(analysis), signal, {
      consent: true, consent_version: 'investigation-disclosure.v1', finding_id: finding,
      regenerate_from: previous, reason,
      ...(scope ? { draft_id: scope.id, draft_version: scope.version, migration_focus: focus } : {}),
    }),
  exportUrl: (analysis: string, id: string) => `${root}${path(analysis)}/${encodeURIComponent(id)}/export`,
}
