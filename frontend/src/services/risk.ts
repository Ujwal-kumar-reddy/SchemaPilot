import type { Source } from './schema'

export const severityOrder = ['critical', 'high', 'medium', 'low', 'informational'] as const
export type Severity = typeof severityOrder[number]
export const categories = {
  destructive: 'Destructive', compatibility: 'Data compatibility', integrity: 'Referential integrity',
  performance: 'Performance', backward_compatibility: 'Backward compatibility',
} as const
export type Category = keyof typeof categories
export type Level = Severity | 'no_rules_triggered'
type Snapshot = { id: string; repository_id: string; repository_name: string; label: string }
export type Subject = { id: string; kind: string; name: string; table_id: string; side: 'before' | 'after' }
type Path = { kind: 'foreign_key' | 'orm'; side: 'before' | 'after'; tables: Subject[]; columns: Subject[]; relationship_ids: string[]; sources: Source[] }
export type Finding = {
  id: string; rule_id: string; rule_name: string; category: Category; severity: Severity
  certainty: 'observed' | 'conditional'; description: string; mitigation: string; subject: Subject
  trigger: string; required_evidence: string
  evidence: { comparison_ids: string[]; sources: Source[]; paths: Path[]; paths_omitted: number
    related: Subject[]; related_omitted: number; before: Record<string, unknown> | null; after: Record<string, unknown> | null }
}
export type Overview = {
  id: string; before: Snapshot; after: Snapshot; engine_version: string; created_at: string; assessment: Level; total_findings: number
}
export type Analysis = Overview & {
  summary: {
    assessment: Level; total_findings: number; severity_counts: Record<Severity, number>; affected_tables: Subject[]
    affected_constraints: Subject[]; affected_indexes: Subject[]; critical_finding_ids: string[]; recommended_actions: string[]
    coverage: { before_blocking_diagnostics: number; after_blocking_diagnostics: number; before_graph_issues: number
      after_graph_issues: number; limitations: string[] }
  }
  features: { schema_version: string } & Record<string, string | number>
}
type Page<T> = { items: T[]; next_offset: number | null }
export type Filters = { severity: string; category: string; search: string }

async function fetchRisk<T>(path: string, signal?: AbortSignal, payload?: unknown): Promise<T> {
  const timeout = AbortSignal.timeout(85_000)
  const answer = await fetch(`/api/v1/risk${path}`, {
    cache: 'no-store', credentials: 'same-origin', signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    ...(payload !== undefined && { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }),
  })
  const body = await answer.json().catch(() => null)
  if (!answer.ok || !body) {
    throw new Error(body?.detail?.message ?? 'SchemaPilot could not read the assessment. Try again.')
  }
  return body
}

export const riskApi = {
  run: (before: string, after: string) => fetchRisk<Analysis>('/analyses', undefined, { before, after }),
  get: (id: string, signal?: AbortSignal) => fetchRisk<Analysis>(`/analyses/${id}`, signal),
  history: (signal?: AbortSignal, offset = 0) => fetchRisk<Page<Overview>>(`/analyses?offset=${offset}`, signal),
  findings: (id: string, filters: Filters, offset: number, signal?: AbortSignal) => {
    const params = new URLSearchParams({ offset: String(offset) })
    for (const [key, value] of Object.entries(filters)) if (value) params.set(key, value)
    return fetchRisk<Page<Finding> & { total: number }>(`/analyses/${id}/findings?${params}`, signal)
  },
  exportUrl: (id: string) => `/api/v1/risk/analyses/${id}/export`,
}

export function severityLabel(severity: Level) {
  return severity === 'no_rules_triggered' ? 'No rules triggered' : severity[0].toUpperCase() + severity.slice(1)
}

export function tableUrl(analysis: Analysis, subject: Subject) {
  const snapshot = analysis[subject.side]
  const query = new URLSearchParams({ snapshot: snapshot.id, table: subject.table_id })
  return `/workspace/schema/${snapshot.repository_id}?${query}`
}

export function comparisonUrl(analysis: Analysis) {
  const query = new URLSearchParams({ view: 'compare', before: analysis.before.id, after: analysis.after.id })
  return `/workspace/schema/${analysis.after.repository_id}?${query}`
}
