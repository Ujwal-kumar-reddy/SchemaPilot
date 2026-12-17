import { useEffect, useState } from 'react'
import { Download, GitCompareArrows } from 'lucide-react'
import { Link } from 'react-router-dom'
import { schemaError, sourceLabel, type Source } from '../../services/schema'
import {
  categories, comparisonUrl, riskApi, severityLabel, severityOrder, tableUrl,
  type Analysis, type Filters, type Finding, type Subject,
} from '../../services/risk'

const emptyFilters: Filters = { severity: '', category: '', search: '' }

function Sources({ items }: { items: Source[] }) {
  return <ul className="risk-source-list">{items.map((source, index) =>
    <li className="schema-source" key={`${source.file_id}-${source.line}-${index}`}>{sourceLabel(source)}</li>,
  )}</ul>
}

function FindingCard({ analysis, finding }: { analysis: Analysis; finding: Finding }) {
  const evidence = finding.evidence
  return (
    <li className="risk-finding">
      <details>
        <summary>
          <span className="risk-rating" data-level={finding.severity}>{severityLabel(finding.severity)}</span>
          <span className="risk-finding-heading">
            <strong>{finding.rule_name}</strong><small>{finding.subject.name} · {categories[finding.category]}</small>
          </span>
        </summary>
        <div className="risk-evidence">
          <p>{finding.description}</p>
          <p><strong>Recommended mitigation</strong> {finding.mitigation}</p>
          <dl className="risk-definition-list">
            <div><dt>Rule</dt><dd>{finding.rule_id} · {finding.certainty}</dd></div>
            <div><dt>Trigger</dt><dd>{finding.trigger}</dd></div>
            <div><dt>Required evidence</dt><dd>{finding.required_evidence}</dd></div>
          </dl>
          <div className="risk-actions">
            <Link className="button button-outline button-small" to={tableUrl(analysis, finding.subject)}>View affected table</Link>
            <Link className="button button-outline button-small"
              to={`/workspace/investigations/${analysis.id}?finding=${encodeURIComponent(finding.id)}`}>Explain this finding</Link>
          </div>
          {evidence.paths.length > 0 && (
            <section className="risk-paths">
              <h4>Observed dependency paths</h4>
              <ul>{evidence.paths.map((path, index) => <li key={index}>
                <p>{path.kind === 'orm' ? 'ORM declaration' : 'Foreign key'} · {path.side} snapshot</p>
                <p className="schema-source">{path.tables.map((table, hop) => (
                  <span key={`${table.id}-${hop}`}>{hop > 0 && ' → '}<Link to={tableUrl(analysis, table)}>{table.name}</Link></span>
                ))}</p>
                {path.columns.length > 0 && <p>Referencing columns {path.columns.map((entry) => entry.name).join(', ')}</p>}
                <Sources items={path.sources} />
              </li>)}</ul>
              {evidence.paths_omitted > 0 && <p>{evidence.paths_omitted} additional paths are represented in the affected-object summary.</p>}
            </section>
          )}
          {evidence.related.length > 0 && (
            <section>
              <h4>Related objects</h4>
              <ul className="risk-related">{evidence.related.map((item) =>
                <li key={item.id}><Link to={tableUrl(analysis, item)}>{item.name}</Link></li>,
              )}</ul>
              {evidence.related_omitted > 0 && <p>{evidence.related_omitted} additional related objects were counted.</p>}
            </section>
          )}
          <h4>Definitions</h4>
          <div className="schema-definitions">
            <div><h4>Before</h4><pre>{evidence.before ? JSON.stringify(evidence.before, null, 2) : '—'}</pre></div>
            <div><h4>After</h4><pre>{evidence.after ? JSON.stringify(evidence.after, null, 2) : '—'}</pre></div>
          </div>
          <h4>Source references</h4>
          <Sources items={evidence.sources} />
          <p className="schema-source">Comparison {evidence.comparison_ids.join(', ')}</p>
        </div>
      </details>
    </li>
  )
}

function SubjectGroup({ analysis, name, items }: { analysis: Analysis; name: string; items: Subject[] }) {
  return <details className="schema-notes">
    <summary>{name} ({items.length})</summary>
    {items.length > 0 ? <ul className="risk-related">{items.map((item) => (
      <li key={item.id}><Link to={tableUrl(analysis, item)}>{item.name}</Link></li>
    ))}</ul> : <p>None observed.</p>}
  </details>
}

export function AssessmentPanel({ analysis }: { analysis: Analysis }) {
  const [filters, setFilters] = useState<Filters>(emptyFilters)
  const [items, setItems] = useState<Finding[]>([])
  const [total, setTotal] = useState(0)
  const [offset, setOffset] = useState(0)
  const [next, setNext] = useState<number | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  const { summary } = analysis

  useEffect(() => {
    const control = new AbortController()
    const timer = window.setTimeout(() => {
      riskApi.findings(analysis.id, filters, offset, control.signal).then((result) => {
        if (control.signal.aborted) return
        setItems((previous) => offset ? [...previous, ...result.items] : result.items)
        setTotal(result.total)
        setNext(result.next_offset)
        setLoading(false)
      }).catch((failure) => {
        if (!control.signal.aborted) {
          setError(schemaError(failure))
          setLoading(false)
        }
      })
    }, 150)
    return () => { window.clearTimeout(timer); control.abort() }
  }, [analysis.id, filters, offset, retry])

  function changeFilter(key: keyof Filters, value: string) {
    setFilters((current) => ({ ...current, [key]: value }))
    setOffset(0)
    setItems([])
    setTotal(0)
    setNext(null)
    setError('')
    setLoading(true)
  }

  return (
    <>
      <section className="workspace-panel schema-panel risk-summary" aria-labelledby="assessment-title">
        <div className="risk-section-header">
          <div>
            <p className="section-kicker">Rule-based assessment</p>
            <h2 id="assessment-title" className="risk-level" data-level={summary.assessment}>{severityLabel(summary.assessment)}</h2>
            <p>{analysis.before.label} → {analysis.after.label}</p>
          </div>
          <div className="risk-actions">
            <Link className="button button-outline button-small" to={comparisonUrl(analysis)}><GitCompareArrows size={16} /> Comparison</Link>
            <a className="button button-primary button-small" href={riskApi.exportUrl(analysis.id)} download><Download size={16} /> Export JSON report</a>
          </div>
        </div>
        <div className="risk-metrics">
          <div><strong>{summary.total_findings}</strong><span>Findings</span></div>
          <div><strong>{summary.affected_tables.length}</strong><span>Affected tables</span></div>
          <div><strong>{summary.affected_constraints.length}</strong><span>Affected constraints</span></div>
          <div><strong>{summary.affected_indexes.length}</strong><span>Affected indexes</span></div>
        </div>
        <h3 className="risk-subheading">Severity distribution</h3>
        <ul className="risk-distribution">{severityOrder.map((severity) => (
          <li key={severity}>
            <span>{severityLabel(severity)}</span>
            <meter data-level={severity} value={summary.severity_counts[severity]} max={Math.max(summary.total_findings, 1)}
              aria-label={`${severityLabel(severity)} findings`} />
            <strong>{summary.severity_counts[severity]}</strong>
          </li>
        ))}</ul>
        <div className="risk-subgroups">
          <SubjectGroup analysis={analysis} name="Affected tables" items={summary.affected_tables} />
          <SubjectGroup analysis={analysis} name="Affected constraints" items={summary.affected_constraints} />
          <SubjectGroup analysis={analysis} name="Affected indexes" items={summary.affected_indexes} />
        </div>
        <details className="schema-notes">
          <summary>Evidence coverage</summary>
          <p>{summary.coverage.before_blocking_diagnostics} before warnings/errors · {summary.coverage.after_blocking_diagnostics} after warnings/errors · {summary.coverage.before_graph_issues + summary.coverage.after_graph_issues} dependency issues</p>
          <ul>{summary.coverage.limitations.map((line) => <li key={line}>{line}</li>)}</ul>
        </details>
        {summary.recommended_actions.length > 0 && <details className="schema-notes">
          <summary>Recommended actions ({summary.recommended_actions.length})</summary>
          <ul>{summary.recommended_actions.map((line) => <li key={line}>{line}</li>)}</ul>
        </details>}
      </section>
      <section className="workspace-panel schema-panel" aria-labelledby="risk-findings">
        <div className="risk-section-header">
          <h2 id="risk-findings">Migration findings</h2>
          {summary.critical_finding_ids.length > 0 && <button type="button" className="button button-outline button-small"
            onClick={() => {
              setFilters({ severity: 'critical', category: '', search: '' })
              setOffset(0); setItems([]); setNext(null); setTotal(0); setError(''); setLoading(true)
            }}>
            Show critical findings ({summary.critical_finding_ids.length})
          </button>}
        </div>
        <div className="schema-tools risk-filters">
          <div className="schema-input"><label htmlFor="risk-search">Search findings</label>
            <input id="risk-search" type="search" maxLength={120} value={filters.search}
              onChange={(event) => changeFilter('search', event.currentTarget.value)} /></div>
          <div className="schema-input"><label htmlFor="risk-severity">Severity</label>
            <select id="risk-severity" value={filters.severity} onChange={(event) => changeFilter('severity', event.currentTarget.value)}>
              <option value="">All severities</option>{severityOrder.map((severity) => <option key={severity} value={severity}>{severityLabel(severity)}</option>)}
            </select></div>
          <div className="schema-input"><label htmlFor="risk-category">Rule category</label>
            <select id="risk-category" value={filters.category} onChange={(event) => changeFilter('category', event.currentTarget.value)}>
              <option value="">All categories</option>{Object.entries(categories).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select></div>
        </div>
        {error && <p className="auth-error" role="alert">{error} <button type="button" className="button button-outline button-small"
          onClick={() => { setError(''); setLoading(true); setRetry((value) => value + 1) }}>Retry findings</button></p>}
        {loading && <p role="status">Loading findings…</p>}
        {!error && !loading && <p role="status">{total ? `${total} matching ${total === 1 ? 'finding' : 'findings'} · ${items.length} loaded` :
          summary.total_findings ? 'No findings match these filters.' : 'No findings were triggered by this ruleset.'}</p>}
        <ol className="risk-findings">{items.map((finding) => <FindingCard key={finding.id} analysis={analysis} finding={finding} />)}</ol>
        {next !== null && <button className="button button-outline button-small" type="button" disabled={loading} onClick={() => {
          setLoading(true)
          setError('')
          setOffset(next)
        }}>Load more findings</button>}
      </section>
      <section className="workspace-panel schema-panel" aria-labelledby="risk-features">
        <div className="risk-section-header"><h2 id="risk-features">Migration features</h2><code>{analysis.features.schema_version}</code></div>
        <p>Versioned structural measurements for future model development.</p>
        <dl className="risk-feature-list">{Object.entries(analysis.features)
          .filter(([name]) => name !== 'schema_version').sort(([a], [b]) => a.localeCompare(b))
          .map(([name, value]) => <div key={name}><dt>{name.replaceAll('_', ' ')}</dt><dd>{value}</dd></div>)}</dl>
      </section>
    </>
  )
}
