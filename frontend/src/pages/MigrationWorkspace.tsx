import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, Download, FlaskConical } from 'lucide-react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { Brand } from '../components/Brand'
import { ThemeButton } from '../components/Theme'
import { ReportDownloads } from '../components/ReportDownloads'
import { SqlDiff, SqlEditor } from '../features/migration/SqlEditor'
import { migrationApi, type Check, type Diagnostic, type Draft, type Summary } from '../services/migration'

const views = ['Editor', 'SQL comparison', 'Schemas and risks', 'Validation', 'Review'] as const
type View = typeof views[number]
const label = (value: string) => value.replaceAll('_', ' ')
const timestamp = (value: string) => new Date(value).toLocaleString()

function SqlBlock({ title, sql }: { title: string; sql: string | null }) {
  return <div className="migration-sql-block"><h3>{title}</h3>
    {sql ? <pre className="migration-code">{sql}</pre> : <p>No supported SQL is available.</p>}
  </div>
}

function Diagnostics({ rows }: { rows: Diagnostic[] }) {
  if (!rows.length) return <p>No findings in this run.</p>
  return <ul className="migration-results">{rows.map((row, index) => <li key={index}>
    <strong>{row.rule_id} · {row.severity}</strong>{row.object_name && <span> · {row.object_name}</span>}
    <p>{row.evidence}</p><p>{row.recommendation}</p>
    {row.statement && <code>{row.statement}</code>}
  </li>)}</ul>
}

function Checks({ rows }: { rows: Check[] }) {
  return rows.length ? <ul className="migration-results">{rows.map((row) => <li key={row.id}>
    <strong>{row.object_name}</strong><span className="migration-result-state">{label(row.result)}</span>
    <p>{row.expectation}</p>
  </li>)}</ul> : <p>Load the checks for this version to inspect its test plan.</p>
}

function Workspace({ analysis, initialDraft }: { analysis: string; initialDraft: string | null }) {
  const [available, setAvailable] = useState<Summary[]>([])
  const [draft, setDraft] = useState<Draft | null>(null)
  const [forward, setForward] = useState('')
  const [rollback, setRollback] = useState('')
  const [rollbackReviewed, setRollbackReviewed] = useState(false)
  const [view, setView] = useState<View>('Editor')
  const [sandboxApproved, setSandboxApproved] = useState(false)
  const [testRollback, setTestRollback] = useState(false)
  const [checks, setChecks] = useState<Check[]>([])
  const [busy, setBusy] = useState('Loading drafts…')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const lifecycle = useRef<AbortController | null>(null)

  function show(data: Draft) {
    setDraft(data)
    setAvailable((current) => [data, ...current.filter((item) => item.id !== data.id)])
    setForward(data.version.sql)
    setRollback(data.version.reviewed_rollback ?? '')
    setRollbackReviewed(!!data.version.reviewed_rollback)
    setSandboxApproved(false)
    setTestRollback(false)
    setChecks(data.version.sandbox?.tests ?? data.version.validation?.tests ?? [])
  }

  useEffect(() => {
    const control = new AbortController()
    lifecycle.current = control
    migrationApi.list(analysis, control.signal).then(async (list) => {
      if (control.signal.aborted) return
      setAvailable(list)
      if (list.length) {
        const preferred = list.find((item) => item.id === initialDraft) ?? list[0]
        const first = await migrationApi.get(preferred.id, control.signal)
        if (!control.signal.aborted) show(first)
      }
    }).catch((failure: unknown) => {
      if (!control.signal.aborted) setError(failure instanceof Error ? failure.message : 'The migration drafts could not be loaded.')
    }).finally(() => { if (!control.signal.aborted) setBusy('') })
    return () => control.abort()
  }, [analysis, initialDraft])

  async function action(message: string, run: (signal: AbortSignal) => Promise<void>) {
    const signal = lifecycle.current?.signal
    if (busy || !signal) return
    setBusy(message)
    setError('')
    setNotice('')
    try { await run(signal) }
    catch (failure: unknown) { if (!signal.aborted) setError(failure instanceof Error ? failure.message : 'The action could not be completed.') }
    finally { if (!signal.aborted) setBusy('') }
  }

  const current = draft?.version.version === draft?.current_version
  const dirty = !!draft && (forward !== draft.version.sql || rollback !== (draft.version.reviewed_rollback ?? ''))
  const finalized = draft?.status === 'approved' || draft?.status === 'exported' || draft?.status === 'rejected'
  const locked = !!busy || !current || dirty
  const readOnly = !current
  const validation = dirty ? null : draft?.version.validation
  const sandbox = dirty ? null : draft?.version.sandbox
  const selectedStatus = draft?.version.status
  const reviewStatus = dirty ? 'Unsaved edits' : selectedStatus ? label(selectedStatus) : 'No draft'

  async function download(direction: 'forward' | 'rollback') {
    if (!draft) return
    await action('Exporting reviewed SQL…', async (signal) => {
      const blob = await migrationApi.export(draft.id, draft.version.version, direction, signal)
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = `migration-${draft.version.version}-${direction}.sql`
      anchor.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
      show(await migrationApi.get(draft.id, signal))
      setNotice('Approved SQL exported.')
    })
  }

  return <>
    <section className="workspace-panel schema-panel migration-toolbar" aria-label="Draft history">
      <div className="risk-section-header">
        <h2>Migration drafts</h2>
        <button type="button" className="button button-primary button-small" disabled={!!busy || dirty}
          onClick={() => { void action('Generating SQL…', async (signal) => show(await migrationApi.create(analysis, signal))) }}>
          Generate draft
        </button>
      </div>
      {!available.length && !busy && <p>No saved draft for this assessment.</p>}
      {draft && <div className="migration-controls">
        <label>Saved draft<select value={draft.id} disabled={!!busy || dirty}
          onChange={(event) => { const id = event.currentTarget.value; void action('Loading draft…', async (signal) => show(await migrationApi.get(id, signal))) }}>
          {available.map((item) => <option key={item.id} value={item.id}>{timestamp(item.created_at)} · {label(item.status)}</option>)}
        </select></label>
        <label>Version<select value={draft.version.version} disabled={!!busy || dirty}
          onChange={(event) => { const version = Number(event.currentTarget.value); void action('Loading version…', async (signal) => show(await migrationApi.get(draft.id, signal, version))) }}>
          {draft.versions.map((version) => <option key={version} value={version}>Version {version}{version === draft.current_version ? ' · current' : ''}</option>)}
        </select></label>
        <span className="migration-status">Status · {reviewStatus}</span>
      </div>}
      {busy && <p role="status">{busy}</p>}
      {notice && <p role="status">{notice}</p>}
      {error && <p className="auth-error" role="alert">{error}</p>}
    </section>
    <nav className="review-steps" aria-label="Migration review workflow">
      <ol>
        <li><Link to={`/workspace/risk?analysis=${analysis}`}>Comparison & risk</Link><small>Saved assessment</small></li>
        <li><Link to={`/workspace/investigations/${analysis}`}>AI investigation</Link><small>Optional · consent required</small></li>
        <li><button type="button" onClick={() => setView('Editor')} aria-current={view === 'Editor' ? 'step' : undefined}>Draft</button>
          <small>{dirty ? 'Unsaved edits' : draft ? `Version ${draft.version.version}` : 'Generate a draft'}</small></li>
        <li><button type="button" onClick={() => setView('Validation')} aria-current={view === 'Validation' ? 'step' : undefined}>Validation & sandbox</button>
          <small>{validation ? `Static ${validation.status}` : 'Static not run'} · {sandbox ? `Sandbox ${label(sandbox.status)}` : 'Sandbox not run'}</small></li>
        <li><button type="button" onClick={() => setView('Review')} aria-current={view === 'Review' ? 'step' : undefined}>Approval & export</button>
          <small>{dirty ? 'Save and revalidate' : selectedStatus === 'exported' ? 'Exported' : selectedStatus === 'approved' ? 'Approved' : 'Approval required'}</small></li>
      </ol>
    </nav>
    {draft && <div className="risk-result">
      {dirty && <p className="migration-pending" role="status">Unsaved SQL has no validation or approval. Save it as a new version before reviewing it.</p>}
      {!!draft.generation_notes.length && <section className="workspace-panel schema-panel" aria-label="Generation limitations">
        <h2>Generation limitations</h2><ul className="migration-results">{draft.generation_notes.map((item) => <li key={item}>{item}</li>)}</ul>
      </section>}
      {!current && <p role="status">Viewing a historical version. The current version is version {draft.current_version}.</p>}
      <nav className="migration-nav" aria-label="Migration workspace sections">
        {views.map((item) => <button key={item} type="button" className={`button button-small ${view === item ? 'button-primary' : 'button-outline'}`}
          aria-pressed={view === item} onClick={() => setView(item)}>{item}</button>)}
      </nav>
      {view === 'Editor' && <section className="workspace-panel schema-panel migration-panel">
        <h2>Migration SQL editor</h2>
        {readOnly ? <SqlBlock title="Saved forward SQL" sql={forward} /> : <>
          <SqlEditor label="Forward SQL" value={forward} onChange={setForward} />
          <details className="schema-notes"><summary>Rollback review</summary>
            <SqlBlock title="Generated rollback suggestion" sql={draft.generated_rollback} />
            {!!draft.rollback_limitations.length && <ul className="migration-results">{draft.rollback_limitations.map((item, index) => <li key={index}>{item}</li>)}</ul>}
            {draft.generated_rollback && <button className="button button-outline button-small" type="button" disabled={!!busy}
              onClick={() => { setRollback(draft.generated_rollback ?? ''); setRollbackReviewed(false) }}>Copy suggestion into rollback editor</button>}
            <h3>Human-reviewed rollback SQL</h3>
            <SqlEditor label="Rollback SQL" value={rollback} onChange={(sql) => { setRollback(sql); setRollbackReviewed(false) }} />
            <label className="migration-check"><input type="checkbox" checked={rollbackReviewed} disabled={!rollback.trim() || !!busy}
              onChange={(event) => setRollbackReviewed(event.target.checked)} />I reviewed this rollback SQL.</label>
          </details>
          <div className="migration-controls">
            <button type="button" className="button button-primary button-small" disabled={!!busy || !dirty || (!!rollback.trim() && !rollbackReviewed)}
              onClick={() => { void action('Saving draft version…', async (signal) => {
                show(await migrationApi.save(draft.id, draft.version.version, forward, rollback.trim() ? rollback : '', rollbackReviewed, signal))
                setNotice('Draft version saved.')
              }) }}>Save draft version</button>
            {dirty && <button type="button" className="button button-outline button-small" disabled={!!busy}
              onClick={() => show(draft)}>Discard unsaved edits</button>}
          </div>
        </>}
      </section>}
      {view === 'SQL comparison' && <section className="workspace-panel schema-panel migration-panel">
        <h2>Generated versus edited SQL</h2><SqlDiff original={draft.generated_sql} edited={forward} />
      </section>}
      {view === 'Schemas and risks' && <>
        <section className="workspace-panel schema-panel migration-panel">
          <h2>Original and target schemas</h2><div className="migration-split">
            <SqlBlock title="Original schema" sql={draft.baseline_sql} /><SqlBlock title="Target schema" sql={draft.target_sql} />
          </div>
        </section>
        <section className="workspace-panel schema-panel migration-panel">
          <h2>Changed objects and deterministic findings</h2>
          <ul className="migration-results">{draft.changes.map((item) => <li key={item.id}>{item.name} · {item.change} {item.object_type}</li>)}</ul>
          <ul className="migration-results">{draft.risks.map((risk) => <li key={risk.id}>
            <strong>{risk.rule_name} · {risk.severity}</strong><p>{risk.subject.name} · {risk.mitigation}</p>
            {risk.evidence.paths.slice(0, 4).map((path, index) => <p key={index}>{path.tables.map((table) => table.name).join(' → ')}</p>)}
          </li>)}</ul>
        </section>
      </>}
      {view === 'Validation' && <>
        <section className="workspace-panel schema-panel migration-panel">
          <div className="risk-section-header"><h2>Deterministic validation</h2>
            <button type="button" className="button button-primary button-small" disabled={locked || finalized}
              onClick={() => { void action('Validating the SQL without execution…', async (signal) => {
                await migrationApi.validate(draft.id, draft.version.version, signal)
                show(await migrationApi.get(draft.id, signal))
              }) }}>Validate SQL</button></div>
          {validation ? <><p>Static result · {validation.status} · Parser · {label(validation.syntax)} · {validation.statements} statements</p>
            <Diagnostics rows={validation.findings} /><details className="schema-notes">
              <summary>SQL accepted for sandbox and export</summary>
              <SqlBlock title="Canonical forward SQL" sql={validation.compiled_sql} />
              {validation.compiled_rollback && <SqlBlock title="Canonical reviewed rollback" sql={validation.compiled_rollback} />}
            </details></> : <p>Static validation has not run for this version.</p>}
        </section>
        <section className="workspace-panel schema-panel migration-panel">
          <h2><FlaskConical size={17} aria-hidden="true" /> Disposable PostgreSQL sandbox</h2>
          <p>The sandbox checks an empty schema against the target. Production data and workload behavior require separate review.</p>
          {!draft.sandbox_available && <p>No dedicated sandbox is configured on this deployment.</p>}
          <label className="migration-check"><input type="checkbox" checked={sandboxApproved}
            disabled={locked || !draft.sandbox_available || validation?.status !== 'passed'}
            onChange={(event) => setSandboxApproved(event.target.checked)} />I approve running this saved version in the disposable sandbox.</label>
          <label className="migration-check"><input type="checkbox" checked={testRollback}
            disabled={locked || !draft.version.reviewed_rollback}
            onChange={(event) => setTestRollback(event.target.checked)} />Also test the human-reviewed rollback.</label>
          <button type="button" className="button button-outline button-small"
            disabled={locked || !draft.sandbox_available || validation?.status !== 'passed' || !sandboxApproved}
            onClick={() => { if (validation) void action('Running isolated PostgreSQL validation…', async (signal) => {
              setSandboxApproved(false)
              await migrationApi.sandbox(draft.id, draft.version.version, validation.review_digest, testRollback, signal)
              show(await migrationApi.get(draft.id, signal))
            }) }}>Run sandbox validation</button>
          {sandbox && <><p>Sandbox result · {label(sandbox.status)} · {sandbox.executed ? 'Forward SQL completed' : 'Forward SQL did not complete'}</p>
            <p>Target catalog · {sandbox.target_matches === null ? 'not checked' : sandbox.target_matches ? 'matches' : 'differs'}
              {' · Rollback · '}{label(sandbox.rollback)}{' · Cleanup · '}
              {sandbox.cleaned_up === null ? 'not needed' : sandbox.cleaned_up ? 'verified' : 'failed'}</p>
            <Diagnostics rows={sandbox.findings} /></>}
        </section>
        <section className="workspace-panel schema-panel migration-panel">
          <div className="risk-section-header"><h2>Test cases</h2>
            <button className="button button-outline button-small" type="button" disabled={!!busy}
              onClick={() => { void action('Loading test cases…', async (signal) => setChecks(await migrationApi.tests(draft.id, draft.version.version, signal))) }}>
              Load test cases
            </button>
          </div>
          {dirty ? <p>Save the edits to generate checks for a new version.</p> : <Checks rows={checks} />}
        </section>
      </>}
      {view === 'Review' && <>
        <section className="workspace-panel schema-panel migration-panel">
          <h2>Human review</h2>
          <p>Approval applies to the current version and permits SQL export. Production execution is outside this workspace.</p>
          <div className="migration-controls">
            {(['under_review', 'approved', 'rejected'] as const).map((status) => <button key={status} type="button"
              className="button button-outline button-small"
              disabled={locked || draft.status === status || (status === 'approved' ? draft.status !== 'validated'
                : status === 'under_review' ? finalized : draft.status === 'exported')}
              onClick={() => { void action('Updating review…', async (signal) => show(await migrationApi.review(draft.id, draft.version.version, status, signal))) }}>
              {status === 'under_review' ? 'Start review' : status === 'approved' ? 'Approve reviewed SQL' : 'Reject version'}
            </button>)}
          </div>
          <details className="schema-notes"><summary>Canonical SQL for approval</summary>
            <SqlBlock title="Forward" sql={validation?.compiled_sql ?? null} />
            <SqlBlock title="Reviewed rollback" sql={validation?.compiled_rollback ?? null} />
          </details>
          <ReportDownloads key={draft.id + ':' + draft.version.version} path={`migration/${draft.id}`} name="migration-validation"
            params={{ version: String(draft.version.version) }} disabled={dirty} />
          <div className="migration-controls">
            <button type="button" className="button button-outline button-small" disabled={locked || !['approved', 'exported'].includes(draft.status) || !validation?.compiled_sql}
              onClick={() => { void download('forward') }}><Download size={15} aria-hidden="true" /> Export forward SQL</button>
            <button type="button" className="button button-outline button-small" disabled={locked || !['approved', 'exported'].includes(draft.status) || !validation?.compiled_rollback}
              onClick={() => { void download('rollback') }}><Download size={15} aria-hidden="true" /> Export rollback SQL</button>
          </div>
        </section>
        <section className="workspace-panel schema-panel migration-panel">
          <h2>AI recommendations</h2>
          <p>Explanations and test suggestions require separate consent. They do not change validation or approval.</p>
          <Link className="button button-outline button-small"
            to={`/workspace/investigations/${analysis}?${new URLSearchParams({ draft: draft.id, version: String(draft.version.version) })}`}>
            Open migration investigation
          </Link>
        </section>
        <section className="workspace-panel schema-panel migration-panel"><h2>Review history</h2>
          <ol className="migration-results">{[...draft.events].reverse().map((event, index) => <li key={index}>
            {label(event.action)} · version {event.version} · <time dateTime={event.created_at}>{timestamp(event.created_at)}</time>
          </li>)}</ol>
        </section>
      </>}
    </div>}
  </>
}

export default function MigrationWorkspace() {
  const { analysisId = '' } = useParams()
  const [query] = useSearchParams()
  const initialDraft = query.get('draft')
  return <>
    <header className="site-header"><div className="site-width auth-header">
      <Brand /><div className="header-actions">
        <Link to={`/workspace/risk?analysis=${encodeURIComponent(analysisId)}`} className="home-link"><ArrowLeft size={15} aria-hidden="true" /> Assessment</Link>
        <ThemeButton />
      </div>
    </div></header>
    <main id="main-content" tabIndex={-1} className="site-width schema-workspace">
      <div className="workspace-heading"><h1>Migration review</h1><p>Draft, validate, and review PostgreSQL migration SQL for two saved snapshots.</p></div>
      <Workspace key={analysisId + ':' + initialDraft} analysis={analysisId} initialDraft={initialDraft} />
    </main>
  </>
}
