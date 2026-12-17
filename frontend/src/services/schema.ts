export type Source = { file_id: string; path: string; language: 'sql' | 'orm'; line: number; statement: number | null }
export type Column = { id: string; name: string; ordinal: number; data_type: string | null; nullable: boolean | null; default: string | null; generated: string | null; properties: string[]; source: Source }
export type Constraint = {
  id: string; kind: 'primary_key' | 'foreign_key' | 'unique' | 'check'; name: string | null; columns: string[]
  target_table: string | null; target_schema: string | null; target_columns: string[]; expression: string | null
  options: string[]; source: Source
}
export type Index = { id: string; name: string; unique: boolean | null; terms: string[]; columns: string[]; include: string[]; method: string | null; predicate: string | null; options: string[]; source: Source }
export type Table = {
  id: string; schema_name: string; name: string; model: string | null; properties: string[]; columns: Record<string, Column>
  constraints: Record<string, Constraint>; indexes: Record<string, Index>
  orm_relationships: { id: string; name: string; model: string; target_id: string | null; source: Source }[]; source: Source
}
export type Diagnostic = { code: string; level: 'error' | 'warning' | 'info'; message: string; source: Source }
export type SnapshotSummary = {
  id: string; repository_id: string; repository_name: string; label: string; created_at: string
  table_count: number; diagnostic_count: number; engine_version: string; dialect: 'postgres'
}
export type Snapshot = SnapshotSummary & { document: {
  tables: Record<string, Table>; namespaces: Record<string, { id: string; name: string; source: Source }>; diagnostics: Diagnostic[]
} }
export type Relationship = { id: string; source: string; target: string; label: string; kind: 'foreign_key' | 'orm' }
export type Graph = { relationships: Relationship[]; cycles: string[][]; issues: { message: string; source: Source }[] }
export type Traversal = { parents: string[]; children: string[]; ancestors: string[]; descendants: string[]; path: string[] | null }
export type Finding = {
  id: string; change: 'added' | 'removed' | 'modified'; object_type: string; name: string; table_id: string | null
  description: string; previous: Record<string, unknown> | null; current: Record<string, unknown> | null; sources: Source[]
}
type Comparison = { findings: Finding[]; total: number; next_offset: number | null }
type SnapshotPage = { items: SnapshotSummary[]; next_offset: number | null }
type Extraction = { snapshot: Snapshot; reused: boolean }

async function request<T>(path: string, signal?: AbortSignal, payload?: unknown): Promise<T> {
  const timeout = AbortSignal.timeout(85_000)
  const response = await fetch(`/api/v1/schema${path}`, {
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    cache: 'no-store',
    credentials: 'same-origin',
    ...(payload === undefined ? {} : {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
    }),
  })
  const data = await response.json().catch(() => null)
  if (!response.ok || !data) {
    const message = typeof data?.detail?.message === 'string'
      ? data.detail.message : 'SchemaPilot could not complete this request. Try again.'
    throw new Error(message)
  }
  return data
}

export const schemaApi = {
  extract: (repo: string, label: string, files: string[]) => request<Extraction>(
    `/repositories/${repo}/extract`, undefined, { label, file_ids: files, dialect: 'postgres' },
  ),
  snapshot: (id: string, signal?: AbortSignal) => request<Snapshot>(`/snapshots/${id}`, signal),
  history: (offset: number, signal?: AbortSignal) => request<SnapshotPage>(`/snapshots?offset=${offset}`, signal),
  graph: (id: string, signal?: AbortSignal) => request<Graph>(`/snapshots/${id}/graph`, signal),
  traversal: (id: string, origin: string, destination: string, signal: AbortSignal) => request<Traversal>(
    `/snapshots/${id}/traversal?origin=${origin}${destination ? `&destination=${destination}` : ''}`, signal,
  ),
  compare: (before: string, after: string, offset: number, signal?: AbortSignal) => request<Comparison>(
    `/comparisons?offset=${offset}`, signal, { before, after },
  ),
}

export function schemaError(error: unknown) {
  return error instanceof Error && !(error instanceof TypeError || error instanceof DOMException)
    ? error.message : 'The schema service could not be reached. Try again.'
}

export function sourceLabel(source: Source) {
  return `${source.path} · line ${source.line}${source.statement === null ? '' : ` · statement ${source.statement}`}`
}

export function tableLabel(table: Table) {
  return `${table.schema_name}.${table.name}`
}
