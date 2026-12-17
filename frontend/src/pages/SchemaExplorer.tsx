import { ArrowLeft, ArrowDown, ArrowUp, Database, GitCompareArrows, Network } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { Brand } from '../components/Brand'
import { ThemeButton } from '../components/Theme'
import { SchemaComparison } from '../features/schema/SchemaComparison'
import { SchemaGraph } from '../features/schema/SchemaGraph'
import { repositoryApi, type SourceFile } from '../services/repositories'
import { schemaApi, schemaError, sourceLabel, tableLabel, type Graph, type Snapshot, type SnapshotSummary } from '../services/schema'

function Explorer({ repositoryId, initialSnapshot, initialTable, initialBefore, comparison, autoRun }: {
  repositoryId: string; initialSnapshot: string; initialTable: string; initialBefore: string; comparison: boolean; autoRun: boolean
}) {
  const [files, setFiles] = useState<SourceFile[] | null>(null)
  const [repositoryName, setRepositoryName] = useState('')
  const [history, setHistory] = useState<SnapshotSummary[]>([])
  const [offset, setOffset] = useState<number | null>(0)
  const [historyBusy, setHistoryBusy] = useState(false)
  const [sourceError, setSourceError] = useState('')
  const [historyError, setHistoryError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [selectedFiles, setSelectedFiles] = useState<string[]>([])
  const [label, setLabel] = useState('')
  const [working, setWorking] = useState(false)
  const [notice, setNotice] = useState('')
  const [active, setActive] = useState(initialSnapshot)
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null)
  const [graph, setGraph] = useState<Graph | null>(null)
  const [snapshotError, setSnapshotError] = useState('')
  const [view, setView] = useState<'explorer' | 'compare'>(comparison ? 'compare' : 'explorer')
  const [selectedTable, setSelectedTable] = useState(initialTable)
  const [diagnosticsLimit, setDiagnosticsLimit] = useState(20)
  const graphTitle = useRef<HTMLHeadingElement>(null)

  useEffect(() => {
    const control = new AbortController()
    repositoryApi.files(repositoryId, control.signal).then((data) => {
      if (!control.signal.aborted) setFiles(data.filter((file) => file.kind === 'sql' || file.kind === 'sqlalchemy'))
    }).catch((error) => { if (!control.signal.aborted) setSourceError(schemaError(error)) })
    repositoryApi.list(control.signal).then((data) => {
      if (!control.signal.aborted) setRepositoryName(data.find((repository) => repository.id === repositoryId)?.name ?? '')
    }).catch(() => {})
    return () => control.abort()
  }, [repositoryId, attempt])

  useEffect(() => {
    const control = new AbortController()
    schemaApi.history(0, control.signal).then(async (result) => {
      const linked = await Promise.all([...new Set([initialBefore, initialSnapshot].filter(Boolean))]
        .filter((id) => !result.items.some((item) => item.id === id))
        .map((id) => schemaApi.snapshot(id, control.signal).catch(() => null)))
      if (!control.signal.aborted) {
        setHistory([...new Map([...result.items, ...linked.filter((item) => item !== null)].map((item) => [item.id, item])).values()])
        setOffset(result.next_offset)
      }
    }).catch((error) => { if (!control.signal.aborted) setHistoryError(schemaError(error)) })
    return () => control.abort()
  }, [attempt, initialBefore, initialSnapshot])

  useEffect(() => {
    if (!active || view !== 'explorer' || (snapshot?.id === active && graph)) return
    const control = new AbortController()
    Promise.all([schemaApi.snapshot(active, control.signal), schemaApi.graph(active, control.signal)]).then(([result, dependencies]) => {
      if (!control.signal.aborted) {
        setSnapshot(result)
        setGraph(dependencies)
      }
    }).catch((error) => { if (!control.signal.aborted) setSnapshotError(schemaError(error)) })
    return () => control.abort()
  }, [active, attempt, view, snapshot?.id, graph])

  async function loadMore() {
    if (offset === null || historyBusy) return
    setHistoryBusy(true)
    setHistoryError('')
    try {
      const page = await schemaApi.history(offset)
      setHistory((current) => [...current, ...page.items.filter((item) => !current.some((existing) => existing.id === item.id))])
      setOffset(page.next_offset)
    } catch (error) {
      setHistoryError(schemaError(error))
    } finally {
      setHistoryBusy(false)
    }
  }

  function selectSnapshot(id: string, table = '') {
    if (id !== active) {
      setGraph(null)
      setSnapshot(null)
    }
    setActive(id)
    setSelectedTable(table)
    setSnapshotError('')
    setDiagnosticsLimit(20)
    setView('explorer')
  }

  async function extract(event: FormEvent) {
    event.preventDefault()
    if (working || !label.trim() || !selectedFiles.length) return
    setWorking(true)
    setSourceError('')
    setNotice('')
    try {
      const result = await schemaApi.extract(repositoryId, label.trim(), selectedFiles)
      setHistory((current) => current.some((item) => item.id === result.snapshot.id) ? current : [result.snapshot, ...current])
      selectSnapshot(result.snapshot.id)
      setNotice(result.reused ? `Opened cached snapshot “${result.snapshot.label}”.` : `Saved snapshot “${result.snapshot.label}”.`)
    } catch (error) {
      setSourceError(schemaError(error))
    } finally {
      setWorking(false)
    }
  }

  function changeOrder(index: number, step: number) {
    setSelectedFiles((current) => {
      const next = [...current]
      const target = index + step
      if (target >= 0 && target < next.length) [next[target], next[index]] = [next[index], next[target]]
      return next
    })
  }

  const displayed = snapshot?.id === active ? snapshot : null
  const graphReady = displayed && graph
  const diagnostics = displayed?.document.diagnostics ?? []

  return (
    <>
      <header className="site-header"><div className="site-width auth-header">
        <Brand />
        <div className="header-actions">
          <Link to="/workspace#repositories" className="home-link"><ArrowLeft size={15} aria-hidden="true" /> Workspace</Link>
          <ThemeButton />
        </div>
      </div></header>
      <main id="main-content" tabIndex={-1} className="site-width schema-workspace">
        <div className="workspace-heading">
          <p className="section-kicker"><Database size={15} aria-hidden="true" /> PostgreSQL</p>
          <h1>Schema explorer</h1>
          {repositoryName && <p>{repositoryName}</p>}
        </div>
        <div className="schema-setup">
          <section className="workspace-panel schema-panel">
            <h2>Extract a snapshot</h2>
            <p>Choose SQL or SQLAlchemy files. The order below determines when each file is read.</p>
            {!files && !sourceError && <p role="status">Loading source files…</p>}
            {files?.length === 0 && <p className="schema-empty">This import contains no supported schema sources.</p>}
            {files && files.length > 0 && <form aria-label="Extract a snapshot" onSubmit={(event) => { void extract(event) }}>
              <label>Snapshot label<input value={label} onChange={(event) => setLabel(event.currentTarget.value)}
                placeholder="Example: Before the billing change" maxLength={100} required /></label>
              <fieldset className="schema-files">
                <legend>Source files</legend>
                {files.map((file) => <label key={file.id}>
                  <input type="checkbox" checked={selectedFiles.includes(file.id)}
                    disabled={working || (selectedFiles.length >= 24 && !selectedFiles.includes(file.id))}
                    onChange={(event) => {
                      const checked = event.currentTarget.checked
                      setSelectedFiles((current) => checked ? [...current, file.id] : current.filter((id) => id !== file.id))
                    }} />
                  <span>{file.path}</span>
                </label>)}
              </fieldset>
              {selectedFiles.length > 1 && <ol className="schema-ordered" aria-label="Extraction order">
                {selectedFiles.map((id, index) => <li key={id}>
                  <span>{index + 1}. {files.find((file) => file.id === id)?.path}</span>
                  <button className="button button-outline button-small" type="button" aria-label={`Move source ${index + 1} up`}
                    disabled={index === 0 || working} onClick={() => changeOrder(index, -1)}><ArrowUp size={14} /></button>
                  <button className="button button-outline button-small" type="button" aria-label={`Move source ${index + 1} down`}
                    disabled={index === selectedFiles.length - 1 || working} onClick={() => changeOrder(index, 1)}><ArrowDown size={14} /></button>
                </li>)}
              </ol>}
              <button className="button button-primary" type="submit" disabled={working || !label.trim() || !selectedFiles.length}>
                {working ? 'Extracting…' : 'Extract snapshot'}
              </button>
            </form>}
            {sourceError && <p className="auth-error" role="alert">{sourceError}</p>}
            {sourceError && !files && <button className="button button-outline button-small" type="button" onClick={() => {
              setSourceError('')
              setAttempt((current) => current + 1)
            }}>Retry source files</button>}
          </section>
          <section className="workspace-panel schema-panel">
            <h2>Snapshot history</h2>
            <p>Select a snapshot from this or another imported repository.</p>
            {!history.length && <p className="schema-empty">No snapshots loaded.</p>}
            {!!history.length && <label>Snapshot<select value={active} onChange={(event) => selectSnapshot(event.currentTarget.value)}>
              <option value="">Choose a snapshot</option>
              {history.map((item) => <option key={item.id} value={item.id}>{item.repository_name} · {item.label}</option>)}
            </select></label>}
            {history.length > 0 && offset !== null && <button type="button" className="button button-outline button-small"
              disabled={historyBusy} onClick={() => { void loadMore() }}>{historyBusy ? 'Loading…' : 'Load more snapshots'}</button>}
            {historyError && <p className="auth-error" role="alert">{historyError}</p>}
            {historyError && !history.length && <button className="button button-outline button-small" type="button" onClick={() => {
              setHistoryError('')
              setAttempt((current) => current + 1)
            }}>Retry snapshots</button>}
          </section>
        </div>
        {notice && <p role="status" className="auth-notice">{notice}</p>}
        <div className="schema-tabs" aria-label="Schema views">
          <button className={`button ${view === 'explorer' ? 'button-primary' : 'button-outline'}`} aria-pressed={view === 'explorer'}
            type="button" onClick={() => setView('explorer')}><Network size={17} aria-hidden="true" /> Explorer</button>
          <button className={`button ${view === 'compare' ? 'button-primary' : 'button-outline'}`} aria-pressed={view === 'compare'}
            type="button" onClick={() => setView('compare')}><GitCompareArrows size={17} aria-hidden="true" /> Comparison</button>
        </div>
        {view === 'compare' ? <SchemaComparison autoRun={autoRun} history={history} more={offset !== null && history.length > 0 && !historyBusy}
          loadMore={() => { void loadMore() }} active={active} initialBefore={initialBefore} inspect={(id, table) => {
            selectSnapshot(id, table)
            requestAnimationFrame(() => graphTitle.current?.focus())
          }} /> : (
          <section className="workspace-panel schema-panel" aria-labelledby="dependency-title">
            <h2 id="dependency-title" tabIndex={-1} ref={graphTitle}>Dependency graph</h2>
            {!active && <p className="schema-empty">Extract or select a snapshot to explore its tables and relationships.</p>}
            {!!active && !graphReady && !snapshotError && <p role="status">Loading snapshot and relationships…</p>}
            {snapshotError && <><p className="auth-error" role="alert">{snapshotError}</p>
              <button className="button button-outline button-small" type="button" onClick={() => {
                setSnapshotError('')
                setAttempt((value) => value + 1)
              }}>Retry snapshot</button></>}
            {graphReady && <><p>{displayed.label} · {displayed.table_count} tables · {displayed.diagnostic_count} extraction diagnostics</p>
              <SchemaGraph key={displayed.id} snapshot={displayed} graph={graphReady} selected={selectedTable} onSelect={setSelectedTable} />
              {graphReady.cycles.length > 0 && <details className="schema-notes">
                <summary>{graphReady.cycles.length} foreign-key cycle groups</summary>
                <ul>{graphReady.cycles.map((cycle) => <li key={cycle.join('|')}>
                  {cycle.map((id) => tableLabel(displayed.document.tables[id])).join(', ')}
                </li>)}</ul>
              </details>}
              {graphReady.issues.length > 0 && <details className="schema-notes">
                <summary>{graphReady.issues.length} dependency validation findings</summary>
                <ul>{graphReady.issues.map((issue, index) => <li key={index}>{issue.message}
                  <small className="schema-source">{sourceLabel(issue.source)}</small></li>)}</ul>
              </details>}
              {diagnostics.length > 0 && <details className="schema-notes">
                <summary>Parsing diagnostics ({diagnostics.length})</summary>
                <p>Unsupported or unresolved definitions can make this snapshot partial.</p>
                <ul>{diagnostics.slice(0, diagnosticsLimit).map((item, index) => <li key={index}>
                  <strong>{item.level}</strong> · {item.message}
                  <small className="schema-source">{sourceLabel(item.source)}</small>
                </li>)}</ul>
                {diagnostics.length > diagnosticsLimit && <button className="button button-outline button-small" type="button"
                  onClick={() => setDiagnosticsLimit((value) => value + 20)}>Load more diagnostics</button>}
              </details>}
            </>}
          </section>
        )}
      </main>
    </>
  )
}

export default function SchemaExplorer() {
  const { repositoryId = '' } = useParams()
  const [query] = useSearchParams()
  const comparison = query.get('view') === 'compare'
  const read = (key: string, pattern: RegExp) => {
    const value = query.get(key)
    return value && pattern.test(value) ? value : ''
  }
  const uuid = /^[0-9a-f-]{36}$/i
  return <Explorer key={repositoryId + query.toString()} repositoryId={repositoryId} comparison={comparison} autoRun={query.get('run') === '1'}
    initialSnapshot={read(comparison ? 'after' : 'snapshot', uuid)}
    initialBefore={comparison ? read('before', uuid) : ''} initialTable={read('table', /^[0-9a-f]{32}$/)} />
}
