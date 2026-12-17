import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { classes, fixed, mlApi, riskClass, type Prediction } from '../../services/ml'

export function ExperimentalPrediction({ analysisId }: { analysisId: string }) {
  const [request, setRequest] = useState(0)
  const [state, setState] = useState<{ result?: Prediction; message?: string; loading?: boolean }>({})

  useEffect(() => {
    if (!request) return
    const control = new AbortController()
    mlApi.predict(analysisId, control.signal).then((result) => {
      if (!control.signal.aborted) setState({ result })
    }).catch((error: unknown) => {
      if (!control.signal.aborted) setState({ message: error instanceof Error ? error.message : 'Prediction unavailable.' })
    })
    return () => control.abort()
  }, [analysisId, request])

  const result = state.result
  return <section className="workspace-panel schema-panel" aria-labelledby="experimental-prediction">
    <div className="risk-section-header">
      <div><p className="section-kicker">Experimental · synthetic scenarios</p>
        <h2 id="experimental-prediction">ML risk classification</h2></div>
      <Link className="button button-outline button-small" to="/workspace/models">Model evaluation</Link>
    </div>
    <p>Classifies schema features against authored PostgreSQL rollout scenarios.</p>
    {state.message && <p role="status">{state.message}</p>}
    {state.loading && <p role="status">Requesting model prediction…</p>}
    {!result && <button className="button button-outline button-small" disabled={state.loading} onClick={() => {
      setState({ loading: true })
      setRequest((previous) => previous + 1)
    }}>Get experimental prediction</button>}
    {result && <>
      <h3>{riskClass(result.predicted_class)}</h3>
      <p className="schema-source">{result.model_version} · {result.feature_schema}</p>
      <dl className="risk-feature-list">{classes.map((label) =>
        <div key={label}><dt>{riskClass(label)} score</dt><dd>{fixed(result.scores[label])}</dd></div>)}</dl>
      <details className="schema-notes"><summary>Prediction explanation</summary>
        <p>Permutation Shapley estimates show how features raise or lower the selected class score from a baseline of {fixed(result.baseline_score)}.</p>
        {!result.contributions.length && <p>No feature moved the selected class score from its baseline.</p>}
        <ul>{result.contributions.map((item) => <li key={item.feature}>
          {item.feature.replaceAll('_', ' ')} ({item.value}) · {item.contribution > 0 ? '+' : ''}{fixed(item.contribution)}
        </li>)}</ul>
      </details>
      {result.outside_training_range.length > 0 && <p>Outside the observed development range for {result.outside_training_range.map((name) => name.replaceAll('_', ' ')).join(', ')}.</p>}
      <details className="schema-notes" open><summary>Model limitations</summary><ul>
        {result.limitations.map((line) => <li key={line}>{line}</li>)}
      </ul></details>
    </>}
  </section>
}
