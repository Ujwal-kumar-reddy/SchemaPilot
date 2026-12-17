import { useEffect, useState } from 'react'
import { ArrowLeft, ChartNoAxesCombined } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Brand } from '../components/Brand'
import { ThemeButton } from '../components/Theme'
import { ReportDownloads } from '../components/ReportDownloads'
import { ResearchEvidence } from '../features/workspace/ResearchEvidence'
import { classes, fixed, mlApi, riskClass, type Release } from '../services/ml'

const modelNames: Record<string, string> = {
  dummy: 'Dummy baseline', logistic: 'Logistic regression', tree: 'Decision tree', forest: 'Random forest', xgboost: 'XGBoost',
}
const modelName = (name: string) => modelNames[name] ?? name

function Evaluation({ release }: { release: Release }) {
  const [choice, setChoice] = useState(release.selected)
  const [partition, setPartition] = useState<'test' | 'validation'>('test')
  const result = release.models[choice][partition]
  return <>
    <section className="workspace-panel schema-panel" aria-label="Model release">
      <div className="risk-section-header"><div><p className="section-kicker">Experimental release</p>
        <h2>{modelName(release.selected)}</h2></div><code>{release.model_version}</code></div>
      <dl className="risk-feature-list">
        <div><dt>Dataset</dt><dd>{release.dataset_version}</dd></div>
        <div><dt>Feature contract</dt><dd>{release.feature_schema}</dd></div>
        <div><dt>Trained</dt><dd>{new Date(release.trained_at).toLocaleDateString()}</dd></div>
        <div><dt>Authored examples</dt><dd>{release.provenance.synthetic ?? 0}</dd></div>
        <div><dt>Class distribution</dt><dd>{classes.map((key) => `${release.class_distribution[key]} ${key}`).join(' · ')}</dd></div>
      </dl>
      <p>{release.selection_rationale}</p>
      <details className="schema-notes"><summary>Training configuration</summary>
        <pre className="ml-config">{JSON.stringify(release.configuration, null, 2)}</pre></details>
      <details className="schema-notes" open><summary>Model limitations</summary>
        <ul>{release.limitations.map((line) => <li key={line}>{line}</li>)}</ul></details>
    </section>
    <section className="workspace-panel schema-panel" aria-labelledby="ml-comparison">
      <h2 id="ml-comparison">Model comparison</h2>
      <p>Grouped partitions of authored scenarios</p>
      <div className="ml-table-scroll" tabIndex={0} role="region" aria-label="Frozen model comparison"><table className="ml-table">
        <thead><tr><th scope="col">Candidate</th><th scope="col">Validation macro F1</th><th scope="col">Holdout macro F1</th>
          <th scope="col">Holdout precision</th><th scope="col">Holdout recall</th></tr></thead>
        <tbody>{Object.entries(release.models).map(([name, item]) => <tr key={name}>
          <th scope="row">{modelName(name)}{name === release.selected && ' · Selected'}</th>
          <td>{fixed(item.validation.macro_f1)}</td><td>{fixed(item.test.macro_f1)}</td>
          <td>{fixed(item.test.macro_precision)}</td><td>{fixed(item.test.macro_recall)}</td>
        </tr>)}</tbody>
      </table></div>
    </section>
    <section className="workspace-panel schema-panel" aria-labelledby="ml-performance">
      <h2 id="ml-performance">Class performance</h2>
      <div className="schema-tools ml-filters">
        <label className="schema-input">Model<select value={choice} onChange={(event) => setChoice(event.currentTarget.value)}>
          {Object.keys(release.models).map((name) => <option key={name} value={name}>{modelName(name)}</option>)}
        </select></label>
        <label className="schema-input">Partition<select value={partition} onChange={(event) => {
          setPartition(event.currentTarget.value === 'validation' ? 'validation' : 'test')
        }}><option value="test">Synthetic holdout</option><option value="validation">Synthetic validation</option></select></label>
      </div>
      <div className="ml-table-scroll" tabIndex={0} role="region" aria-label="Class performance table"><table className="ml-table">
        <thead><tr><th scope="col">Risk label</th><th scope="col">Precision</th><th scope="col">Recall</th><th scope="col">F1</th>
          <th scope="col">Support</th></tr></thead>
        <tbody>{classes.map((label) => <tr key={label}><th scope="row">{riskClass(label)}</th>
          <td>{fixed(result.classes[label].precision)}</td><td>{fixed(result.classes[label].recall)}</td>
          <td>{fixed(result.classes[label].f1)}</td><td>{result.classes[label].support}</td></tr>)}</tbody>
      </table></div>
      <h3>Confusion matrix</h3>
      <div className="ml-table-scroll" tabIndex={0} role="region" aria-label="Frozen model confusion matrix"><table className="ml-table">
        <thead><tr><th scope="col">Actual / predicted</th>{classes.map((label) => <th key={label} scope="col">{riskClass(label)}</th>)}</tr></thead>
        <tbody>{classes.map((label, row) => <tr key={label}><th scope="row">{riskClass(label)}</th>
          {classes.map((predicted, column) => <td key={predicted}>{result.confusion[row][column]}</td>)}</tr>)}</tbody>
      </table></div>
      <p>Multiclass Brier loss {fixed(result.brier)} · Macro average precision {fixed(result.macro_average_precision)} · Macro ROC-AUC {fixed(result.macro_roc_auc)}</p>
    </section>
    <section className="workspace-panel schema-panel" aria-labelledby="ml-importance">
      <h2 id="ml-importance">Global SHAP feature importance</h2>
      <p>Mean absolute change in model score across development examples. This reflects model behavior.</p>
      <dl className="risk-feature-list">{release.importance.slice(0, 8).map((item) =>
        <div key={item.feature}><dt>{item.feature.replaceAll('_', ' ')}</dt><dd>{fixed(item.mean_absolute)}</dd></div>)}</dl>
    </section>
  </>
}

export default function ModelEvaluation() {
  const [state, setState] = useState<{ available?: boolean; releases?: Release[]; message?: string }>({})
  const [version, setVersion] = useState('')
  useEffect(() => {
    const control = new AbortController()
    mlApi.models(control.signal).then((data) => {
      if (control.signal.aborted) return
      setState(data)
      setVersion(data.releases[0]?.model_version ?? '')
    }).catch((error: unknown) => {
      if (!control.signal.aborted) setState({ message: error instanceof Error ? error.message : 'Model statistics are unavailable.' })
    })
    return () => control.abort()
  }, [])
  const release = state.releases?.find((item) => item.model_version === version)
  return <>
    <header className="site-header"><div className="site-width auth-header">
      <Brand /><div className="header-actions"><Link to="/workspace/risk" className="home-link">
        <ArrowLeft size={15} aria-hidden="true" /> Migration risk</Link><ThemeButton /></div>
    </div></header>
    <main id="main-content" tabIndex={-1} className="site-width schema-workspace risk-workspace">
      <div className="workspace-heading">
        <p className="section-kicker"><ChartNoAxesCombined size={15} aria-hidden="true" /> Model research</p>
        <h1>ML model evaluation</h1>
        <p>Inspect the experimental classification results, validation protocol, and feature attributions.</p>
      </div>
      {!state.message && <p role="status">Loading the model registry…</p>}
      {state.message && <p role="status">{state.message}</p>}
      <ReportDownloads path="ml" name="ml-evaluation" />
      {!!state.releases?.length && <label className="schema-input ml-version">Model version
        <select value={version} onChange={(event) => setVersion(event.currentTarget.value)}>
          {state.releases.map((item) => <option key={item.model_version}>{item.model_version}</option>)}
        </select></label>}
      <div className="risk-result">
        {release && <Evaluation key={release.model_version} release={release} />}
        <ResearchEvidence available={state.available} />
      </div>
    </main>
  </>
}
