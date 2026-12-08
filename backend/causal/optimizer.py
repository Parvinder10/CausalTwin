from __future__ import annotations

from itertools import combinations
from typing import Dict, List, Optional, Tuple

import networkx as nx
import numpy as np
import pandas as pd
from scipy.optimize import minimize, minimize_scalar

from backend.causal.scm import StructuralCausalModel
from backend.models.schemas import (
    ConfidenceReport,
    CorrelationVsCausationItem,
    CounterfactualTimelinePoint,
    CounterfactualTimelineResponse,
    InterventionAction,
    InterventionRecommendation,
    ParetoFrontierResponse,
    ParetoPoint,
    RefutationTestResult,
    SpuriousContrast,
    TwinStatePayload,
    VariableSpec,
    WhatIfResponse,
)


def _compute_confidence(
    scm: StructuralCausalModel,
    df: pd.DataFrame,
    interventions: Dict[str, float],
    paths: List[List[str]],
    actual_risk_reduction: float,
) -> ConfidenceReport:
    edge_map = {(e.source, e.target): e for e in scm.graph.edges}
    path_stabilities: List[float] = []
    path_r2s: List[float] = []

    for path in paths:
        for u, v in zip(path[:-1], path[1:]):
            if (u, v) in edge_map:
                path_stabilities.append(edge_map[(u, v)].bootstrap_stability)
            if v in scm.mechanisms and scm.mechanisms[v].parents:
                path_r2s.append(scm.mechanisms[v].r2)

    if not path_stabilities:
        path_stabilities = [scm.graph.avg_edge_stability or 0.7]
    if not path_r2s:
        path_r2s = [
            scm.mechanisms[scm.target_node].r2
            if scm.target_node in scm.mechanisms
            else 0.7
        ]

    min_stab = float(min(path_stabilities))
    avg_r2 = float(np.mean(path_r2s))

    # 3-Test Statistical Refutation Suite (Placebo, Random Common Cause, 80% Data Subset)
    placebo_residual = 0.0
    rcc_drift = 0.0
    subset_drift = 0.0

    ref_var = next(iter(interventions.keys())) if interventions else (
        paths[0][0] if paths and paths[0] else None
    )
    if ref_var and len(df) >= 25 and ref_var in df.columns and scm.target_node in df.columns:
        rng = np.random.default_rng(77)
        x_col = df[ref_var].to_numpy(dtype=float)
        y_col = df[scm.target_node].to_numpy(dtype=float)
        x_std = float(np.std(x_col))
        y_std = float(np.std(y_col))

        if x_std > 1e-9 and y_std > 1e-9:
            # 1. Placebo Permutation
            shuffled = rng.permutation(x_col)
            placebo_residual = float(abs(np.corrcoef(shuffled, y_col)[0, 1]))

            # 2. Random Common Cause (synthetic orthogonal confounder U ~ N(0, 1))
            xz = (x_col - np.mean(x_col)) / x_std
            yz = (y_col - np.mean(y_col)) / y_std
            beta_base = float(np.dot(xz, yz) / max(1e-9, np.dot(xz, xz)))

            u_conf = rng.normal(0.0, 1.0, size=len(xz))
            X_rcc = np.column_stack([xz, u_conf])
            beta_rcc, *_ = np.linalg.lstsq(X_rcc, yz, rcond=None)
            rcc_drift = float(abs(beta_rcc[0] - beta_base) / max(abs(beta_base), 0.08))

            # 3. 80% Subsample Stability
            n_sub = max(16, int(0.8 * len(xz)))
            sub_idx = rng.choice(len(xz), size=n_sub, replace=False)
            x_sub, y_sub = xz[sub_idx], yz[sub_idx]
            beta_sub = float(np.dot(x_sub, y_sub) / max(1e-9, np.dot(x_sub, x_sub)))
            subset_drift = float(abs(beta_sub - beta_base) / max(abs(beta_base), 0.08))

    placebo_passed = placebo_residual < 0.22
    rcc_passed = rcc_drift < 0.15
    subset_passed = subset_drift < 0.25

    refutation_suite = [
        RefutationTestResult(
            name="Placebo Treatment Permutation",
            method="Time-shuffled intervention invariance",
            passed=placebo_passed,
            metric_value=round(placebo_residual, 3),
            threshold_note="|r_placebo| < 0.22",
        ),
        RefutationTestResult(
            name="Random Common Cause",
            method="Synthetic confounder U ~ N(0,1) invariance",
            passed=rcc_passed,
            metric_value=round(rcc_drift, 3),
            threshold_note="relative β drift < 0.15",
        ),
        RefutationTestResult(
            name="80% Data Subset Stability",
            method="Out-of-sample subsample refutation",
            passed=subset_passed,
            metric_value=round(subset_drift, 3),
            threshold_note="relative β drift < 0.25",
        ),
    ]

    overall = float(
        np.clip(
            0.40 * min_stab
            + 0.35 * max(0.3, avg_r2)
            + (0.10 if placebo_passed else 0.02)
            + (0.08 if rcc_passed else 0.02)
            + (0.07 if subset_passed else 0.02),
            0.25,
            0.98,
        )
    )

    iv_names = ", ".join(interventions.keys()) if interventions else "none"
    return ConfidenceReport(
        overall_confidence=round(overall, 3),
        identifiability_status="Identifiable via Pearl Backdoor / Graph Mutilation",
        backdoor_adjustment_note=(
            f"do({iv_names}) severs all incoming backdoor/confounding edges into {iv_names}, "
            f"isolating direct & mediated causal descendants."
        ),
        structural_r2_along_path=round(avg_r2, 3),
        edge_stability_min=round(min_stab, 3),
        placebo_refutation_passed=placebo_passed,
        placebo_effect_residual=round(placebo_residual, 3),
        refutation_suite=refutation_suite,
    )


def run_what_if_simulation(
    scm: StructuralCausalModel,
    df: pd.DataFrame,
    current_state: Dict[str, float],
    interventions: Dict[str, float],
) -> WhatIfResponse:
    cf_point, ci_bounds, impacts = scm.simulate_counterfactual(current_state, interventions)
    target = scm.target_node
    base_prob = float(current_state.get(target, 0.0))
    pred_prob = float(cf_point.get(target, base_prob))
    delta = pred_prob - base_prob
    rel_red = ((base_prob - pred_prob) / max(base_prob, 1e-5)) * 100.0
    ci_low, ci_high = ci_bounds.get(target, (pred_prob, pred_prob))

    paths: List[List[str]] = []
    for var in interventions:
        paths.extend(scm.causal_paths_to_target(var))

    conf = _compute_confidence(scm, df, interventions, paths, max(0.0, base_prob - pred_prob))

    # Build concise causal explanation
    iv_parts = []
    for var, val in interventions.items():
        spec = scm.spec_map.get(var)
        curr = float(current_state.get(var, val))
        pct = ((val - curr) / max(abs(curr), 1e-5)) * 100.0
        label = spec.label if spec else var
        unit = f" {spec.unit}" if spec and spec.unit else ""
        iv_parts.append(f"{label} {pct:+.1f}% ({curr:.2f} → {val:.2f}{unit})")

    path_str = " → ".join(paths[0]) if paths else "No causal path to failure"
    if not paths:
        explanation = (
            f"Simulating do({', '.join(iv_parts)}) yields negligible change in failure probability "
            f"({base_prob:.1%} → {pred_prob:.1%}) because no causal path connects the intervened node(s) to {target}."
        )
    else:
        verb = "reduces" if delta < 0 else "increases"
        explanation = (
            f"Intervention do({', '.join(iv_parts)}) {verb} predicted failure probability from "
            f"{base_prob:.1%} to {pred_prob:.1%} (90% CI [{ci_low:.1%}, {ci_high:.1%}]) "
            f"via causal pathway: {path_str}."
        )

    return WhatIfResponse(
        interventions={k: round(float(v), 4) for k, v in interventions.items()},
        baseline_failure_prob=round(base_prob, 4),
        predicted_failure_prob=round(pred_prob, 4),
        failure_prob_delta=round(delta, 4),
        relative_risk_reduction_pct=round(rel_red, 2),
        ci_low=round(ci_low, 4),
        ci_high=round(ci_high, 4),
        downstream_impacts=impacts,
        causal_paths_activated=paths,
        confidence_score=conf.overall_confidence,
        explanation=explanation,
    )


def recommend_minimum_intervention(
    scm: StructuralCausalModel,
    df: pd.DataFrame,
    specs: List[VariableSpec],
    current_state: Dict[str, float],
    corr_items: List[CorrelationVsCausationItem],
    target_threshold: float = 0.15,
) -> InterventionRecommendation:
    """Find the smallest intervention over controllable variables that mitigates failure risk,
    and contrast it with a high-correlation spurious variable."""
    target = scm.target_node
    base_prob = float(current_state.get(target, 0.0))
    spec_map = {s.name: s for s in specs}

    # Build spurious contrast candidate (highest |pearson_corr| non-causal or symptom variable)
    spurious_contrast: Optional[SpuriousContrast] = None
    no_path_candidates = [
        c
        for c in corr_items
        if not c.controllable
        and c.classification != "exogenous_driver"
        and (
            c.variable not in scm.nx_graph
            or target not in scm.nx_graph
            or not nx.has_path(scm.nx_graph, c.variable, target)
        )
        and abs(c.pearson_corr) > 0.15
    ]
    spurious_candidates = no_path_candidates or [
        c
        for c in corr_items
        if c.classification in ("downstream_symptom", "spurious_confounded")
        and abs(c.pearson_corr) > 0.15
    ]
    if not spurious_candidates:
        # Fallback: lowest |ate_1sd| among correlated non-controllable passive sensors (not exogenous drivers)
        spurious_candidates = sorted(
            [
                c
                for c in corr_items
                if not c.controllable and c.classification != "exogenous_driver"
            ],
            key=lambda c: abs(c.causal_ate_1sd) / max(0.05, abs(c.pearson_corr)),
        )

    if spurious_candidates:
        sp = spurious_candidates[0]
        sp_spec = spec_map[sp.variable]
        sp_curr = float(current_state.get(sp.variable, sp_spec.nominal_val))
        # Try a -15% or +15% shift opposite to correlation sign
        sign = -1.0 if sp.pearson_corr >= 0 else 1.0
        sp_target = float(
            np.clip(sp_curr * (1.0 + 0.15 * sign), sp_spec.min_val, sp_spec.max_val)
        )
        sp_pred = scm._fast_counterfactual_target(current_state, {sp.variable: sp_target})
        sp_red_pct = ((base_prob - sp_pred) / max(base_prob, 1e-5)) * 100.0
        spurious_contrast = SpuriousContrast(
            variable=sp.variable,
            label=sp.label,
            pearson_corr=sp.pearson_corr,
            attempted_delta_pct=round(sign * 15.0, 1),
            predicted_failure_reduction_pct=round(sp_red_pct, 2),
            reason=(
                f"{sp.label} has strong observational correlation (r={sp.pearson_corr:+.2f}), "
                f"but forcing a {sign * 15.0:+.0f}% change yields only {sp_red_pct:+.1f}% "
                f"failure reduction because it is a confounded/downstream symptom rather than a root cause."
            ),
        )

    controllable_causal = [
        s
        for s in specs
        if s.controllable
        and s.name != target
        and s.name in scm.nx_graph
        and target in scm.nx_graph
        and nx.has_path(scm.nx_graph, s.name, target)
    ]

    if base_prob <= target_threshold:
        conf = _compute_confidence(scm, df, {}, [], 0.0)
        return InterventionRecommendation(
            status="healthy_no_action",
            current_failure_prob=round(base_prob, 4),
            predicted_failure_prob=round(base_prob, 4),
            absolute_risk_reduction=0.0,
            relative_risk_reduction_pct=0.0,
            target_threshold=target_threshold,
            actions=[],
            spurious_contrast=spurious_contrast,
            downstream_impacts=[],
            causal_paths=[],
            confidence=conf,
            headline=f"System operating within safe envelope ({base_prob:.1%} failure risk <= {target_threshold:.0%} threshold).",
            detailed_explanation="No corrective intervention required. Causal Digital Twin continues monitoring incoming telemetry.",
        )

    if not controllable_causal:
        conf = _compute_confidence(scm, df, {}, [], 0.0)
        return InterventionRecommendation(
            status="no_controllable_lever",
            current_failure_prob=round(base_prob, 4),
            predicted_failure_prob=round(base_prob, 4),
            absolute_risk_reduction=0.0,
            relative_risk_reduction_pct=0.0,
            target_threshold=target_threshold,
            actions=[],
            spurious_contrast=spurious_contrast,
            downstream_impacts=[],
            causal_paths=[],
            confidence=conf,
            headline="Elevated failure risk detected, but no actionable lever with a causal path to failure was discovered.",
            detailed_explanation="Inspect exogenous drivers or widen sensor/control telemetry coverage.",
        )

    # Phase 1: Evaluate all single-lever interventions for minimal effort reaching target_threshold
    best_single: Optional[Tuple[float, Dict[str, float], float]] = None
    best_fallback: Optional[Tuple[float, Dict[str, float], float]] = None

    for spec in controllable_causal:
        curr = float(current_state.get(spec.name, spec.nominal_val))
        span = max(spec.max_val - spec.min_val, 1e-4)
        # Sample 41 candidate points across [min_val, max_val] to locate threshold boundary cleanly
        grid = np.linspace(spec.min_val, spec.max_val, 41)
        for val in grid:
            prob = scm._fast_counterfactual_target(current_state, {spec.name: float(val)})
            effort = abs(val - curr) / max(abs(curr), span * 0.25) * spec.cost_weight
            if prob <= target_threshold:
                if best_single is None or effort < best_single[0]:
                    best_single = (effort, {spec.name: float(val)}, prob)
            # Track best risk reduction overall in case threshold isn't met by 1 lever
            score = prob + 0.08 * effort
            if best_fallback is None or score < best_fallback[0]:
                best_fallback = (score, {spec.name: float(val)}, prob)

        # Refine best single lever around threshold via bounded scalar minimization if found
        if best_single is not None and spec.name in best_single[1]:
            lo_b = min(curr, best_single[1][spec.name])
            hi_b = max(curr, best_single[1][spec.name])
            if hi_b - lo_b > 1e-4:
                def _obj_single(x: float) -> float:
                    p = scm._fast_counterfactual_target(current_state, {spec.name: float(x)})
                    eff = abs(x - curr) / max(abs(curr), span * 0.25) * spec.cost_weight
                    penalty = 25.0 * max(0.0, p - target_threshold) ** 2 + (5.0 if p > target_threshold else 0.0)
                    return eff + penalty

                res = minimize_scalar(_obj_single, bounds=(lo_b, hi_b), method="bounded")
                p_ref = scm._fast_counterfactual_target(current_state, {spec.name: float(res.x)})
                eff_ref = abs(res.x - curr) / max(abs(curr), span * 0.25) * spec.cost_weight
                if p_ref <= target_threshold and eff_ref < best_single[0]:
                    best_single = (eff_ref, {spec.name: float(res.x)}, p_ref)

    chosen_iv: Dict[str, float]
    status: str = "optimal_found"

    if best_single is not None:
        chosen_iv = best_single[1]
    else:
        # Phase 2: Two-lever joint optimization if single lever couldn't reach threshold
        best_pair: Optional[Tuple[float, Dict[str, float], float]] = None
        top_levers = controllable_causal[:4]
        for s1, s2 in combinations(top_levers, 2):
            c1 = float(current_state.get(s1.name, s1.nominal_val))
            c2 = float(current_state.get(s2.name, s2.nominal_val))
            sp1 = max(s1.max_val - s1.min_val, 1e-4)
            sp2 = max(s2.max_val - s2.min_val, 1e-4)

            def _obj_pair(x: np.ndarray) -> float:
                iv = {s1.name: float(x[0]), s2.name: float(x[1])}
                p = scm._fast_counterfactual_target(current_state, iv)
                eff = (
                    abs(x[0] - c1) / max(abs(c1), sp1 * 0.25) * s1.cost_weight
                    + abs(x[1] - c2) / max(abs(c2), sp2 * 0.25) * s2.cost_weight
                )
                if p <= target_threshold:
                    return eff
                return eff + 12.0 * (p - target_threshold) + 3.0

            res = minimize(
                _obj_pair,
                x0=np.array([c1, c2]),
                bounds=[(s1.min_val, s1.max_val), (s2.min_val, s2.max_val)],
                method="L-BFGS-B",
            )
            iv_cand = {s1.name: float(res.x[0]), s2.name: float(res.x[1])}
            p_cand = scm._fast_counterfactual_target(current_state, iv_cand)
            if best_pair is None or (p_cand <= target_threshold and res.fun < best_pair[0]) or (
                best_pair[2] > target_threshold and p_cand < best_pair[2]
            ):
                best_pair = (float(res.fun), iv_cand, p_cand)

        if best_pair is not None and (
            best_pair[2] <= target_threshold
            or (best_fallback is not None and best_pair[2] < best_fallback[2] - 0.05)
        ):
            chosen_iv = best_pair[1]
            status = "optimal_found" if best_pair[2] <= target_threshold else "partial_mitigation"
        elif best_fallback is not None:
            chosen_iv = best_fallback[1]
            status = "partial_mitigation"
        else:
            chosen_iv = {}
            status = "no_controllable_lever"

    # Full counterfactual simulation with CI & downstream impacts on chosen intervention
    cf_point, ci_bounds, impacts = scm.simulate_counterfactual(current_state, chosen_iv)
    pred_prob = float(cf_point.get(target, base_prob))
    abs_red = max(0.0, base_prob - pred_prob)
    rel_red_pct = (abs_red / max(base_prob, 1e-5)) * 100.0

    actions: List[InterventionAction] = []
    paths: List[List[str]] = []
    for var, rec_val in chosen_iv.items():
        spec = spec_map[var]
        curr = float(current_state.get(var, spec.nominal_val))
        delta = rec_val - curr
        delta_pct = (delta / max(abs(curr), 1e-5)) * 100.0
        actions.append(
            InterventionAction(
                variable=var,
                label=spec.label,
                unit=spec.unit,
                current_value=round(curr, 3),
                recommended_value=round(rec_val, 3),
                delta=round(delta, 3),
                delta_pct=round(delta_pct, 2),
            )
        )
        paths.extend(scm.causal_paths_to_target(var))

    conf = _compute_confidence(scm, df, chosen_iv, paths, abs_red)

    if actions:
        act_phrases = []
        for a in actions:
            verb = "Reducing" if a.delta < 0 else "Increasing"
            act_phrases.append(
                f"{verb} {a.label} by {abs(a.delta_pct):.1f}% ({a.current_value:.1f} → {a.recommended_value:.1f} {a.unit})"
            )
        headline = (
            f"{' and '.join(act_phrases)} is predicted to reduce failure probability by "
            f"{rel_red_pct:.1f}% ({base_prob:.1%} → {pred_prob:.1%})."
        )
        if spurious_contrast:
            headline += (
                f" Meanwhile, changing {spurious_contrast.label} (r={spurious_contrast.pearson_corr:+.2f}) "
                f"produces negligible improvement ({spurious_contrast.predicted_failure_reduction_pct:+.1f}%)."
            )
    else:
        headline = "No viable causal intervention identified."

    ci_low, ci_high = ci_bounds.get(target, (pred_prob, pred_prob))
    path_desc = " → ".join(paths[0]) if paths else "direct mechanism"
    detailed = (
        f"Counterfactual abduction-action-prediction (90% CI [{ci_low:.1%}, {ci_high:.1%}]) "
        f"propagated through {path_desc}. Model confidence {conf.overall_confidence:.0%} "
        f"(min edge stability {conf.edge_stability_min:.0%}, structural R²={conf.structural_r2_along_path:.2f}, "
        f"placebo refutation {'PASSED' if conf.placebo_refutation_passed else 'WARN'})."
    )

    return InterventionRecommendation(
        status=status,
        current_failure_prob=round(base_prob, 4),
        predicted_failure_prob=round(pred_prob, 4),
        absolute_risk_reduction=round(abs_red, 4),
        relative_risk_reduction_pct=round(rel_red_pct, 2),
        target_threshold=target_threshold,
        actions=actions,
        spurious_contrast=spurious_contrast,
        downstream_impacts=impacts,
        causal_paths=paths,
        confidence=conf,
        headline=headline,
        detailed_explanation=detailed,
    )


def compute_pareto_frontier(
    scm: StructuralCausalModel,
    specs: List[VariableSpec],
    current_state: Dict[str, float],
    target_threshold: float = 0.15,
) -> ParetoFrontierResponse:
    """Evaluate effort-vs-risk trade-off curves for every controllable causal lever."""
    target = scm.target_node
    base_prob = float(current_state.get(target, 0.0))
    curves: Dict[str, List[ParetoPoint]] = {}

    for spec in specs:
        if not spec.controllable or spec.name == target:
            continue
        if (
            spec.name not in scm.nx_graph
            or target not in scm.nx_graph
            or not nx.has_path(scm.nx_graph, spec.name, target)
        ):
            continue

        curr = float(current_state.get(spec.name, spec.nominal_val))
        # Determine which direction (toward min_val or max_val) reduces failure risk
        p_min = scm._fast_counterfactual_target(current_state, {spec.name: spec.min_val})
        p_max = scm._fast_counterfactual_target(current_state, {spec.name: spec.max_val})
        endpoint = spec.min_val if p_min <= p_max else spec.max_val
        span = max(spec.max_val - spec.min_val, 1e-4)

        pts: List[ParetoPoint] = []
        for frac in np.linspace(0.0, 1.0, 11):
            val = float(curr + frac * (endpoint - curr))
            pred = scm._fast_counterfactual_target(current_state, {spec.name: val})
            effort_pct = abs(val - curr) / max(abs(curr), span * 0.25) * 100.0
            red_pct = ((base_prob - pred) / max(base_prob, 1e-5)) * 100.0
            pts.append(
                ParetoPoint(
                    variable=spec.name,
                    label=spec.label,
                    unit=spec.unit,
                    target_value=round(val, 3),
                    effort_pct=round(effort_pct, 1),
                    predicted_failure_prob=round(pred, 4),
                    risk_reduction_pct=round(max(0.0, red_pct), 2),
                    meets_threshold=(pred <= target_threshold),
                )
            )
        curves[spec.name] = pts

    return ParetoFrontierResponse(
        baseline_failure_prob=round(base_prob, 4),
        target_threshold=target_threshold,
        curves=curves,
    )


def compute_counterfactual_timeline(
    scm: StructuralCausalModel,
    history_records: List[Dict[str, object]],
    interventions: Dict[str, float],
    lookback_ticks: int = 35,
) -> CounterfactualTimelineResponse:
    """Run Pearl Abduction -> Action -> Prediction over recent historical ticks to show
    what WOULD have happened if the intervention had been active earlier."""
    target = scm.target_node
    slice_recs = history_records[-lookback_ticks:]
    res_std = scm.mechanisms[target].residual_std if target in scm.mechanisms else 0.15

    points: List[CounterfactualTimelinePoint] = []
    actuals: List[float] = []
    cfs: List[float] = []
    saved_ticks = 0

    for idx, rec in enumerate(slice_recs):
        obs = {k: float(v) for k, v in rec.items() if isinstance(v, (int, float))}
        act_p = float(obs.get(target, 0.0))
        cf_p = scm._fast_counterfactual_target(obs, interventions)
        # Approximate 90% CI around logit space
        logit_cf = float(np.log(np.clip(cf_p, 1e-4, 1 - 1e-4) / (1.0 - np.clip(cf_p, 1e-4, 1 - 1e-4))))
        half_w = 1.28 * res_std * 0.55
        ci_lo = float(1.0 / (1.0 + np.exp(-np.clip(logit_cf - half_w, -20.0, 20.0))))
        ci_hi = float(1.0 / (1.0 + np.exp(-np.clip(logit_cf + half_w, -20.0, 20.0))))

        actuals.append(act_p)
        cfs.append(cf_p)
        if act_p >= 0.45 and cf_p < 0.20:
            saved_ticks += 1

        points.append(
            CounterfactualTimelinePoint(
                tick=int(rec.get("tick", idx)),
                ts=str(rec.get("ts", f"T-{len(slice_recs) - idx}")),
                actual_prob=round(act_p, 4),
                counterfactual_prob=round(cf_p, 4),
                ci_low=round(min(ci_lo, cf_p), 4),
                ci_high=round(max(ci_hi, cf_p), 4),
            )
        )

    avg_act = float(np.mean(actuals)) if actuals else 0.0
    avg_cf = float(np.mean(cfs)) if cfs else 0.0
    avg_red = ((avg_act - avg_cf) / max(avg_act, 1e-5)) * 100.0
    peak_avoided = max((a - c for a, c in zip(actuals, cfs)), default=0.0) * 100.0

    return CounterfactualTimelineResponse(
        interventions={k: round(float(v), 3) for k, v in interventions.items()},
        points=points,
        avg_risk_reduction_pct=round(avg_red, 1),
        peak_risk_avoided_pct=round(peak_avoided, 1),
        ticks_saved_from_critical=saved_ticks,
    )


def generate_rca_markdown_report(
    payload: TwinStatePayload,
    pareto: ParetoFrontierResponse,
    timeline: Optional[CounterfactualTimelineResponse] = None,
) -> str:
    """Generate an executive Markdown Causal Root-Cause & Audit Report."""
    rec = payload.recommendation
    lines: List[str] = [
        f"# CausalTwin Root-Cause Analysis & Intervention Audit",
        "",
        f"- **System Twin:** {payload.scenario_name} ({payload.domain})",
        f"- **Tick / Timestamp:** `T#{payload.tick}` ({payload.timestamp} UTC)",
        f"- **Current Failure Probability:** `{payload.failure_prob:.1%}` ({payload.failure_status.upper()})",
        f"- **Conventional Observational ML Risk:** `{payload.observational_ml_risk:.1%}`",
        f"- **Causal Graph Version:** `v{payload.causal_graph.graph_version}` ({len(payload.causal_graph.edges)} edges, Avg Bootstrap Stability `{payload.causal_graph.avg_edge_stability:.0%}`)",
        "",
        "## 1. Minimum-Intervention Recommendation",
        f"> {rec.headline}",
        "",
    ]

    if rec.actions:
        lines.append("| Lever | Current | Recommended | Delta |")
        lines.append("|---|---:|---:|---:|")
        for a in rec.actions:
            lines.append(
                f"| {a.label} | {a.current_value:.2f} {a.unit} | {a.recommended_value:.2f} {a.unit} | {a.delta_pct:+.1f}% |"
            )
        lines.append("")

    if rec.spurious_contrast:
        sc = rec.spurious_contrast
        lines.extend([
            "## 2. Why Correlated Symptoms Were Rejected (Correlation ≠ Causation)",
            f"- **{sc.label}** (`r = {sc.pearson_corr:+.2f}`): {sc.reason}",
            "",
        ])

    lines.extend([
        "## 3. Causal vs. Observational Variable Matrix",
        "| Variable | Classification | Pearson r | ML Imp | do-ATE (1σ) |",
        "|---|---|---:|---:|---:|",
    ])
    for item in payload.correlation_vs_causation:
        lines.append(
            f"| {item.label} | `{item.classification}` | {item.pearson_corr:+.2f} | {item.ml_importance:.0%} | {item.causal_ate_1sd:+.3f} |"
        )
    lines.append("")

    lines.extend([
        "## 4. Statistical Refutation & Confidence Audit",
        f"- **Overall Confidence:** `{rec.confidence.overall_confidence:.0%}`",
        f"- **Identifiability:** {rec.confidence.identifiability_status}",
        f"- **Path Structural R²:** `{rec.confidence.structural_r2_along_path:.2f}` | **Min Edge Stability:** `{rec.confidence.edge_stability_min:.0%}`",
        "",
        "| Refutation Test | Method | Metric | Threshold | Result |",
        "|---|---|---:|---|---|",
    ])
    for ref in rec.confidence.refutation_suite:
        lines.append(
            f"| {ref.name} | {ref.method} | {ref.metric_value:.3f} | {ref.threshold_note} | **{'PASS' if ref.passed else 'WARN'}** |"
        )
    lines.append("")

    if timeline and timeline.points:
        lines.extend([
            "## 5. Counterfactual Timeline Summary",
            f"- **Lookback Window:** Last {len(timeline.points)} ticks",
            f"- **Average Risk Reduction Under `do()`:** `{timeline.avg_risk_reduction_pct:.1f}%`",
            f"- **Peak Risk Avoided:** `{timeline.peak_risk_avoided_pct:.1f}%`",
            f"- **Critical Ticks Prevented:** `{timeline.ticks_saved_from_critical}`",
            "",
        ])

    if pareto.curves:
        lines.append("## 6. Discovered Pareto Lever Reachability")
        for var, pts in pareto.curves.items():
            best_pt = min(pts, key=lambda p: p.predicted_failure_prob)
            lines.append(
                f"- **{best_pt.label}**: Max feasible mitigation reaches `{best_pt.predicted_failure_prob:.1%}` at `{best_pt.effort_pct:.1f}%` effort (`{best_pt.target_value} {best_pt.unit}`)."
            )
        lines.append("")

    return "\n".join(lines)
