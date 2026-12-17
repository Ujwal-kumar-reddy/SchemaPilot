import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { ReportDownloads } from '../../components/ReportDownloads'
import { schemaApi, schemaError, sourceLabel, type Finding, type SnapshotSummary } from '../../services/schema'

export function SchemaComparison({ history, more, loadMore, active, initialBefore = '', autoRun = false, inspect }: {
  history: SnapshotSummary[]; more: boolean; loadMore: () => void; active: string
  initialBefore?: string; autoRun?: boolean; inspect: (snapshot: string, table: string) => void
}) {
  const [before, setBefore] = useState(initialBefore)
  const [after, setAfter] = useState(active)
  const [pair, setPair] = useState<{ before: string; after: string } | null>(
    autoRun && initialBefore && active && initialBefore !== active ? { before: initialBefore, after: active } : null,
  )
  const [findings, setFindings] = useState<Finding[]>([])
  const [total, setTotal] = useState<number | null>(null)
  const [next, setNext] = useState<number | null>(null)
  const [offset, setOffset] = useState(0)
  const [filter, setFilter] = useState('all')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(!!pair)
  const [opened, setOpened] = useState('')
  const heading = useRef<HTMLHeadingElement>(null)

  useEffect(() => { heading.current?.focus() }, [])
  useEffect(() => {
    if (!pair) return
    const controller = new AbortController()
    schemaApi.compare(pair.before, pair.after, offset, controller.signal).then((result) => {
      if (controller.signal.aborted) return
      setFindings((previous) => offset === 0 ? result.findings : [...previous, ...result.findings])
      setTotal(result.total)
      setNext(result.next_offset)
      setLoading(false)
    }).catch((failure) => {
      if (!controller.signal.aborted) {
        setError(schemaError(failure))
        setLoading(false)
      }
    })
    return () => controller.abort()
  }, [pair, offset])

  const options = () => history.map((item) => <option key={item.id} value={item.id}>{item.repository_name} · {item.label}</option>)
  const filtered = findings.filter((item) => filter === 'all' || item.change === filter)
  const diagnosticCount = history.filter((item) => item.id === before || item.id === after)
    .reduce((count, item) => count + item.diagnostic_count, 0)

  return (
    <section className="workspace-panel schema-panel" aria-labelledby="comparison-title">
      <h2 id="comparison-title" ref={heading} tabIndex={-1}>Compare versions</h2>
      <form className="schema-tools" onSubmit={(event) => {
        event.preventDefault()
        setLoading(true)
        setError('')
        setOffset(0)
        setTotal(null)
        setNext(null)
        setFindings([])
        setOpened('')
        setPair({ before, after })
      }}>
        <div className="schema-input"><label htmlFor="schema-before">Before</label>
        <select id="schema-before" value={before} onChange={(event) => setBefore(event.currentTarget.value)}>
          <option value="">Choose a snapshot</option>{options()}
        </select></div>
        <div className="schema-input"><label htmlFor="schema-after">After</label>
        <select id="schema-after" value={after} onChange={(event) => setAfter(event.currentTarget.value)}>
          <option value="">Choose a snapshot</option>{options()}
        </select></div>
        <button className="button button-primary" type="submit" disabled={loading || !before || !after || before === after}>Compare selected versions</button>
      </form>
      {pair && total !== null && <Link className="button button-outline button-small"
        to={`/workspace/risk?${new URLSearchParams({ before: pair.before, after: pair.after })}`}>Analyze migration risk</Link>}
      {pair && total !== null && <ReportDownloads path="schema" name="schema-comparison" params={pair} />}
      {diagnosticCount > 0 && <p>The selected snapshots contain {diagnosticCount} extraction diagnostics. Review them before interpreting changes.</p>}
      {more && <button type="button" className="button button-outline button-small" onClick={loadMore}>Load more snapshots</button>}
      {!!error && <p role="alert" className="auth-error">{error}</p>}
      {loading && <p role="status">Comparing snapshots…</p>}
      {total === 0 && <p role="status" className="schema-empty">No structural changes were detected.</p>}
      {total !== null && total > 0 && (
        <>
          <div className="schema-tools schema-result-controls">
            <p role="status">{total} structural {total === 1 ? 'finding' : 'findings'} · {findings.length} loaded</p>
            <label>Change type<select value={filter} onChange={(event) => setFilter(event.currentTarget.value)}>
              <option value="all">All changes</option><option value="added">Added</option>
              <option value="removed">Removed</option><option value="modified">Modified</option>
            </select></label>
          </div>
          {filtered.length === 0 && <p>No loaded findings match this filter.</p>}
          <ul className="schema-findings">{filtered.map((item) => (
            <li key={item.id}>
              <div className="schema-finding-header">
                <div><strong>{item.name}</strong><p>{item.object_type} · {item.change}</p></div>
                <button className="button button-outline button-small" type="button" aria-expanded={opened === item.id}
                  onClick={() => setOpened((value) => value === item.id ? '' : item.id)}>
                  {opened === item.id ? 'Hide change' : 'Inspect change'}
                </button>
                {item.table_id && pair && <button className="button button-outline button-small" type="button"
                  onClick={() => inspect(item.change === 'removed' ? pair.before : pair.after, item.table_id!)}>
                  View table
                </button>}
              </div>
              {opened === item.id && <div className="schema-finding-body">
                <p>{item.description}</p>
                <div className="schema-definitions">
                  <div><h3>Before</h3><pre>{item.previous ? JSON.stringify(item.previous, null, 2) : '—'}</pre></div>
                  <div><h3>After</h3><pre>{item.current ? JSON.stringify(item.current, null, 2) : '—'}</pre></div>
                </div>
                <h3>Source references</h3>
                <ul>{item.sources.map((source, index) => <li className="schema-source" key={index}>{sourceLabel(source)}</li>)}</ul>
              </div>}
            </li>
          ))}</ul>
          {next !== null && <button className="button button-outline" type="button" disabled={loading} onClick={() => {
            setError('')
            setLoading(true)
            setOffset(next)
          }}>Load more findings</button>}
        </>
      )}
    </section>
  )
}
