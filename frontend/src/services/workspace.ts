export const severities = ['critical', 'high', 'medium', 'low', 'informational'] as const
export type Severity = typeof severities[number]
export type Kind = 'repository' | 'snapshot' | 'comparison' | 'assessment' | 'migration' | 'validated' | 'sandbox' | 'investigation'
export type Activity = {
  id: string; kind: Kind; title: string; detail: string; created_at: string
  repository_id: string; before_id: string; after_id: string; analysis_id: string
}
export type Analytics = {
  repositories: { id: string; name: string; source: string }[]
  counts: Record<Exclude<Kind, 'sandbox'>, number>
  severity: Record<Severity, number>; sandbox: Record<string, number>; activity: Activity[]; next_offset: number | null
}
export type Demo = { repository_id: string; baseline: string; scenarios: { label: string; snapshot_id: string }[] }

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const timeout = AbortSignal.timeout(20_000)
  const response = await fetch('/api/v1' + path, {
    cache: 'no-store', credentials: 'same-origin', ...options,
    signal: options.signal ? AbortSignal.any([options.signal, timeout]) : timeout,
  })
  const body = await response.json().catch(() => null)
  if (!response.ok || !body) throw new Error(body?.detail?.message || 'The workspace request failed. Try again.')
  return body
}

export const workspaceApi = {
  analytics: async (query: URLSearchParams, signal: AbortSignal) => {
    const data = await request<Analytics>('/workspace/analytics?' + query, { signal })
    if (!Array.isArray(data.repositories) || !Array.isArray(data.activity) || !data.counts || !data.severity || !data.sandbox) {
      throw new Error('The analytics response was incomplete.')
    }
    return data
  },
  demo: () => request<Demo>('/workspace/demo', { method: 'POST' }),
  research: <T,>(signal: AbortSignal) => request<T>('/workspace/research', { signal }),
}

export const humanize = (value: string) => value.replaceAll('_', ' ')
export const visibleDate = (value: string) => new Date(value).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })

export function recordLink(item: Activity) {
  switch (item.kind) {
    case 'repository': return '/workspace/schema/' + item.repository_id
    case 'snapshot': return '/workspace/schema/' + item.repository_id + '?snapshot=' + item.id
    case 'comparison': return '/workspace/schema/' + item.repository_id + '?'
      + new URLSearchParams({ view: 'compare', before: item.before_id, after: item.after_id, run: '1' })
    case 'assessment': return '/workspace/risk?analysis=' + item.analysis_id
    case 'migration': return '/workspace/migrations/' + item.analysis_id + '?draft=' + item.id
    case 'investigation': return '/workspace/investigations/' + item.analysis_id + '?report=' + item.id
    default: return '/workspace'
  }
}
