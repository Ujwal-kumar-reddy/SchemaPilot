import { useEffect, useState } from 'react'
import { Activity as ActivityIcon, ArrowUpRight, FlaskConical } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { humanize, recordLink, severities, visibleDate, workspaceApi, type Activity, type Analytics, type Demo, type Kind, type Severity } from '../../services/workspace'

const metrics: [Kind, string][] = [
  ['repository', 'Imported repositories'], ['snapshot', 'Saved snapshots'], ['comparison', 'Completed comparisons'],
  ['assessment', 'Risk assessments'], ['migration', 'Migration drafts'], ['validated', 'Validated migrations'],
  ['sandbox', 'Sandbox outcomes'], ['investigation', 'Investigations'],
]

function ActivityList({ items }: { items: Activity[] }) {
  return <ul className="activity-list">
    {items.map((item) => <li key={item.kind + item.id}>
      <Link to={recordLink(item)}>
        <span><strong>{item.title}</strong><small>{humanize(item.kind)}{item.detail && ' · ' + humanize(item.detail)}</small></span>
        <time dateTime={item.created_at}>{visibleDate(item.created_at)}</time>
        <ArrowUpRight size={15} aria-hidden="true" />
      </Link>
    </li>)}
  </ul>
}

export function DemoPanel({ onUpdate }: { onUpdate: () => void }) {
  const [demo, setDemo] = useState<Demo>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function open() {
    setError('')
    setBusy(true)
    try {
      setDemo(await workspaceApi.demo())
      onUpdate()
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'The demo could not be opened.')
    } finally {
      setBusy(false)
    }
  }
  return <section className="workspace-panel analytics-panel demo-panel" id="demo" aria-label="Demo project">
    <div className="risk-section-header"><div><h2>Try the studio bookings demo</h2>
      <p>Fictional PostgreSQL schemas in a separate demo repository.</p></div>
      {!demo && <button type="button" className="button button-outline" onClick={() => { void open() }} disabled={busy}>
        {busy ? 'Preparing snapshots…' : 'Open demo project'}
      </button>}
    </div>
    {error && <p role="alert" className="auth-error">{error}</p>}
    {demo && <ul className="demo-choices">{demo.scenarios.map((item) => <li key={item.snapshot_id}>
      <Link to={'/workspace/schema/' + demo.repository_id + '?' + new URLSearchParams({
        view: 'compare', before: demo.baseline, after: item.snapshot_id, run: '1',
      })}>{item.label} <ArrowUpRight size={14} aria-hidden="true" /></Link>
    </li>)}</ul>}
    {demo && <p>To try rollback, open the booking-note assessment, generate a migration, and review its rollback suggestion.</p>}
  </section>
}

export default function WorkspaceAnalytics({ revision, historyOnly }: { revision: number; historyOnly: boolean }) {
  const navigate = useNavigate()
  const [days, setDays] = useState('0')
  const [repository, setRepository] = useState('')
  const [severity, setSeverity] = useState<Severity | ''>('')
  const [includeDemo, setIncludeDemo] = useState(false)
  const [focus, setFocus] = useState<Kind | ''>('')
  const [data, setData] = useState<Analytics>()
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [attempt, setAttempt] = useState(0)
  const [offset, setOffset] = useState(0)
  const kind = historyOnly ? 'migration' : focus

  useEffect(() => {
    const control = new AbortController()
    const query = new URLSearchParams({ days, include_demo: String(includeDemo), offset: String(offset) })
    if (repository) query.set('repository', repository)
    if (severity) query.set('severity', severity)
    if (kind) query.set('kind', kind)
    setLoading(true)
    setError('')
    workspaceApi.analytics(query, control.signal).then((result) => {
      if (!control.signal.aborted) setData(result)
    }).catch((failure: unknown) => {
      if (!control.signal.aborted) setError(failure instanceof Error ? failure.message : 'Analytics are unavailable.')
    }).finally(() => { if (!control.signal.aborted) setLoading(false) })
    return () => control.abort()
  }, [days, repository, severity, includeDemo, kind, revision, attempt, offset])

  const totalSandbox = Object.values(data?.sandbox ?? {}).reduce((sum, value) => sum + value, 0)
  const maxSeverity = Math.max(1, ...Object.values(data?.severity ?? {}))
  const activeMetric = metrics.find(([value]) => value === kind)?.[1]
  return <>
    <section className="workspace-panel analytics-panel" id="analyses" aria-labelledby="analytics-title">
      <div className="risk-section-header">
        <div><h2 id="analytics-title">Migration activity</h2><p>Your saved workspace records.</p></div>
        <ActivityIcon size={22} aria-hidden="true" />
      </div>
      <div className="analytics-filters">
        <label>Period<select value={days} onChange={(e) => { setDays(e.currentTarget.value); setOffset(0) }}>
          <option value="0">All time</option><option value="7">Last 7 days</option><option value="30">Last 30 days</option><option value="90">Last 90 days</option>
        </select></label>
        <label>Repository<select value={repository} onChange={(e) => { setRepository(e.currentTarget.value); setOffset(0) }}>
          <option value="">All repositories</option>{data?.repositories.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select></label>
        <label>Finding severity<select value={severity} onChange={(e) => { setSeverity(e.currentTarget.value as Severity | ''); setOffset(0) }}>
          <option value="">All severities</option>{severities.map((value) => <option key={value}>{value}</option>)}
        </select></label>
        <label className="analytics-check"><input type="checkbox" checked={includeDemo}
          onChange={(e) => { setIncludeDemo(e.currentTarget.checked); setOffset(0) }} /> Include demo</label>
      </div>
      {loading && <p role="status">Loading workspace analytics…</p>}
      {error && <div><p className="auth-error" role="alert">{error}</p>
        <button className="button button-outline button-small" type="button" onClick={() => setAttempt(attempt + 1)}>Retry analytics</button></div>}
      {data && !loading && !error && <>
        <div className="analytics-metrics" aria-label="Workspace metrics">
          {metrics.map(([key, name]) => <button type="button" key={key} aria-pressed={kind === key}
            onClick={() => {
              if (historyOnly) navigate('#analyses', { replace: true })
              setFocus(kind === key ? '' : key)
              setOffset(0)
              document.getElementById('history')?.scrollIntoView()
            }}><span>{name}</span><strong>{key === 'sandbox' ? totalSandbox : data.counts[key]}</strong></button>)}
        </div>
        <div className="analytics-charts">
          <section aria-label="Findings by severity">
            <h3>Findings by severity</h3>
            <p>Choose a bar to filter assessments and related records.</p>
            {severities.map((value) => <button className="analytics-bar" data-level={value} key={value} type="button"
              aria-pressed={severity === value} onClick={() => { setSeverity(severity === value ? '' : value); setOffset(0) }}>
              <span>{value}</span><span aria-hidden="true"><i style={{ width: (data.severity[value] / maxSeverity * 100) + '%' }} /></span>
              <strong>{data.severity[value]}</strong>
            </button>)}
          </section>
          <section aria-label="Sandbox outcomes">
            <h3><FlaskConical size={15} aria-hidden="true" /> Sandbox outcomes</h3>
            <p>Latest recorded run for each current draft version.</p>
            <dl className="sandbox-tally">{Object.entries(data.sandbox).map(([status, value]) =>
              <div key={status}><dt>{humanize(status)}</dt><dd>{value}</dd></div>)}</dl>
          </section>
        </div>
      </>}
    </section>
    <section id="history" className="workspace-panel analytics-panel" aria-labelledby="activity-title" aria-busy={loading}>
      <div className="risk-section-header"><h2 id="activity-title">{activeMetric || 'Recent activity'}</h2>
        {!!kind && !historyOnly && <button type="button" className="button button-outline button-small"
          onClick={() => { setFocus(''); setOffset(0) }}>Show all activity</button>}</div>
      {data && !loading && !error && (data.activity.length
        ? <ActivityList items={data.activity} />
        : <div className="analytics-empty"><h3>{kind === 'migration' ? 'No migration history yet' : 'No matching activity'}</h3>
          <p>Import a schema, run a comparison, or try the demo to create a record.</p></div>)}
      <div className="risk-actions">
        {offset > 0 && <button type="button" className="button button-outline button-small" disabled={loading}
          onClick={() => setOffset(Math.max(0, offset - 20))}>Previous records</button>}
        {data?.next_offset != null && <button type="button" className="button button-outline button-small" disabled={loading}
          onClick={() => setOffset(data.next_offset ?? 0)}>Next records</button>}
      </div>
    </section>
  </>
}
