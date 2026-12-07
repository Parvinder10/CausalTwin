export type VariableCategory = 'control' | 'sensor' | 'environment' | 'event' | 'target'

export interface VariableSpec {
  name: string
  label: string
  unit: string
  category: VariableCategory
  controllable: boolean
  min_val: number
  max_val: number
  nominal_val: number
  cost_weight: number
  description: string
}

export interface CausalEdge {
  source: string
  target: string
  weight: number
  raw_slope: number
  partial_corr: number
  p_value: number
  lag: number
  bootstrap_stability: number
  direction_confidence: number
  status: 'stable' | 'new' | 'strengthened' | 'weakened'
}

export interface CausalGraphSnapshot {
  nodes: VariableSpec[]
  edges: CausalEdge[]
  removed_edges: string[]
  topological_order: string[]
  discovery_method: string
  sample_count: number
  avg_edge_stability: number
  graph_version: number
}

export interface CorrelationVsCausationItem {
  variable: string
  label: string
  unit: string
  controllable: boolean
  pearson_corr: number
  ml_importance: number
  causal_ate_1sd: number
  local_causal_sensitivity: number
  classification:
    | 'true_root_lever'
    | 'causal_mediator'
    | 'exogenous_driver'
    | 'spurious_confounded'
    | 'downstream_symptom'
    | 'target'
  explanation: string
}

export interface TelemetryEvent {
  id: string
  timestamp: string
  tick: number
  event_type: string
  severity: 'info' | 'warning' | 'critical' | 'intervention'
  variable?: string
  message: string
  delta_value?: number
}

export interface DownstreamNodeImpact {
  variable: string
  label: string
  unit: string
  baseline_value: number
  predicted_value: number
  delta: number
  delta_pct: number
  ci_low: number
  ci_high: number
  intervened: boolean
}

export interface WhatIfResponse {
  interventions: Record<string, number>
  baseline_failure_prob: number
  predicted_failure_prob: number
  failure_prob_delta: number
  relative_risk_reduction_pct: number
  ci_low: number
  ci_high: number
  downstream_impacts: DownstreamNodeImpact[]
  causal_paths_activated: string[][]
  confidence_score: number
  explanation: string
}

export interface InterventionAction {
  variable: string
  label: string
  unit: string
  current_value: number
  recommended_value: number
  delta: number
  delta_pct: number
}

export interface SpuriousContrast {
  variable: string
  label: string
  pearson_corr: number
  attempted_delta_pct: number
  predicted_failure_reduction_pct: number
  reason: string
}

export interface RefutationTestResult {
  name: string
  method: string
  passed: boolean
  metric_value: number
  threshold_note: string
}

export interface ConfidenceReport {
  overall_confidence: number
  identifiability_status: string
  backdoor_adjustment_note: string
  structural_r2_along_path: number
  edge_stability_min: number
  placebo_refutation_passed: boolean
  placebo_effect_residual: number
  refutation_suite?: RefutationTestResult[]
}

export interface ParetoPoint {
  variable: string
  label: string
  unit: string
  target_value: number
  effort_pct: number
  predicted_failure_prob: number
  risk_reduction_pct: number
  meets_threshold: boolean
}

export interface ParetoFrontierResponse {
  baseline_failure_prob: number
  target_threshold: number
  curves: Record<string, ParetoPoint[]>
}

export interface CounterfactualTimelinePoint {
  tick: number
  ts: string
  actual_prob: number
  counterfactual_prob: number
  ci_low: number
  ci_high: number
}

export interface CounterfactualTimelineResponse {
  interventions: Record<string, number>
  points: CounterfactualTimelinePoint[]
  avg_risk_reduction_pct: number
  peak_risk_avoided_pct: number
  ticks_saved_from_critical: number
}

export interface InterventionRecommendation {
  status: 'optimal_found' | 'partial_mitigation' | 'healthy_no_action' | 'no_controllable_lever'
  current_failure_prob: number
  predicted_failure_prob: number
  absolute_risk_reduction: number
  relative_risk_reduction_pct: number
  target_threshold: number
  actions: InterventionAction[]
  spurious_contrast: SpuriousContrast | null
  downstream_impacts: DownstreamNodeImpact[]
  causal_paths: string[][]
  confidence: ConfidenceReport
  headline: string
  detailed_explanation: string
}

export interface ScenarioSummary {
  id: string
  name: string
  domain: string
  description: string
  failure_node: string
  variables_count: number
}

export interface TwinStatePayload {
  scenario_id: string
  scenario_name: string
  domain: string
  tick: number
  timestamp: string
  streaming: boolean
  failure_prob: number
  observational_ml_risk: number
  failure_status: 'nominal' | 'elevated' | 'critical'
  current_values: Record<string, number>
  active_interventions: Record<string, number>
  history: Array<Record<string, number | string>>
  events: TelemetryEvent[]
  causal_graph: CausalGraphSnapshot
  correlation_vs_causation: CorrelationVsCausationItem[]
  recommendation: InterventionRecommendation
}
