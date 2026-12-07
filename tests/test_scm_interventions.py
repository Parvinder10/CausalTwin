import numpy as np

from backend.causal.correlation import analyze_correlation_vs_causation
from backend.causal.discovery import discover_causal_graph
from backend.causal.optimizer import recommend_minimum_intervention, run_what_if_simulation
from backend.causal.scm import StructuralCausalModel
from backend.twin.scenarios import SCENARIOS, generate_initial_history


def test_what_if_and_minimum_intervention_mitigate_fault():
    sc = SCENARIOS["manufacturing_cnc"]
    df = generate_initial_history(sc, n_rows=220, seed=42)
    # Simulate fault escalation steps
    rng = np.random.default_rng(7)
    curr = df.iloc[-1].to_dict()
    for _ in range(10):
        curr, _ = sc.step(rng, curr, overrides={}, fault_mode="thermal_cascade", fault_magnitude=1.2)

    assert curr["failure_prob"] > 0.50

    graph = discover_causal_graph(df, sc.specs, sc.target_node, alpha=0.01, bootstrap_samples=10)
    scm = StructuralCausalModel(graph=graph, df=df, target_node=sc.target_node)
    corr_items, _ = analyze_correlation_vs_causation(df, scm, sc.specs, sc.target_node, curr)

    rec = recommend_minimum_intervention(
        scm=scm,
        df=df,
        specs=sc.specs,
        current_state=curr,
        corr_items=corr_items,
        target_threshold=0.15,
    )

    assert rec.status in ("optimal_found", "partial_mitigation")
    assert len(rec.actions) >= 1
    assert rec.predicted_failure_prob < rec.current_failure_prob - 0.25
    assert rec.relative_risk_reduction_pct > 40.0
    assert rec.confidence.overall_confidence > 0.45
    assert len(rec.confidence.refutation_suite) == 3
    assert rec.spurious_contrast is not None
    assert abs(rec.spurious_contrast.predicted_failure_reduction_pct) < 5.0

    # Verify what-if matches recommendation
    iv = {a.variable: a.recommended_value for a in rec.actions}
    wi = run_what_if_simulation(scm, df, curr, iv)
    assert wi.predicted_failure_prob <= curr["failure_prob"] - 0.25
    assert len(wi.causal_paths_activated) >= 1
