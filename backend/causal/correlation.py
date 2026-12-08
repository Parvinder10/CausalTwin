from __future__ import annotations

from typing import Dict, List, Tuple

import networkx as nx
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor

from backend.causal.scm import StructuralCausalModel
from backend.models.schemas import CorrelationVsCausationItem, VariableSpec


def analyze_correlation_vs_causation(
    df: pd.DataFrame,
    scm: StructuralCausalModel,
    specs: List[VariableSpec],
    target_node: str,
    current_state: Dict[str, float],
) -> Tuple[List[CorrelationVsCausationItem], float]:
    """Compare observational correlation & ML feature importance against true causal do-ATE.
    Also returns the conventional observational ML failure probability prediction."""
    features = [s.name for s in specs if s.name != target_node and s.name in df.columns]
    clean = df[features + [target_node]].dropna() if target_node in df.columns else pd.DataFrame()
    spec_map = {s.name: s for s in specs}

    if len(clean) < 15 or not features:
        obs_risk = float(current_state.get(target_node, 0.0))
        return [], obs_risk

    X = clean[features].to_numpy(dtype=float)
    y = clean[target_node].to_numpy(dtype=float)

    # Conventional ML predictor (RandomForest) — learns pure correlation without causal structure
    rf = RandomForestRegressor(n_estimators=40, max_depth=5, random_state=42)
    rf.fit(X, y)
    importances = rf.feature_importances_
    x_curr = np.array([[float(current_state.get(f, 0.0)) for f in features]], dtype=float)
    obs_ml_risk = float(np.clip(rf.predict(x_curr)[0], 0.001, 0.999))

    items: List[CorrelationVsCausationItem] = []
    for idx, feat in enumerate(features):
        spec = spec_map[feat]
        col = clean[feat].to_numpy(dtype=float)
        if np.std(col) < 1e-9 or np.std(y) < 1e-9:
            pearson_r = 0.0
        else:
            pearson_r = float(np.corrcoef(col, y)[0, 1])
            if np.isnan(pearson_r):
                pearson_r = 0.0

        ml_imp = float(importances[idx])
        ate_1sd = scm.compute_causal_ate_1sd(clean, feat)

        # Local causal sensitivity for a +5% shift from current value
        curr_val = float(current_state.get(feat, spec.nominal_val))
        step = max(abs(curr_val) * 0.05, scm.mechanisms[feat].std * 0.15)
        hi = float(np.clip(curr_val + step, spec.min_val, spec.max_val))
        lo = float(np.clip(curr_val - step, spec.min_val, spec.max_val))
        f_hi = scm._fast_counterfactual_target(current_state, {feat: hi})
        f_lo = scm._fast_counterfactual_target(current_state, {feat: lo})
        local_sens = float((f_hi - f_lo) / 2.0)

        has_path = (
            feat in scm.nx_graph
            and target_node in scm.nx_graph
            and nx.has_path(scm.nx_graph, feat, target_node)
        )
        direct_parent = (
            feat in scm.nx_graph
            and target_node in scm.nx_graph
            and scm.nx_graph.has_edge(feat, target_node)
        )

        # Classify variable causal role
        if not has_path or (abs(ate_1sd) < 0.008 and not direct_parent):
            # Check if it's a descendant of a common cause / ancestor
            is_symptom = abs(pearson_r) > 0.25 or ml_imp > 0.06
            classification = "downstream_symptom" if is_symptom else "spurious_confounded"
            if is_symptom:
                explanation = (
                    f"Correlated (r={pearson_r:+.2f}, ML imp={ml_imp:.0%}) but intervening on "
                    f"{spec.label} has negligible causal effect (ATE={ate_1sd:+.3f}) — "
                    f"driven by an upstream common cause or downstream symptom."
                )
            else:
                explanation = (
                    f"No active causal path to failure (r={pearson_r:+.2f}, ATE={ate_1sd:+.3f})."
                )
        elif spec.controllable:
            classification = "true_root_lever"
            direction_word = "Reducing" if ate_1sd > 0 else "Increasing"
            explanation = (
                f"Actionable causal lever: {direction_word} {spec.label} causally shifts failure "
                f"risk (1σ do-ATE={ate_1sd:+.3f}, local sensitivity={local_sens:+.3f})."
            )
        elif spec.category in ("environment", "event"):
            classification = "exogenous_driver"
            explanation = (
                f"External driver (do-ATE={ate_1sd:+.3f}) influencing downstream system stress; "
                f"mitigate via controllable levers."
            )
        else:
            classification = "causal_mediator"
            explanation = (
                f"Intermediate physical mediator along causal path to failure "
                f"(do-ATE={ate_1sd:+.3f}, r={pearson_r:+.2f})."
            )

        items.append(
            CorrelationVsCausationItem(
                variable=feat,
                label=spec.label,
                unit=spec.unit,
                controllable=spec.controllable,
                pearson_corr=round(pearson_r, 3),
                ml_importance=round(ml_imp, 3),
                causal_ate_1sd=round(ate_1sd, 4),
                local_causal_sensitivity=round(local_sens, 4),
                classification=classification,
                explanation=explanation,
            )
        )

    # Sort putting true root levers and high-gap spurious correlations first
    items.sort(key=lambda it: (abs(it.causal_ate_1sd) + 0.35 * abs(it.pearson_corr)), reverse=True)
    return items, round(obs_ml_risk, 4)
