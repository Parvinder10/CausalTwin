from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import networkx as nx
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.metrics import r2_score
from sklearn.preprocessing import PolynomialFeatures, StandardScaler

from backend.models.schemas import (
    CausalGraphSnapshot,
    DownstreamNodeImpact,
    VariableSpec,
)


def _logit(p: np.ndarray) -> np.ndarray:
    p_clip = np.clip(p, 1e-4, 1.0 - 1e-4)
    return np.log(p_clip / (1.0 - p_clip))


def _sigmoid(x: np.ndarray) -> np.ndarray:
    x_clip = np.clip(x, -25.0, 25.0)
    return 1.0 / (1.0 + np.exp(-x_clip))


@dataclass
class NodeMechanism:
    name: str
    parents: List[str]
    is_target: bool
    scaler: Optional[StandardScaler]
    poly: Optional[PolynomialFeatures]
    model: Optional[Ridge]
    mean: float
    std: float
    residual_std: float
    r2: float
    min_val: float
    max_val: float


class StructuralCausalModel:
    """Data-fitted Structural Causal Model supporting do-calculus and counterfactuals."""

    def __init__(
        self,
        graph: CausalGraphSnapshot,
        df: pd.DataFrame,
        target_node: str,
    ) -> None:
        self.graph = graph
        self.target_node = target_node
        self.spec_map: Dict[str, VariableSpec] = {n.name: n for n in graph.nodes}
        self.topo_order: List[str] = list(graph.topological_order)
        self.mechanisms: Dict[str, NodeMechanism] = {}
        self.nx_graph = nx.DiGraph()
        for n in graph.nodes:
            self.nx_graph.add_node(n.name)
        for e in graph.edges:
            self.nx_graph.add_edge(e.source, e.target, weight=e.weight)

        self._fit(df)

    def _fit(self, df: pd.DataFrame) -> None:
        clean = df[[n for n in self.topo_order if n in df.columns]].dropna()
        for node in self.topo_order:
            spec = self.spec_map[node]
            parents = [p for p in self.nx_graph.predecessors(node) if p in clean.columns]
            y_raw = clean[node].to_numpy(dtype=float) if node in clean.columns else np.array([spec.nominal_val])
            is_target = node == self.target_node
            y_fit = _logit(y_raw) if is_target else y_raw

            mean = float(np.mean(y_raw))
            std = float(np.std(y_raw, ddof=1)) if len(y_raw) > 1 else 1.0

            if not parents or len(clean) < 10:
                res_std = float(np.std(y_fit, ddof=1)) if len(y_fit) > 1 else 0.05
                self.mechanisms[node] = NodeMechanism(
                    name=node,
                    parents=[],
                    is_target=is_target,
                    scaler=None,
                    poly=None,
                    model=None,
                    mean=mean,
                    std=max(std, 1e-6),
                    residual_std=max(res_std, 1e-4),
                    r2=0.0,
                    min_val=spec.min_val,
                    max_val=spec.max_val,
                )
                continue

            X = clean[parents].to_numpy(dtype=float)
            scaler = StandardScaler()
            X_scaled = scaler.fit_transform(X)
            # Degree-2 polynomial captures nonlinear interactions & saturation safely
            poly = PolynomialFeatures(degree=2, include_bias=False)
            X_poly = poly.fit_transform(X_scaled)
            model = Ridge(alpha=2.5)
            model.fit(X_poly, y_fit)
            y_pred = model.predict(X_poly)
            residuals = y_fit - y_pred
            res_std = float(np.std(residuals, ddof=1)) if len(residuals) > 2 else 0.05
            r2 = float(max(0.0, r2_score(y_fit, y_pred)))

            self.mechanisms[node] = NodeMechanism(
                name=node,
                parents=parents,
                is_target=is_target,
                scaler=scaler,
                poly=poly,
                model=model,
                mean=mean,
                std=max(std, 1e-6),
                residual_std=max(res_std, 1e-4),
                r2=r2,
                min_val=spec.min_val,
                max_val=spec.max_val,
            )

    def _predict_node_deterministic(
        self, node: str, parent_values: np.ndarray
    ) -> np.ndarray:
        """Predict deterministic structural equation output (in logit space if target)."""
        mech = self.mechanisms[node]
        if mech.model is None or mech.scaler is None or mech.poly is None:
            return np.full(parent_values.shape[0], mech.mean, dtype=float)
        X_scaled = mech.scaler.transform(parent_values)
        X_poly = mech.poly.transform(X_scaled)
        return mech.model.predict(X_poly)

    def abduce_noise(self, observation: Dict[str, float]) -> Dict[str, float]:
        """Abduction step: infer latent exogenous noise epsilon_v = v - f_v(Pa(v))."""
        noise: Dict[str, float] = {}
        for node in self.topo_order:
            mech = self.mechanisms[node]
            obs_val = float(observation.get(node, mech.mean))
            obs_space = float(_logit(np.array([obs_val]))[0]) if mech.is_target else obs_val
            if not mech.parents or mech.model is None:
                noise[node] = obs_space - (float(_logit(np.array([mech.mean]))[0]) if mech.is_target else mech.mean)
            else:
                pa_arr = np.array([[float(observation.get(p, self.mechanisms[p].mean)) for p in mech.parents]])
                f_val = float(self._predict_node_deterministic(node, pa_arr)[0])
                noise[node] = obs_space - f_val
        return noise

    def simulate_counterfactual(
        self,
        observation: Dict[str, float],
        interventions: Dict[str, float],
        n_mc: int = 120,
        seed: int = 123,
    ) -> Tuple[Dict[str, float], Dict[str, Tuple[float, float]], List[DownstreamNodeImpact]]:
        """Run Pearl's Abduction -> Action -> Prediction counterfactual with uncertainty bounds."""
        rng = np.random.default_rng(seed)
        noise_abduced = self.abduce_noise(observation)

        # Point counterfactual trajectory (deterministic with abduced latent noise)
        cf_point: Dict[str, float] = {}
        # Monte Carlo trajectories adding epistemic structural uncertainty to non-intervened descendants
        mc_values: Dict[str, np.ndarray] = {}

        # Determine nodes downstream of any intervened node
        descendants: set[str] = set()
        for iv_node in interventions:
            if iv_node in self.nx_graph:
                descendants.update(nx.descendants(self.nx_graph, iv_node))

        for node in self.topo_order:
            mech = self.mechanisms[node]
            if node in interventions:
                val = float(np.clip(interventions[node], mech.min_val, mech.max_val))
                cf_point[node] = val
                mc_values[node] = np.full(n_mc, val, dtype=float)
                continue

            # If node is NOT affected by any intervention, counterfactual equals observed value
            if node not in descendants:
                obs_val = float(observation.get(node, mech.mean))
                cf_point[node] = obs_val
                mc_values[node] = np.full(n_mc, obs_val, dtype=float)
                continue

            if not mech.parents or mech.model is None:
                obs_val = float(observation.get(node, mech.mean))
                cf_point[node] = obs_val
                mc_values[node] = np.full(n_mc, obs_val, dtype=float)
                continue

            pa_point = np.array([[cf_point[p] for p in mech.parents]], dtype=float)
            f_point = float(self._predict_node_deterministic(node, pa_point)[0])
            raw_point = f_point + noise_abduced[node]
            if mech.is_target:
                cf_point[node] = float(np.clip(_sigmoid(np.array([raw_point]))[0], 0.001, 0.999))
            else:
                cf_point[node] = float(np.clip(raw_point, mech.min_val, mech.max_val))

            # MC propagation
            pa_mc = np.column_stack([mc_values[p] for p in mech.parents])
            f_mc = self._predict_node_deterministic(node, pa_mc)
            # Epistemic uncertainty scales with structural residual_std * 0.45
            eps_mc = noise_abduced[node] + rng.normal(0.0, mech.residual_std * 0.45, size=n_mc)
            raw_mc = f_mc + eps_mc
            if mech.is_target:
                mc_values[node] = np.clip(_sigmoid(raw_mc), 0.001, 0.999)
            else:
                mc_values[node] = np.clip(raw_mc, mech.min_val, mech.max_val)

        ci_bounds: Dict[str, Tuple[float, float]] = {}
        impacts: List[DownstreamNodeImpact] = []

        for node in self.topo_order:
            spec = self.spec_map[node]
            base_val = float(observation.get(node, self.mechanisms[node].mean))
            pred_val = cf_point[node]
            arr = mc_values[node]
            ci_low = float(np.percentile(arr, 5))
            ci_high = float(np.percentile(arr, 95))
            ci_bounds[node] = (ci_low, ci_high)
            delta = pred_val - base_val
            denom = abs(base_val) if abs(base_val) > 1e-5 else 1.0
            delta_pct = (delta / denom) * 100.0

            impacts.append(
                DownstreamNodeImpact(
                    variable=node,
                    label=spec.label,
                    unit=spec.unit,
                    baseline_value=round(base_val, 4),
                    predicted_value=round(pred_val, 4),
                    delta=round(delta, 4),
                    delta_pct=round(delta_pct, 2),
                    ci_low=round(ci_low, 4),
                    ci_high=round(ci_high, 4),
                    intervened=node in interventions,
                )
            )

        return cf_point, ci_bounds, impacts

    def do_expectation(
        self, df: pd.DataFrame, interventions: Dict[str, float]
    ) -> float:
        """Compute E[Target | do(interventions)] across the empirical distribution."""
        if df.empty or self.target_node not in self.mechanisms:
            return 0.0
        # Subsample evenly across recent history for fast real-time ATE evaluation
        tail = df.tail(min(96, len(df)))
        step = max(1, len(tail) // 24)
        sample = tail.iloc[::step].to_dict(orient="records")
        preds = [self._fast_counterfactual_target(row, interventions) for row in sample]
        return float(np.mean(preds))

    def _fast_counterfactual_target(
        self, observation: Dict[str, float], interventions: Dict[str, float]
    ) -> float:
        """Ultra-fast deterministic counterfactual evaluation of target_node for optimization."""
        cf: Dict[str, float] = {}
        for node in self.topo_order:
            mech = self.mechanisms[node]
            if node in interventions:
                cf[node] = float(np.clip(interventions[node], mech.min_val, mech.max_val))
                continue
            if not mech.parents or mech.model is None:
                cf[node] = float(observation.get(node, mech.mean))
                continue
            # Check if any parent changed relative to observation
            pa_obs = np.array([[float(observation.get(p, self.mechanisms[p].mean)) for p in mech.parents]])
            pa_cf = np.array([[cf[p] for p in mech.parents]])
            if np.allclose(pa_obs, pa_cf, atol=1e-9):
                cf[node] = float(observation.get(node, mech.mean))
                continue
            obs_val = float(observation.get(node, mech.mean))
            obs_space = float(_logit(np.array([obs_val]))[0]) if mech.is_target else obs_val
            f_obs = float(self._predict_node_deterministic(node, pa_obs)[0])
            f_cf = float(self._predict_node_deterministic(node, pa_cf)[0])
            raw_cf = obs_space + (f_cf - f_obs)
            if mech.is_target:
                cf[node] = float(np.clip(_sigmoid(np.array([raw_cf]))[0], 0.001, 0.999))
            else:
                cf[node] = float(np.clip(raw_cf, mech.min_val, mech.max_val))
        return cf.get(self.target_node, 0.0)

    def compute_causal_ate_1sd(self, df: pd.DataFrame, variable: str) -> float:
        """Compute true interventional ATE on target_node for a +1 SD vs -1 SD shift:
        (E[Y | do(X = mu + sd)] - E[Y | do(X = mu - sd)]) / 2."""
        if variable == self.target_node or variable not in self.mechanisms:
            return 0.0
        if self.target_node not in self.nx_graph or not nx.has_path(
            self.nx_graph, variable, self.target_node
        ):
            return 0.0
        mech = self.mechanisms[variable]
        hi = float(np.clip(mech.mean + mech.std, mech.min_val, mech.max_val))
        lo = float(np.clip(mech.mean - mech.std, mech.min_val, mech.max_val))
        e_hi = self.do_expectation(df, {variable: hi})
        e_lo = self.do_expectation(df, {variable: lo})
        return float((e_hi - e_lo) / 2.0)

    def causal_paths_to_target(self, source: str) -> List[List[str]]:
        if source not in self.nx_graph or self.target_node not in self.nx_graph:
            return []
        if not nx.has_path(self.nx_graph, source, self.target_node):
            return []
        paths = list(nx.all_simple_paths(self.nx_graph, source, self.target_node, cutoff=6))
        paths.sort(key=len)
        return paths[:4]
