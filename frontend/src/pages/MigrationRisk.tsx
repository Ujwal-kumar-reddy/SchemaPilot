import { ArrowLeft, ShieldCheck } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Brand } from '../components/Brand'
import { ReportDownloads } from '../components/ReportDownloads'
import { ThemeButton } from '../components/Theme'
import { AssessmentPanel } from '../features/risk/AssessmentPanel'
import { ExperimentalPrediction } from '../features/risk/ExperimentalPrediction'
import { riskApi, severityLabel, type Analysis, type Overview } from '../services/risk'
import { schemaApi, schemaError, type SnapshotSummary } from '../services/schema'

const uuid = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i
const readId = (value: string | null) => value && uuid.test(value) ? value : ''

export default function MigrationRisk() {
  const [query, setQuery] = useSearchParams()
  const firstBefore = readId(query.get('before'))
  const firstAfter = readId(query.get('after'))
  const analysisId = readId(query.get('analysis'))
  const [before, setBefore] = useState(firstBefore)
  const [after, setAfter] = useState(firstAfter)
  const [snapshots, setSnapshots] = useState<SnapshotSummary[]>([])
  const [saved, setSaved] = useState<Overview[]>([])
  const [snapshotOffset, setSnapshotOffset] = useState<number | null>(0)
  const [savedOffset, setSavedOffset] = useState<number | null>(0)
  const [analysis, setAnalysis] = useState<Analysis | null>(null)
  const [running, setRunning] = useState(false)
  const [loadingSnapshots, setLoadingSnapshots] = useState(true)
  const [loadingHistory, setLoadingHistory] = useState(true)
  const [creationError, setCreationError] = useState('')
  const [snapshotError, setSnapshotError] = useState('')
  const [historyError, setHistoryError] = useState('')
  const [analysisError, setAnalysisError] = useState('')
  const [refreshHistory, setRefreshHistory] = useState(0)

  useEffect(() => {
    const control = new AbortController()
    Promise.all([
      schemaApi.history(0, control.signal),
      Promise.all([...new Set([firstBefore, firstAfter].filter(Boolean))].map((id) =>
        schemaApi.snapshot(id, control.signal).catch(() => null),
      )),
    ]).then(([page, selected]) => {
      if (control.signal.aborted) return
      setSnapshots([...new Map([...page.items, ...selected.filter((item) => item !== null)].map((item) => [item.id, item])).values()])
      setSnapshotOffset(page.next_offset)
    }).catch((failure) => { if (!control.signal.aborted) setSnapshotError(schemaError(failure)) })
      .finally(() => { if (!control.signal.aborted) setLoadingSnapshots(false) })
    return () => control.abort()
  }, [firstBefore, firstAfter])

  useEffect(() => {
    const control = new AbortController()
    riskApi.history(control.signal).then((page) => {
      if (control.signal.aborted) return
      setSaved(page.items)
      setSavedOffset(page.next_offset)
    }).catch((failure) => { if (!control.signal.aborted) setHistoryError(schemaError(failure)) })
      .finally(() => { if (!control.signal.aborted) setLoadingHistory(false) })
    return () => control.abort()
  }, [refreshHistory])

  useEffect(() => {
    if (!analysisId) return
    const control = new AbortController()
    riskApi.get(analysisId, control.signal).then((result) => {
      if (!control.signal.aborted) { setAnalysis(result); setAnalysisError('') }
    }).catch((failure) => { if (!control.signal.aborted) setAnalysisError(schemaError(failure)) })
    return () => control.abort()
  }, [analysisId])

  async function run(event: FormEvent) {
    event.preventDefault()
    if (running || !before || !after || before === after) return
    setRunning(true)
    setCreationError('')
    try {
      const result = await riskApi.run(before, after)
      setAnalysisError('')
      setAnalysis(result)
      setQuery({ analysis: result.id })
      setRefreshHistory((value) => value + 1)
    } catch (failure) {
      setCreationError(schemaError(failure))
    } finally {
      setRunning(false)
    }
  }

  async function moreSnapshots() {
    if (snapshotOffset === null || loadingSnapshots) return
    setLoadingSnapshots(true)
    setSnapshotError('')
    try {
      const page = await schemaApi.history(snapshotOffset)
      setSnapshots((current) => [...new Map([...current, ...page.items].map((item) => [item.id, item])).values()])
      setSnapshotOffset(page.next_offset)
    } catch (failure) { setSnapshotError(schemaError(failure)) }
    finally { setLoadingSnapshots(false) }
  }

  async function moreSaved() {
    if (savedOffset === null || loadingHistory) return
    setLoadingHistory(true)
    setHistoryError('')
    try {
      const page = await riskApi.history(undefined, savedOffset)
      setSaved((current) => [...new Map([...current, ...page.items].map((item) => [item.id, item])).values()])
      setSavedOffset(page.next_offset)
    } catch (failure) { setHistoryError(schemaError(failure)) }
    finally { setLoadingHistory(false) }
  }

  const options = () => snapshots.map((snapshot) => <option key={snapshot.id} value={snapshot.id}>{snapshot.repository_name} · {snapshot.label}</option>)
  const shown = analysis?.id === analysisId ? analysis : null
  return (
    <>
      <header className="site-header"><div className="site-width auth-header">
        <Brand />
        <div className="header-actions"><Link to="/workspace#risk" className="home-link"><ArrowLeft size={15} aria-hidden="true" /> Workspace</Link><ThemeButton /></div>
      </div></header>
      <main id="main-content" tabIndex={-1} className="site-width schema-workspace risk-workspace">
        <div className="workspace-heading">
          <p className="section-kicker"><ShieldCheck size={15} aria-hidden="true" /> Migration review</p>
          <h1>Migration Risk Analysis</h1>
          <p>Review deterministic findings from two PostgreSQL snapshots and the dependencies observed in their source files.</p>
          <Link className="button button-outline button-small" to="/workspace/models">Model evaluation</Link>
        </div>
        <div className="schema-setup">
          <section className="workspace-panel schema-panel">
            <h2>Run an assessment</h2>
            <p>Choose the baseline and proposed versions.</p>
            {snapshots.length < 2 && !loadingSnapshots && <p className="schema-empty">Create two snapshots in the schema explorer to run an assessment.</p>}
            {loadingSnapshots && <p role="status">Loading snapshots…</p>}
            <form aria-label="Run migration risk analysis" onSubmit={(event) => { void run(event) }}>
              <div className="schema-input"><label htmlFor="risk-before">Before snapshot</label>
                <select id="risk-before" value={before} onChange={(event) => setBefore(event.currentTarget.value)}>
                  <option value="">Choose the baseline</option>{options()}
                </select></div>
              <div className="schema-input"><label htmlFor="risk-after">After snapshot</label>
                <select id="risk-after" value={after} onChange={(event) => setAfter(event.currentTarget.value)}>
                  <option value="">Choose the proposed version</option>{options()}
                </select></div>
              <button type="submit" className="button button-primary" disabled={running || !before || !after || before === after}>
                {running ? 'Analyzing…' : 'Run risk analysis'}
              </button>
            </form>
            {snapshotOffset !== null && <button type="button" className="button button-outline button-small" disabled={loadingSnapshots}
              onClick={() => { void moreSnapshots() }}>Load snapshots</button>}
            {snapshotError && <p className="auth-error" role="alert">{snapshotError}</p>}
            {creationError && <p className="auth-error" role="alert">{creationError}</p>}
          </section>
          <section className="workspace-panel schema-panel">
            <h2>Saved assessments</h2>
            {!saved.length && !loadingHistory && <p className="schema-empty">No saved assessments yet.</p>}
            {loadingHistory && <p role="status">Loading assessments…</p>}
            {!!saved.length && <ul className="risk-history">{saved.map((item) => (
              <li key={item.id}><Link to={`/workspace/risk?analysis=${item.id}`} aria-current={item.id === analysisId ? 'page' : undefined}>
                <span>{item.before.label} → {item.after.label}</span><small>{severityLabel(item.assessment)} · {item.total_findings} findings</small>
              </Link></li>
            ))}</ul>}
            {savedOffset !== null && <button type="button" className="button button-outline button-small" disabled={loadingHistory}
              onClick={() => { void moreSaved() }}>Load assessments</button>}
            {historyError && <p className="auth-error" role="alert">{historyError}</p>}
          </section>
        </div>
        {analysisId && !shown && !analysisError && <p className="schema-empty" role="status">Loading assessment…</p>}
        {analysisError && <p className="auth-error" role="alert">{analysisError}</p>}
        {shown && <div className="risk-result">
          <div className="risk-actions">
            <Link className="button button-outline button-small" to={`/workspace/schema/${shown.after.repository_id}?${new URLSearchParams({
              view: 'compare', before: shown.before.id, after: shown.after.id, run: '1',
            })}`}>Review schema comparison</Link>
            <Link className="button button-outline button-small investigation-entry" to={`/workspace/investigations/${shown.id}`}>Open AI investigation</Link>
            <Link className="button button-outline button-small" to={`/workspace/migrations/${shown.id}`}>Open migration review</Link>
          </div>
          <ReportDownloads path={`risk/${shown.id}`} name="migration-risk" />
          <AssessmentPanel key={shown.id} analysis={shown} />
          <ExperimentalPrediction key={shown.id} analysisId={shown.id} />
        </div>}
      </main>
    </>
  )
}
