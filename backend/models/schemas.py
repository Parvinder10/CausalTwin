from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class VariableSpec(BaseModel):
    name: str
    label: str
    unit: str = ""
    category: Literal["control", "sensor", "environment", "event", "target"]
    controllable: bool = False
    min_val: float
    max_val: float
    nominal_val: float
    cost_weight: float = 1.0
    description: str = ""


class CausalEdge(BaseModel):
    source: str
    target: str
    weight: float = Field(..., description="Standardized causal effect strength (-1..1+)")
    raw_slope: float = Field(0.0, description="Unstandardized local slope")
    partial_corr: float = 0.0
    p_value: float = 0.0
    lag: int = 0
    bootstrap_stability: float = Field(1.0, ge=0.0, le=1.0)
    direction_confidence: float = Field(1.0, ge=0.0, le=1.0)
    status: Literal["stable", "new", "strengthened", "weakened"] = "stable"


class CausalGraphSnapshot(BaseModel):
    nodes: List[VariableSpec]
    edges: List[CausalEdge]
    removed_edges: List[str] = Field(default_factory=list)
    topological_order: List[str]
    discovery_method: str = "PC-Stable + Temporal Lag + Bootstrap"
    sample_count: int
    avg_edge_stability: float
    graph_version: int


class CorrelationVsCausationItem(BaseModel):
    variable: str
    label: str
    unit: str
    controllable: bool
    pearson_corr: float
    ml_importance: float
    causal_ate_1sd: float
    local_causal_sensitivity: float
    classification: Literal[
        "true_root_lever",
        "causal_mediator",
        "exogenous_driver",
        "spurious_confounded",
        "downstream_symptom",
        "target",
    ]
    explanation: str


class TelemetryEvent(BaseModel):
    id: str
    timestamp: str
    tick: int
    event_type: str
    severity: Literal["info", "warning", "critical", "intervention"]
    variable: Optional[str] = None
    message: str
    delta_value: Optional[float] = None


class DownstreamNodeImpact(BaseModel):
    variable: str
    label: str
    unit: str
    baseline_value: float
    predicted_value: float
    delta: float
    delta_pct: float
    ci_low: float
    ci_high: float
    intervened: bool = False


class WhatIfRequest(BaseModel):
    interventions: Dict[str, float] = Field(
        ..., description="Mapping of variable_name -> target value under do(X=val)"
    )
    use_current_state: bool = True
    reference_state: Optional[Dict[str, float]] = None
    scenario_id: Optional[str] = None


class WhatIfResponse(BaseModel):
    interventions: Dict[str, float]
    baseline_failure_prob: float
    predicted_failure_prob: float
    failure_prob_delta: float
    relative_risk_reduction_pct: float
    ci_low: float
    ci_high: float
    downstream_impacts: List[DownstreamNodeImpact]
    causal_paths_activated: List[List[str]]
    confidence_score: float
    explanation: str


class InterventionAction(BaseModel):
    variable: str
    label: str
    unit: str
    current_value: float
    recommended_value: float
    delta: float
    delta_pct: float


class SpuriousContrast(BaseModel):
    variable: str
    label: str
    pearson_corr: float
    attempted_delta_pct: float
    predicted_failure_reduction_pct: float
    reason: str


class RefutationTestResult(BaseModel):
    name: str
    method: str
    passed: bool
    metric_value: float
    threshold_note: str


class ConfidenceReport(BaseModel):
    overall_confidence: float
    identifiability_status: str
    backdoor_adjustment_note: str
    structural_r2_along_path: float
    edge_stability_min: float
    placebo_refutation_passed: bool
    placebo_effect_residual: float
    refutation_suite: List[RefutationTestResult] = Field(default_factory=list)


class ParetoPoint(BaseModel):
    variable: str
    label: str
    unit: str
    target_value: float
    effort_pct: float
    predicted_failure_prob: float
    risk_reduction_pct: float
    meets_threshold: bool


class ParetoFrontierResponse(BaseModel):
    baseline_failure_prob: float
    target_threshold: float
    curves: Dict[str, List[ParetoPoint]]


class CounterfactualTimelineRequest(BaseModel):
    interventions: Dict[str, float]
    lookback_ticks: int = Field(default=35, ge=5, le=80)
    scenario_id: Optional[str] = None


class CounterfactualTimelinePoint(BaseModel):
    tick: int
    ts: str
    actual_prob: float
    counterfactual_prob: float
    ci_low: float
    ci_high: float


class CounterfactualTimelineResponse(BaseModel):
    interventions: Dict[str, float]
    points: List[CounterfactualTimelinePoint]
    avg_risk_reduction_pct: float
    peak_risk_avoided_pct: float
    ticks_saved_from_critical: int


class InterventionRecommendation(BaseModel):
    status: Literal["optimal_found", "partial_mitigation", "healthy_no_action", "no_controllable_lever"]
    current_failure_prob: float
    predicted_failure_prob: float
    absolute_risk_reduction: float
    relative_risk_reduction_pct: float
    target_threshold: float
    actions: List[InterventionAction]
    spurious_contrast: Optional[SpuriousContrast] = None
    downstream_impacts: List[DownstreamNodeImpact]
    causal_paths: List[List[str]]
    confidence: ConfidenceReport
    headline: str
    detailed_explanation: str


class ScenarioSummary(BaseModel):
    id: str
    name: str
    domain: str
    description: str
    failure_node: str
    variables_count: int


class TwinStatePayload(BaseModel):
    scenario_id: str
    scenario_name: str
    domain: str
    tick: int
    timestamp: str
    streaming: bool
    failure_prob: float
    observational_ml_risk: float
    failure_status: Literal["nominal", "elevated", "critical"]
    current_values: Dict[str, float]
    active_interventions: Dict[str, float]
    history: List[Dict[str, Any]]
    events: List[TelemetryEvent]
    causal_graph: CausalGraphSnapshot
    correlation_vs_causation: List[CorrelationVsCausationItem]
    recommendation: InterventionRecommendation


class FaultInjectionRequest(BaseModel):
    fault_type: str = "thermal_cascade"
    magnitude: float = 1.0
    scenario_id: Optional[str] = None


class ApplyInterventionRequest(BaseModel):
    interventions: Dict[str, float]
    scenario_id: Optional[str] = None


class ScenarioOptionalRequest(BaseModel):
    scenario_id: Optional[str] = None


class ScenarioSwitchRequest(BaseModel):
    scenario_id: str


class CsvUploadResponse(BaseModel):
    scenario_id: str
    scenario_name: str
    rows_ingested: int
    variables: List[VariableSpec]
    causal_graph: CausalGraphSnapshot
    correlation_vs_causation: List[CorrelationVsCausationItem]
    recommendation: InterventionRecommendation
