export const classes = ['low', 'medium', 'high'] as const
export type RiskClass = typeof classes[number]
export const riskClass = (label: RiskClass) => `${label[0].toUpperCase()}${label.slice(1)} risk`
export const fixed = (value: number | null | undefined) => value == null ? 'Unavailable' : value.toFixed(3)

type ClassMetrics = {
  precision: number | null; recall: number | null; f1: number | null; support: number
  average_precision: number | null; roc_auc: number | null
}
export type Metrics = {
  accuracy: number; macro_precision: number; macro_recall: number; macro_f1: number; brier: number
  macro_average_precision: number | null; macro_roc_auc: number | null
  confusion: number[][]; classes: Record<RiskClass, ClassMetrics>
}
type Candidate = { validation: Metrics; test: Metrics; cv_macro_f1: number; cv_std: number }
export type Release = {
  model_version: string; dataset_version: string; feature_schema: string; trained_at: string; status: 'experimental'
  selected: string; configuration: Record<string, unknown>; selection_rationale: string; models: Record<string, Candidate>
  importance: { feature: string; mean_absolute: number; by_class: Record<RiskClass, number> }[]
  limitations: string[]; provenance: Record<string, number>; class_distribution: Record<RiskClass, number>
}
type Registry = { available: boolean; releases: Release[]; message: string }
export type Prediction = {
  status: 'experimental'; model_version: string; feature_schema: string; dataset_version: string; predicted_class: RiskClass
  score_kind: 'uncalibrated_scenario_score'; scores: Record<RiskClass, number>; baseline_score: number
  contributions: { feature: string; value: number; contribution: number }[]; outside_training_range: string[]; limitations: string[]
}

async function read<T>(path: string, signal?: AbortSignal): Promise<T> {
  const timeout = AbortSignal.timeout(25_000)
  const response = await fetch(`/api/v1/ml${path}`, {
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout, cache: 'no-store', credentials: 'same-origin',
  })
  const body = await response.json().catch(() => null)
  if (!response.ok || !body) {
    throw new Error(typeof body?.detail?.message === 'string' ? body.detail.message : 'The model service could not complete the request.')
  }
  return body
}

export const mlApi = {
  models: (signal: AbortSignal) => read<Registry>('/models', signal),
  predict: (id: string, signal: AbortSignal) => read<Prediction>(`/analyses/${id}/prediction`, signal),
}
