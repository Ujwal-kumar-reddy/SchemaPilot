import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { ArrowLeft, BookOpen, Copy, Download, Sparkles } from 'lucide-react'
import { Brand } from '../components/Brand'
import { ThemeButton } from '../components/Theme'
import { ReportDownloads } from '../components/ReportDownloads'
import { investigationApi, type DraftScope, type Evidence, type Grounded, type MigrationFocus, type Provider, type Reason, type Report, type Saved } from '../services/investigation'

const statuses: Record<Provider['availability'], string> = {
  available: 'Groq model listed', unavailable: 'Groq unavailable', invalid_credentials: 'Groq rejected the API key',
  model_unavailable: 'Configured model unavailable', rate_limited: 'Groq rate limited', unverified: 'Connection unverified',
  permission_denied: 'Groq permissions denied', network_error: 'Cannot reach Groq', timeout: 'Groq timed out',
  invalid_response: 'Invalid response from Groq', request_rejected: 'Groq rejected the request',
}
const errorMessage = (error: unknown) => error instanceof Error ? error.message : 'The investigation service could not complete the request.'
const displayDate = (date: string) => new Date(date).toLocaleString()

function References({ items }: { items: string[] }) {
  return <span className="investigation-refs">{items.map((id) =>
    <a key={id} href={`#investigation-evidence-${id}`} aria-label={`Evidence ${id}`}
      onClick={() => document.getElementById('investigation-evidence-' + id)?.focus({ preventScroll: true })}>{id}</a>)}</span>
}

function GroundedList({ title, items }: { title: string; items: Grounded[] }) {
  return <section className="workspace-panel schema-panel">
    <h2>{title}</h2>
    {!items.length && <p>No items in this report.</p>}
    <ol className="investigation-list">{items.map((item, idx) => <li key={idx}>
      {item.text} <References items={item.evidence} />
    </li>)}</ol>
  </section>
}

function EvidenceRow({ item }: { item: Evidence }) {
  return <>
    <strong>{item.id} · {item.description}</strong>
    {item.severity && <span className="schema-source"> · Rule severity {item.severity}</span>}
    {item.object_name && <p className="schema-source">{item.object_name}</p>}
    {!!item.source_locations.length && <ul className="investigation-locations">{item.source_locations.map((location) =>
      <li className="schema-source" key={location}>{location}</li>)}</ul>}
  </>
}

function ReportView({ report, analysis }: { report: Report; analysis: string }) {
  const [clipboard, setClipboard] = useState('')
  async function copy() {
    try {
      await navigator.clipboard.writeText(report.recommendations.map((item, idx) => `${idx + 1}. ${item.text} [${item.evidence.join(', ')}]`).join('\n'))
      setClipboard('Recommendations copied.')
    } catch {
      setClipboard('Clipboard unavailable. Select the recommendations or export the report.')
    }
  }
  return <div className="risk-result">
    <section className="workspace-panel schema-panel">
      <div className="risk-section-header">
        <div><p className="section-kicker"><Sparkles size={15} aria-hidden="true" /> AI-generated investigation</p>
          <h2>Investigation summary</h2></div>
        <a className="button button-outline button-small" href={investigationApi.exportUrl(analysis, report.id)} download>
          <Download size={15} aria-hidden="true" /> Export JSON
        </a>
      </div>
      <p>Groq · {report.model} · <time dateTime={report.created_at}>{displayDate(report.created_at)}</time></p>
      <p>{report.summary.text} <References items={report.summary.evidence} /></p>
      <ReportDownloads path={`investigation/${analysis}/${report.id}`} name="ai-investigation" />
    </section>
    <section className="workspace-panel schema-panel">
      <h2>Confirmed findings and changes</h2>
      <ul className="investigation-list">{report.confirmed_findings.map((item) => <li key={item.id}><EvidenceRow item={item} /></li>)}</ul>
    </section>
    <GroundedList title="Potential impacts" items={report.potential_impacts} />
    <div className="investigation-copy">
      <button type="button" className="button button-outline button-small" onClick={() => { void copy() }}><Copy size={15} aria-hidden="true" /> Copy recommendations</button>
      {clipboard && <span role="status">{clipboard}</span>}
    </div>
    <GroundedList title="Recommendations" items={report.recommendations} />
    <GroundedList title="Suggested migration sequence" items={report.migration_considerations} />
    <GroundedList title="Validation steps" items={report.validation_steps} />
    {!!report.validation_queries.length && <section className="workspace-panel schema-panel">
      <h2>Read-only validation templates</h2>
      <p>Replace the placeholders and review each query before using it.</p>
      <ul className="investigation-list">{report.validation_queries.map((item) =>
        <li key={item.template}><p>{item.purpose}</p><pre className="ml-config">{item.template}</pre></li>)}</ul>
    </section>}
    <section className="workspace-panel schema-panel">
      <h2>Supporting evidence</h2>
      <ul className="investigation-list">{report.supporting_evidence.map((item) =>
        <li id={`investigation-evidence-${item.id}`} tabIndex={-1} key={item.id}><EvidenceRow item={item} /></li>)}</ul>
    </section>
    <section className="workspace-panel schema-panel">
      <h2><BookOpen size={17} aria-hidden="true" /> Retrieved documentation</h2>
      {!report.retrieved_sources.length && <p>No relevant documentation excerpts were retrieved.</p>}
      <ul className="investigation-list">{report.retrieved_sources.map((item) =>
        <li id={`investigation-evidence-${item.id}`} tabIndex={-1} key={item.id}>
          <a href={item.url} target="_blank" rel="noreferrer">{item.id} · {item.title}</a>
          <p className="schema-source">Version {item.version} · Verified {item.verified_on}</p>
          <blockquote>{item.excerpt}</blockquote>
        </li>)}</ul>
    </section>
    <section className="workspace-panel schema-panel">
      <h2>Missing information and limitations</h2>
      <ul className="investigation-list">{[...report.missing_information, ...report.limitations].map((item, idx) => <li key={idx}>{item}</li>)}</ul>
    </section>
  </div>
}

function Workspace({ analysis, finding, scope, initialReport }: {
  analysis: string; finding: string | null; scope?: DraftScope; initialReport: string | null
}) {
  const [provider, setProvider] = useState<Provider | null>(null)
  const [configurationLoading, setConfigurationLoading] = useState(true)
  const [saved, setSaved] = useState<Saved[]>([])
  const [report, setReport] = useState<Report | null>(null)
  const [reason, setReason] = useState<Reason | ''>('')
  const [focus, setFocus] = useState<MigrationFocus>('sql_review')
  const [consent, setConsent] = useState(false)
  const [busy, setBusy] = useState<'investigating' | 'loading' | 'checking' | null>(null)
  const [error, setError] = useState('')
  const lifecycle = useRef<AbortController | null>(null)

  useEffect(() => {
    const control = new AbortController()
    Promise.all([investigationApi.provider(control.signal), investigationApi.history(analysis, control.signal),
      initialReport ? investigationApi.report(analysis, initialReport, control.signal) : null])
      .then(([configuration, history, selected]) => {
        if (!control.signal.aborted) {
          setProvider(configuration)
          setSaved(history)
          setReport(selected)
        }
      }).catch((failure: unknown) => { if (!control.signal.aborted) setError(errorMessage(failure)) })
      .finally(() => { if (!control.signal.aborted) setConfigurationLoading(false) })
    return () => control.abort()
  }, [analysis, initialReport])

  useEffect(() => {
    const control = new AbortController()
    lifecycle.current = control
    return () => control.abort()
  }, [])

  async function runAction(action: NonNullable<typeof busy>, work: (signal: AbortSignal) => Promise<void>) {
    const signal = lifecycle.current?.signal
    if (!signal) return
    setBusy(action)
    setError('')
    try { await work(signal) }
    catch (failure: unknown) { if (!signal.aborted) setError(errorMessage(failure)) }
    finally { if (!signal.aborted) setBusy(null) }
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!consent || busy || provider?.configuration !== 'configured') return
    const regenerate = report && reason
    setConsent(false)
    void runAction('investigating', async (signal) => {
      let result: Report
      try {
        result = await investigationApi.run(analysis, finding, regenerate ? report.id : null, reason || null, signal, scope, focus)
      } catch (failure) {
        if (!signal.aborted) {
          await investigationApi.history(analysis, signal).then(setSaved, () => undefined)
        }
        throw failure
      }
      setSaved((previous) => [result, ...previous])
      setReport(result)
      setReason('')
    })
  }

  const history = saved.filter((item) => item.finding_id === finding
    && (scope ? item.draft_id === scope.id && item.draft_version === scope.version : !item.draft_id))
  return <>
    <div className="schema-setup">
      <section className="workspace-panel schema-panel">
        <h2>{finding ? 'Explain this finding' : 'Investigate the assessment'}</h2>
        <p>Use the deterministic assessment as the primary review evidence.</p>
        <form onSubmit={submit}>
          {scope && <label>Migration investigation focus
            <select value={focus} onChange={(event) => { setFocus(event.target.value as MigrationFocus); setConsent(false) }}>
              <option value="sql_review">Explain the SQL and ordering</option>
              <option value="rollback_limits">Explain rollback limitations</option>
              <option value="test_scenarios">Suggest additional test scenarios</option>
            </select>
          </label>}
          {report && <label>Regeneration reason
            <select value={reason} onChange={(event) => setReason(event.target.value as Reason | '')}>
              <option value="">New investigation</option><option value="clarity">Clarify the explanation</option>
              <option value="validation_detail">Expand validation steps</option>
              <option value="rollout_sequence">Clarify rollout sequence</option>
            </select>
          </label>}
          <p id="investigation-disclosure">Groq receives anonymized schema changes, rule findings, dependency shapes, feature counts, optional experimental scores, and public excerpts.{scope && ' For this draft it also receives operation kinds and validation status.'} If Groq returns an invalid answer, SchemaPilot may resend this same evidence once with a correction instruction. SQL, object names, paths, literal values, and credentials stay in SchemaPilot.</p>
          <label className="investigation-consent"><input type="checkbox" checked={consent} disabled={!!busy}
            aria-describedby="investigation-disclosure" onChange={(event) => setConsent(event.target.checked)} />
            I consent to sending this evidence to Groq for this request.</label>
          <button className="button button-primary button-small" disabled={!consent || !!busy || provider?.configuration !== 'configured'}>
            {reason && report ? 'Regenerate explanation' : 'Start investigation'}
          </button>
        </form>
        {error && <p className="auth-error" role="alert">{error}</p>}
        {busy && <p role="status">{busy === 'investigating' ? 'Investigating evidence…' : busy === 'checking' ? 'Checking Groq…' : 'Loading investigation…'}</p>}
      </section>
      <section className="workspace-panel schema-panel">
        <h2>Provider status</h2>
        <p>{!provider ? configurationLoading ? 'Checking configuration…' : 'Provider configuration unavailable.' : provider.configuration === 'unconfigured'
          ? 'Groq is not configured on this deployment.' : statuses[provider.availability]}</p>
        {provider?.model && <p className="schema-source">{provider.model}</p>}
        <button className="button button-outline button-small" type="button" disabled={!!busy || provider?.configuration !== 'configured'}
          onClick={() => { void runAction('checking', async (signal) => setProvider(await investigationApi.check(signal))) }}>
          Check connection
        </button>
        <h3>Saved investigations</h3>
        {!history.length && <p>No saved investigations in this scope.</p>}
        <ul className="investigation-list">{history.map((item) => <li key={item.id}>
          {item.status === 'failed' ? <span>Failed · <time dateTime={item.created_at}>{displayDate(item.created_at)}</time></span>
          : <button type="button" className="button button-outline button-small" disabled={!!busy || report?.id === item.id}
            onClick={() => { void runAction('loading', async (signal) => {
              setReport(await investigationApi.report(analysis, item.id, signal))
              setReason('')
              setConsent(false)
            }) }}><time dateTime={item.created_at}>{displayDate(item.created_at)}</time></button>}
        </li>)}</ul>
      </section>
    </div>
    {report && <ReportView key={report.id} analysis={analysis} report={report} />}
  </>
}

export default function Investigation() {
  const { analysisId = '' } = useParams()
  const [params] = useSearchParams()
  const finding = params.get('finding')
  const draft = params.get('draft')
  const initialReport = params.get('report')
  const version = Number(params.get('version'))
  const scope = draft && /^[0-9a-f-]{36}$/i.test(draft) && Number.isInteger(version) && version >= 1 && version <= 30
    ? { id: draft, version } : undefined
  return <>
    <header className="site-header"><div className="site-width auth-header">
      <Brand /><div className="header-actions">
        <Link to={scope ? `/workspace/migrations/${encodeURIComponent(analysisId)}` : `/workspace/risk?analysis=${encodeURIComponent(analysisId)}`}
          className="home-link"><ArrowLeft size={15} aria-hidden="true" /> {scope ? 'Migration review' : 'Assessment'}</Link>
        <ThemeButton />
      </div>
    </div></header>
    <main id="main-content" tabIndex={-1} className="site-width schema-workspace risk-workspace">
      <div className="workspace-heading"><h1>AI migration investigation</h1>
        <p>Review explanations grounded in the assessment and public documentation.</p></div>
      <Workspace key={`${analysisId}:${finding ?? ''}:${draft ?? ''}:${version}:${initialReport}`} analysis={analysisId}
        finding={finding} scope={scope} initialReport={initialReport} />
    </main>
  </>
}
