import { useEffect, useState } from 'react'
import { workspaceApi } from '../../services/workspace'
import { classes, fixed, riskClass, type Metrics, type Release, type RiskClass } from '../../services/ml'

type Example = { id: string; actual: RiskClass; predicted: RiskClass; provenance?: string; scenario?: string }
type Stress = {
  selected_model: string; promotion: string; calibration_reason: string; stress_class_support: Record<RiskClass, number>
  stress_results: Record<string, { metrics: Metrics; predictions: Example[]; strata: Record<string, unknown> }>
}
type Selection = { candidates: Record<string, { selected_variant: string; variants: Record<string, { validation: Metrics }> }> }
type Research = {
  frozen: Release
  'phase6-errors': Record<string, { test: { misclassified: Example[] } }>
  'phase61-results': Stress
  'phase61-selection': Selection
}
const modelNames: Record<string, string> = {
  phase6_frozen: 'Frozen Phase 6 classifier', dummy: 'Dummy baseline', logistic: 'Logistic regression',
  tree: 'Decision tree', forest: 'Random forest', xgboost: 'XGBoost',
}

function ClassMatrix({ metric }: { metric: Metrics }) {
  return <div className="ml-table-scroll" tabIndex={0} role="region" aria-label="Offline confusion matrix">
    <table className="ml-table">
      <caption>Offline stress confusion matrix</caption>
      <thead><tr><th scope="col">Actual / predicted</th>{classes.map((label) =>
        <th key={label} scope="col">{riskClass(label)}</th>)}</tr></thead>
      <tbody>{classes.map((label, row) => <tr key={label}><th scope="row">{riskClass(label)}</th>
        {classes.map((predicted, column) => <td key={predicted} data-diagonal={row === column}>{metric.confusion[row][column]}</td>)}
      </tr>)}</tbody>
    </table>
  </div>
}

function Errors({ title, items }: { title: string; items: Example[] }) {
  const [filter, setFilter] = useState('all')
  const errors = items.filter((item) => item.actual !== item.predicted)
  const visible = errors.filter((item) => filter === 'all'
    || (filter === 'missed' && item.actual === 'high') || (filter === 'overcalled' && item.predicted === 'high'))
  return <section className="ml-error-slice">
    <h3>{title}</h3>
    <label className="schema-input">Error type<select value={filter} onChange={(event) => setFilter(event.currentTarget.value)}>
      <option value="all">All misclassifications</option><option value="missed">High-risk false negatives</option>
      <option value="overcalled">High-risk false positives</option>
    </select></label>
    {!visible.length ? <p>No matching errors in this cohort.</p> : <ul className="research-errors">
      {visible.map((item) => <li key={item.id}><strong>{item.id}</strong><small>
        Authored label {item.actual} · predicted {item.predicted}{item.provenance && ' · ' + item.provenance.replaceAll('_', ' ')}
      </small>{item.scenario && <p>{item.scenario}</p>}</li>)}
    </ul>}
  </section>
}

export function ResearchEvidence({ available }: { available?: boolean }) {
  const [data, setData] = useState<Research>()
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [selected, setSelected] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    setError('')
    workspaceApi.research<Research>(controller.signal).then((result) => {
      if (!controller.signal.aborted) { setData(result); setSelected(result['phase61-results'].selected_model) }
    }).catch((failure: unknown) => {
      if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : 'Offline artifacts are unavailable.')
    })
    return () => controller.abort()
  }, [attempt])
  if (error) return <section className="workspace-panel schema-panel"><p role="alert">{error}</p>
    <button className="button button-outline button-small" type="button" onClick={() => setAttempt(attempt + 1)}>Retry research artifacts</button></section>
  if (!data) return <p role="status">Loading offline experiments…</p>
  const { frozen } = data
  const offline = data['phase61-results']
  const lock = data['phase61-selection']
  const chosen = offline.stress_results[selected]
  const frozenMetric = frozen.models[frozen.selected].test
  return <>
    <section className="workspace-panel schema-panel model-evidence">
      <h2>Experiment history</h2>
      <dl className="risk-feature-list">
        <div><dt>Frozen Phase 6 · {frozen.model_version}</dt><dd>{available ? 'Served in experimental mode' : 'Packaged experimental model'}</dd></div>
        <div><dt>Phase 6.1 · {modelNames[offline.selected_model]}</dt><dd>Offline candidate · not promoted</dd></div>
        <div><dt>Phase 6 holdout · authored synthetic</dt><dd>{classes.map((key) => frozenMetric.classes[key].support + ' ' + key).join(' · ')}</dd></div>
        <div><dt>Phase 6.1 grouped stress holdout</dt><dd>{classes.map((key) => offline.stress_class_support[key] + ' ' + key).join(' · ')}</dd></div>
      </dl>
      <p>Phase 6 uses project-authored synthetic scenarios. Phase 6.1 adds original fixtures and adaptations of public technical guidance with project-authored labels. Neither cohort supplies independent labels or production outcome data.</p>
      <p>Scores are uncalibrated. Deterministic findings remain the primary assessment. {offline.calibration_reason}</p>
      <div className="ml-table-scroll" tabIndex={0} role="region" aria-label="Experiment comparison">
        <table className="ml-table"><caption>Frozen original holdout and Phase 6.1 stress results</caption>
          <thead><tr><th scope="col">Model and cohort</th><th scope="col">Validation macro F1</th>
            <th scope="col">Holdout macro F1</th><th scope="col">High-risk precision</th><th scope="col">High-risk recall</th></tr></thead>
          <tbody><tr><th scope="row">Phase 6 original holdout</th><td>{fixed(frozen.models[frozen.selected].validation.macro_f1)}</td>
            <td>{fixed(frozenMetric.macro_f1)}</td><td>{fixed(frozenMetric.classes.high.precision)}</td><td>{fixed(frozenMetric.classes.high.recall)}</td></tr>
            {Object.entries(offline.stress_results).map(([key, { metrics }]) => {
              const record = lock.candidates[key]
              const validation = record?.variants[record.selected_variant].validation.macro_f1
              return <tr key={key}><th scope="row">{modelNames[key]} · stress{key === offline.selected_model && ' · Selected offline'}</th>
                <td>{fixed(validation)}</td><td>{fixed(metrics.macro_f1)}</td>
                <td>{fixed(metrics.classes.high.precision)}</td><td>{fixed(metrics.classes.high.recall)}</td></tr>
            })}
          </tbody>
        </table>
      </div>
    </section>
    <section className="workspace-panel schema-panel">
      <h2>Stress holdout and error analysis</h2>
      <label className="schema-input">Stress model<select value={selected} onChange={(event) => setSelected(event.currentTarget.value)}>
        {Object.keys(offline.stress_results).map((model) => <option key={model} value={model}>{modelNames[model]}</option>)}
      </select></label>
      {chosen && <><ClassMatrix metric={chosen.metrics} /><Errors key={selected} title="Phase 6.1 stress examples" items={chosen.predictions} /></>}
      <Errors title="Phase 6 frozen model examples" items={data['phase6-errors'][frozen.selected].test.misclassified} />
      <p>Feature attribution is available for the frozen Phase 6 model and individual served predictions. Phase 6.1 did not publish SHAP explanations.</p>
    </section>
  </>
}
