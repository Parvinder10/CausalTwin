from backend.causal.correlation import analyze_correlation_vs_causation
from backend.causal.discovery import discover_causal_graph
from backend.causal.scm import StructuralCausalModel
from backend.twin.scenarios import SCENARIOS, generate_initial_history


def test_pc_discovery_recovers_dag_and_rejects_symptom_causation():
    sc = SCENARIOS["manufacturing_cnc"]
    df = generate_initial_history(sc, n_rows=220, seed=42)
    graph = discover_causal_graph(
        df=df,
        specs=sc.specs,
        target_node=sc.target_node,
        alpha=0.01,
        bootstrap_samples=12,
    )

    edge_pairs = {(e.source, e.target) for e in graph.edges}
    assert len(graph.edges) >= 4
    assert ("bearing_temp", "failure_prob") in edge_pairs
    # Downstream symptom acoustic_db must NOT be discovered as causing failure_prob or bearing_temp
    assert ("acoustic_db", "failure_prob") not in edge_pairs
    assert ("vibration_rms", "failure_prob") not in edge_pairs
    assert graph.avg_edge_stability >= 0.5


def test_correlation_vs_causation_separates_symptom_from_root_lever():
    sc = SCENARIOS["manufacturing_cnc"]
    df = generate_initial_history(sc, n_rows=220, seed=42)
    graph = discover_causal_graph(df, sc.specs, sc.target_node, alpha=0.01, bootstrap_samples=10)
    scm = StructuralCausalModel(graph=graph, df=df, target_node=sc.target_node)

    curr = df.iloc[-1].to_dict()
    items, ml_risk = analyze_correlation_vs_causation(df, scm, sc.specs, sc.target_node, curr)
    by_name = {item.variable: item for item in items}

    assert 0.0 < ml_risk < 1.0
    # acoustic_db & vibration_rms should be correlated, yet have ~0 causal ATE
    assert abs(by_name["acoustic_db"].pearson_corr) > 0.35
    assert abs(by_name["acoustic_db"].causal_ate_1sd) < 0.02
    assert by_name["acoustic_db"].classification in ("downstream_symptom", "spurious_confounded")

    # coolant_flow and spindle_rpm must be identified as actionable true_root_lever
    assert by_name["coolant_flow"].classification == "true_root_lever"
    assert by_name["coolant_flow"].causal_ate_1sd < -0.02
    assert by_name["spindle_rpm"].classification == "true_root_lever"
    assert by_name["spindle_rpm"].causal_ate_1sd > 0.02
