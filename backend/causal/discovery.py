from __future__ import annotations

from itertools import combinations
from typing import Dict, List, Optional, Set, Tuple

import networkx as nx
import numpy as np
import pandas as pd
from scipy import stats

from backend.models.schemas import CausalEdge, CausalGraphSnapshot, VariableSpec


def _safe_corr_matrix(data: np.ndarray) -> np.ndarray:
    """Compute regularized correlation matrix to stay numerically stable."""
    if data.shape[0] < 4:
        return np.eye(data.shape[1])
    std = np.std(data, axis=0, ddof=1)
    valid = std > 1e-10
    z = np.zeros_like(data, dtype=float)
    z[:, valid] = (data[:, valid] - np.mean(data[:, valid], axis=0)) / std[valid]
    corr = (z.T @ z) / max(1, data.shape[0] - 1)
    np.fill_diagonal(corr, 1.0)
    # Tiny ridge regularization for near-collinear windows
    corr = corr + np.eye(corr.shape[0]) * 1e-6
    return corr


def fisher_z_partial_corr(
    corr: np.ndarray, n_samples: int, i: int, j: int, cond_set: Tuple[int, ...]
) -> Tuple[float, float]:
    """Compute partial correlation r_{ij|S} and two-sided Fisher-Z p-value."""
    if not cond_set:
        r = float(np.clip(corr[i, j], -0.999999, 0.999999))
    else:
        idx = [i, j, *cond_set]
        sub = corr[np.ix_(idx, idx)]
        try:
            prec = np.linalg.pinv(sub, rcond=1e-8)
            denom = np.sqrt(max(1e-12, prec[0, 0] * prec[1, 1]))
            r = float(np.clip(-prec[0, 1] / denom, -0.999999, 0.999999))
        except np.linalg.LinAlgError:
            r = 0.0

    dof = n_samples - len(cond_set) - 3
    if dof <= 1:
        return r, 1.0
    z = 0.5 * np.log((1.0 + r) / max(1e-12, 1.0 - r))
    stat = abs(z) * np.sqrt(dof)
    p_val = float(2.0 * (1.0 - stats.norm.cdf(stat)))
    return r, p_val


def _lagged_causal_score(data: np.ndarray, src: int, dst: int) -> float:
    """Measure how strongly src(t-1) predicts dst(t) controlling for dst(t-1)."""
    if data.shape[0] < 12:
        return 0.0
    y = data[1:, dst]
    x_src = data[:-1, src]
    x_self = data[:-1, dst]
    if np.std(y) < 1e-9 or np.std(x_src) < 1e-9:
        return 0.0
    # Regress out dst(t-1) from both y and x_src
    X_ctrl = np.column_stack([np.ones_like(x_self), x_self])
    beta_y, *_ = np.linalg.lstsq(X_ctrl, y, rcond=None)
    res_y = y - X_ctrl @ beta_y
    beta_s, *_ = np.linalg.lstsq(X_ctrl, x_src, rcond=None)
    res_s = x_src - X_ctrl @ beta_s
    denom = np.std(res_y) * np.std(res_s)
    if denom < 1e-9:
        return 0.0
    return float(abs(np.corrcoef(res_y, res_s)[0, 1]))


def _can_orient(
    src_spec: VariableSpec,
    dst_spec: VariableSpec,
    target_node: str,
) -> bool:
    """Physical boundary priors: Target failure cannot cause upstream sensors;
    external environment nodes and actuator control setpoints cannot be caused by passive sensors."""
    if src_spec.name == target_node:
        return False
    if dst_spec.category == "environment" and src_spec.category != "environment":
        return False
    if dst_spec.category == "control" and src_spec.category == "sensor":
        return False
    return True


def discover_causal_graph(
    df: pd.DataFrame,
    specs: List[VariableSpec],
    target_node: str,
    alpha: float = 0.01,
    bootstrap_samples: int = 16,
    prev_edges: Optional[Dict[Tuple[str, str], CausalEdge]] = None,
    graph_version: int = 1,
    seed: int = 42,
) -> CausalGraphSnapshot:
    """Discover a dynamic DAG using PC-Stable + Temporal Lag + Bootstrap Stability."""
    cols = [s.name for s in specs if s.name in df.columns]
    spec_map = {s.name: s for s in specs}
    n_vars = len(cols)

    clean = df[cols].dropna()
    if len(clean) < 15:
        return CausalGraphSnapshot(
            nodes=[spec_map[c] for c in cols],
            edges=[],
            removed_edges=[],
            topological_order=cols,
            sample_count=len(clean),
            avg_edge_stability=0.0,
            graph_version=graph_version,
        )

    data = clean.to_numpy(dtype=float).copy()
    # Transform bounded probability target into logit space so linear partial correlation
    # captures logistic/sigmoid failure mechanisms faithfully without attenuating true causes.
    if target_node in cols:
        t_idx = cols.index(target_node)
        t_col = data[:, t_idx]
        if np.min(t_col) > 0.0 and np.max(t_col) < 1.0:
            t_clip = np.clip(t_col, 1e-4, 1.0 - 1e-4)
            data[:, t_idx] = np.log(t_clip / (1.0 - t_clip))

    # Standardize once for slope & correlation calculations
    means = np.mean(data, axis=0)
    stds = np.std(data, axis=0, ddof=1)
    stds_safe = np.where(stds > 1e-9, stds, 1.0)
    z_data = (data - means) / stds_safe
    corr = _safe_corr_matrix(z_data)
    n_samples = data.shape[0]

    # Step 1: PC-Stable Skeleton Discovery
    adj: Dict[int, Set[int]] = {i: set(range(n_vars)) - {i} for i in range(n_vars)}
    sepset: Dict[Tuple[int, int], Tuple[int, ...]] = {}
    edge_pvals: Dict[Tuple[int, int], float] = {}
    edge_pcorrs: Dict[Tuple[int, int], float] = {}

    for i in range(n_vars):
        for j in range(i + 1, n_vars):
            r, p = fisher_z_partial_corr(corr, n_samples, i, j, ())
            edge_pvals[(i, j)] = edge_pvals[(j, i)] = p
            edge_pcorrs[(i, j)] = edge_pcorrs[(j, i)] = r

    max_cond = min(3, n_vars - 2)
    for l in range(0, max_cond + 1):
        # Snapshot adjacency for PC-stable order-independence
        adj_snap = {k: set(v) for k, v in adj.items()}
        removals: List[Tuple[int, int, Tuple[int, ...]]] = []
        for i in range(n_vars):
            for j in range(i + 1, n_vars):
                if j not in adj[i]:
                    continue
                t_idx = cols.index(target_node) if target_node in cols else -1
                # A terminal failure sink can never d-separate two upstream nodes;
                # excluding it prevents collider bias and variance absorption on upstream causes.
                exclude_target = {t_idx} if (t_idx != -1 and i != t_idx and j != t_idx) else set()
                neighbors_i = sorted(adj_snap[i] - {j} - exclude_target)
                neighbors_j = sorted(adj_snap[j] - {i} - exclude_target)
                candidate_sets: Set[Tuple[int, ...]] = set()
                if len(neighbors_i) >= l:
                    candidate_sets.update(combinations(neighbors_i, l))
                if len(neighbors_j) >= l:
                    candidate_sets.update(combinations(neighbors_j, l))

                for cond in sorted(candidate_sets):
                    r, p = fisher_z_partial_corr(corr, n_samples, i, j, cond)
                    # Track minimum-magnitude (weakest) dependence seen
                    if p > edge_pvals.get((i, j), 0.0):
                        edge_pvals[(i, j)] = edge_pvals[(j, i)] = p
                        edge_pcorrs[(i, j)] = edge_pcorrs[(j, i)] = r
                    if p >= alpha:
                        removals.append((i, j, cond))
                        break

        for i, j, cond in removals:
            adj[i].discard(j)
            adj[j].discard(i)
            sepset[(i, j)] = cond
            sepset[(j, i)] = cond

    # Step 2: Edge Orientation (V-structures + Temporal Lag + Domain Boundaries + Meek Rules)
    directed: Set[Tuple[int, int]] = set()
    undirected: Set[Tuple[int, int]] = set()
    for i in range(n_vars):
        for j in range(i + 1, n_vars):
            if j in adj[i]:
                undirected.add((i, j))

    def _orient(u: int, v: int) -> None:
        key = (min(u, v), max(u, v))
        if key in undirected:
            if _can_orient(spec_map[cols[u]], spec_map[cols[v]], target_node):
                undirected.remove(key)
                directed.add((u, v))
            elif _can_orient(spec_map[cols[v]], spec_map[cols[u]], target_node):
                undirected.remove(key)
                directed.add((v, u))

    # 2a. Hard boundary priors (Target is sink, Environment is source)
    for u, v in list(undirected):
        su, sv = spec_map[cols[u]], spec_map[cols[v]]
        if not _can_orient(sv, su, target_node) and _can_orient(su, sv, target_node):
            _orient(u, v)
        elif not _can_orient(su, sv, target_node) and _can_orient(sv, su, target_node):
            _orient(v, u)

    def _is_unambiguous_collider(i: int, k: int, j: int) -> bool:
        """Conservative PC check: (i -> k <- j) is a true collider only if conditioning on k
        (together with sepset or neighbors of i/j) keeps i and j dependent."""
        sep = sepset.get((i, j), ())
        if k in sep:
            return False
        base = set(sep) | {k}
        _, p_base = fisher_z_partial_corr(corr, n_samples, i, j, tuple(sorted(base)))
        if p_base >= max(alpha * 4.0, 0.05):
            return False
        # Verify no single neighbor of i or j together with k d-separates (i, j)
        extra_nbrs = sorted((adj[i] | adj[j]) - {i, j, k} - set(sep))
        for nbr in extra_nbrs:
            cond = tuple(sorted(base | {nbr}))
            _, p_ext = fisher_z_partial_corr(corr, n_samples, i, j, cond)
            if p_ext >= alpha:
                return False
        return True

    # 2b. Conservative V-structures (Ramsey et al.)
    for k in range(n_vars):
        nbrs = sorted(adj[k])
        for idx_a in range(len(nbrs)):
            for idx_b in range(idx_a + 1, len(nbrs)):
                i, j = nbrs[idx_a], nbrs[idx_b]
                if j in adj[i]:
                    continue
                if _is_unambiguous_collider(i, k, j):
                    if (min(i, k), max(i, k)) in undirected:
                        _orient(i, k)
                    if (min(j, k), max(j, k)) in undirected:
                        _orient(j, k)

    # 2c. Meek's orientation propagation (R1) with conservative collider consistency
    changed = True
    while changed and undirected:
        changed = False
        for u, v in list(undirected):
            parents_u_non_v = [w for w in range(n_vars) if w != v and (w, u) in directed and v not in adj[w]]
            parents_v_non_u = [w for w in range(n_vars) if w != u and (w, v) in directed and u not in adj[w]]
            w_to_u = len(parents_u_non_v) > 0
            w_to_v = len(parents_v_non_u) > 0

            if w_to_u and not w_to_v:
                _orient(u, v)
                changed = True
            elif w_to_v and not w_to_u:
                _orient(v, u)
                changed = True
            elif w_to_u and w_to_v:
                uv_can_collide = any(_is_unambiguous_collider(w, u, v) for w in parents_u_non_v)
                vu_can_collide = any(_is_unambiguous_collider(w, v, u) for w in parents_v_non_u)
                if not uv_can_collide and vu_can_collide:
                    _orient(u, v)
                    changed = True
                elif not vu_can_collide and uv_can_collide:
                    _orient(v, u)
                    changed = True

    # 2d. Temporal precedence & category priority for any remaining undirected edges
    lag_scores: Dict[Tuple[int, int], float] = {}
    for u, v in list(undirected):
        s_uv = _lagged_causal_score(z_data, u, v)
        s_vu = _lagged_causal_score(z_data, v, u)
        lag_scores[(u, v)] = s_uv
        lag_scores[(v, u)] = s_vu
        if s_uv > s_vu + 0.06:
            _orient(u, v)
        elif s_vu > s_uv + 0.06:
            _orient(v, u)

    cat_rank = {"environment": 0, "control": 1, "event": 1, "sensor": 2, "target": 3}
    for u, v in list(undirected):
        ru = cat_rank.get(spec_map[cols[u]].category, 2)
        rv = cat_rank.get(spec_map[cols[v]].category, 2)
        if ru < rv:
            _orient(u, v)
        elif rv < ru:
            _orient(v, u)
        elif lag_scores.get((u, v), 0.0) >= lag_scores.get((v, u), 0.0):
            _orient(u, v)
        else:
            _orient(v, u)

    # Step 3: Ensure strict DAG (break weakest cycle edges by |partial_corr|)
    G = nx.DiGraph()
    G.add_nodes_from(range(n_vars))
    for u, v in directed:
        G.add_edge(u, v, strength=abs(edge_pcorrs.get((u, v), 0.0)))

    while not nx.is_directed_acyclic_graph(G):
        cycle = nx.find_cycle(G, orientation="original")
        weakest = min(cycle, key=lambda e: G[e[0]][e[1]]["strength"])
        G.remove_edge(weakest[0], weakest[1])

    topo_idx = list(nx.topological_sort(G))
    topo_names = [cols[i] for i in topo_idx]

    # Step 4: Bootstrap Edge Stability + Standardized Regression Weights
    rng = np.random.default_rng(seed + graph_version)
    boot_counts: Dict[Tuple[int, int], int] = {e: 0 for e in G.edges()}
    for _ in range(bootstrap_samples):
        idx = rng.integers(0, n_samples, size=n_samples)
        b_corr = _safe_corr_matrix(z_data[idx])
        for u, v in G.edges():
            parents_v = tuple(p for p in G.predecessors(v) if p != u)
            _, p_val = fisher_z_partial_corr(b_corr, n_samples, u, v, parents_v)
            if p_val < max(alpha * 2.5, 0.05):
                boot_counts[(u, v)] += 1

    # Compute direct standardized structural weights & unstandardized slopes per node
    edges_out: List[CausalEdge] = []
    for v in range(n_vars):
        parents = list(G.predecessors(v))
        if not parents:
            continue
        X_z = z_data[:, parents]
        y_z = z_data[:, v]
        # Ridge with tiny penalty for numerical stability
        reg_mat = X_z.T @ X_z + 1e-3 * np.eye(len(parents))
        beta_z = np.linalg.solve(reg_mat, X_z.T @ y_z)

        for idx_p, u in enumerate(parents):
            w = float(beta_z[idx_p])
            raw_slope = float(w * (stds_safe[v] / stds_safe[u]))
            parents_other = tuple(p for p in parents if p != u)
            p_corr, p_val = fisher_z_partial_corr(corr, n_samples, u, v, parents_other)
            stab = boot_counts[(u, v)] / max(1, bootstrap_samples)

            s_uv = lag_scores.get((u, v), _lagged_causal_score(z_data, u, v))
            s_vu = lag_scores.get((v, u), _lagged_causal_score(z_data, v, u))
            dir_conf = float(np.clip(0.65 + 0.35 * np.tanh((s_uv - s_vu) * 4.0) + 0.2 * stab, 0.5, 0.99))
            if spec_map[cols[v]].name == target_node or spec_map[cols[u]].category == "environment":
                dir_conf = max(dir_conf, 0.95)

            src_name, dst_name = cols[u], cols[v]
            status = "stable"
            if prev_edges is not None:
                prev = prev_edges.get((src_name, dst_name))
                if prev is None:
                    status = "new"
                elif abs(w) - abs(prev.weight) > 0.08:
                    status = "strengthened"
                elif abs(prev.weight) - abs(w) > 0.08:
                    status = "weakened"

            lag = 1 if s_uv > 0.2 else 0
            edges_out.append(
                CausalEdge(
                    source=src_name,
                    target=dst_name,
                    weight=round(w, 4),
                    raw_slope=round(raw_slope, 4),
                    partial_corr=round(p_corr, 4),
                    p_value=round(p_val, 6),
                    lag=lag,
                    bootstrap_stability=round(stab, 3),
                    direction_confidence=round(dir_conf, 3),
                    status=status,
                )
            )

    removed_edges: List[str] = []
    if prev_edges is not None:
        curr_set = {(e.source, e.target) for e in edges_out}
        for src, dst in prev_edges:
            if (src, dst) not in curr_set:
                removed_edges.append(f"{src} -> {dst}")

    edges_out.sort(key=lambda e: abs(e.weight), reverse=True)
    avg_stab = float(np.mean([e.bootstrap_stability for e in edges_out])) if edges_out else 0.0

    return CausalGraphSnapshot(
        nodes=[spec_map[c] for c in cols],
        edges=edges_out,
        removed_edges=removed_edges,
        topological_order=topo_names,
        sample_count=n_samples,
        avg_edge_stability=round(avg_stab, 3),
        graph_version=graph_version,
    )
