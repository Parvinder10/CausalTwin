from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple
import uuid

import numpy as np
import pandas as pd
from fastapi import WebSocket

from backend.causal.correlation import analyze_correlation_vs_causation
from backend.causal.discovery import discover_causal_graph
from backend.causal.optimizer import (
    compute_counterfactual_timeline,
    compute_pareto_frontier,
    generate_rca_markdown_report,
    recommend_minimum_intervention,
    run_what_if_simulation,
)
from backend.causal.scm import StructuralCausalModel
from backend.config import settings
from backend.models.schemas import (
    CausalEdge,
    CausalGraphSnapshot,
    CorrelationVsCausationItem,
    CounterfactualTimelineResponse,
    InterventionRecommendation,
    ParetoFrontierResponse,
    TelemetryEvent,
    TwinStatePayload,
    VariableSpec,
    WhatIfResponse,
)
from backend.twin.scenarios import SCENARIOS, TwinScenario, generate_initial_history


class CausalTwinEngine:
    """Real-time Causal Digital Twin orchestrator maintaining live telemetry,
    rolling causal discovery, SCM inference, and WebSocket clients."""

    def __init__(self, scenario_id: str = "manufacturing_cnc") -> None:
        self.lock = asyncio.Lock()
        self.rng = np.random.default_rng(2026)
        self.clients: Set[WebSocket] = set()
        self.streaming: bool = True
        self._task: Optional[asyncio.Task] = None

        self.scenario_id: str = scenario_id
        self.scenario_name: str = ""
        self.domain: str = ""
        self.target_node: str = "failure_prob"
        self.specs: List[VariableSpec] = []
        self.scenario: Optional[TwinScenario] = None
        self.is_custom_dataset: bool = False

        self.tick: int = 0
        self.graph_version: int = 0
        self.history_df: pd.DataFrame = pd.DataFrame()
        self.history_records: List[Dict[str, Any]] = []
        self.events: List[TelemetryEvent] = []
        self.active_interventions: Dict[str, float] = {}
        self.active_fault: Optional[str] = None
        self.fault_magnitude: float = 1.0

        self.prev_edges: Optional[Dict[Tuple[str, str], CausalEdge]] = None
        self.causal_graph: Optional[CausalGraphSnapshot] = None
        self.scm: Optional[StructuralCausalModel] = None
        self.corr_vs_causation: List[CorrelationVsCausationItem] = []
        self.obs_ml_risk: float = 0.0
        self.recommendation: Optional[InterventionRecommendation] = None

        self._load_builtin_scenario(scenario_id)

    def _now_iso(self) -> str:
        return datetime.now(timezone.utc).strftime("%H:%M:%S")

    def _add_event(
        self,
        event_type: str,
        severity: str,
        message: str,
        variable: Optional[str] = None,
        delta_value: Optional[float] = None,
    ) -> None:
        ev = TelemetryEvent(
            id=str(uuid.uuid4())[:8],
            timestamp=self._now_iso(),
            tick=self.tick,
            event_type=event_type,
            severity=severity,  # type: ignore[arg-type]
            variable=variable,
            message=message,
            delta_value=delta_value,
        )
        self.events.insert(0, ev)
        if len(self.events) > 50:
            self.events = self.events[:50]

    def _load_builtin_scenario(self, scenario_id: str) -> None:
        if scenario_id not in SCENARIOS:
            raise KeyError(f"Unknown scenario '{scenario_id}'")
        sc = SCENARIOS[scenario_id]
        self.scenario = sc
        self.scenario_id = sc.id
        self.scenario_name = sc.name
        self.domain = sc.domain
        self.target_node = sc.target_node
        self.specs = list(sc.specs)
        self.is_custom_dataset = False
        self.active_interventions = {}
        self.active_fault = None
        self.fault_magnitude = 1.0
        self.prev_edges = None
        self.graph_version = 0
        self.events = []

        df = generate_initial_history(sc, n_rows=180, seed=42)
        self.history_df = df.copy()
        self.tick = len(df)
        self.history_records = []
        for idx, row in enumerate(df.tail(80).to_dict(orient="records")):
            rec = dict(row)
            rec["tick"] = self.tick - 80 + idx + 1
            rec["ts"] = f"T-{80 - idx - 1}s"
            self.history_records.append(rec)

        self._add_event(
            "TWIN_INITIALIZED",
            "info",
            f"Initialized {sc.name} with {len(df)} historical samples.",
        )
        self._rebuild_causal_model(force_rediscover=True)

    def load_custom_dataset(
        self,
        dataset_name: str,
        df: pd.DataFrame,
        specs: List[VariableSpec],
        target_node: str,
    ) -> None:
        self.scenario = None
        self.is_custom_dataset = True
        self.scenario_id = f"custom_{uuid.uuid4().hex[:6]}"
        self.scenario_name = dataset_name
        self.domain = "Uploaded Time-Series Dataset"
        self.target_node = target_node
        self.specs = specs
        self.active_interventions = {}
        self.active_fault = None
        self.prev_edges = None
        self.graph_version = 0
        self.events = []

        self.history_df = df.tail(settings.history_window_size).reset_index(drop=True)
        self.tick = len(df)
        self.history_records = []
        tail_df = self.history_df.tail(80)
        for idx, row in enumerate(tail_df.to_dict(orient="records")):
            rec = dict(row)
            rec["tick"] = self.tick - len(tail_df) + idx + 1
            rec["ts"] = f"#{rec['tick']}"
            self.history_records.append(rec)

        self._add_event(
            "CSV_INGESTED",
            "info",
            f"Ingested {len(df)} rows and {len(specs)} heterogeneous variables from '{dataset_name}'.",
        )
        self._rebuild_causal_model(force_rediscover=True)

    def _current_state(self) -> Dict[str, float]:
        if self.history_df.empty:
            return {s.name: s.nominal_val for s in self.specs}
        last = self.history_df.iloc[-1].to_dict()
        return {k: float(v) for k, v in last.items()}

    def _rebuild_causal_model(self, force_rediscover: bool = False) -> None:
        if force_rediscover or self.causal_graph is None:
            self.graph_version += 1
            snap = discover_causal_graph(
                df=self.history_df,
                specs=self.specs,
                target_node=self.target_node,
                alpha=settings.pc_alpha,
                bootstrap_samples=settings.bootstrap_samples,
                prev_edges=self.prev_edges,
                graph_version=self.graph_version,
            )
            self.prev_edges = {(e.source, e.target): e for e in snap.edges}
            self.causal_graph = snap
            self.scm = StructuralCausalModel(
                graph=snap,
                df=self.history_df,
                target_node=self.target_node,
            )

        assert self.scm is not None
        curr = self._current_state()
        if force_rediscover or not self.corr_vs_causation or (self.tick % 4 == 0):
            self.corr_vs_causation, self.obs_ml_risk = analyze_correlation_vs_causation(
                df=self.history_df,
                scm=self.scm,
                specs=self.specs,
                target_node=self.target_node,
                current_state=curr,
            )
        self.recommendation = recommend_minimum_intervention(
            scm=self.scm,
            df=self.history_df,
            specs=self.specs,
            current_state=curr,
            corr_items=self.corr_vs_causation,
            target_threshold=settings.default_target_failure_prob,
        )

    async def step_once(self) -> TwinStatePayload:
        async with self.lock:
            if self.scenario is not None:
                curr = self._current_state()
                next_row, ev_tuple = self.scenario.step(
                    rng=self.rng,
                    prev_state=curr,
                    overrides=self.active_interventions,
                    fault_mode=self.active_fault,
                    fault_magnitude=self.fault_magnitude,
                    exploration_noise=0.55 if self.active_fault else 0.9,
                )
                self.tick += 1
                new_df = pd.concat([self.history_df, pd.DataFrame([next_row])], ignore_index=True)
                if len(new_df) > settings.history_window_size:
                    new_df = new_df.iloc[-settings.history_window_size :].reset_index(drop=True)
                self.history_df = new_df

                rec = dict(next_row)
                rec["tick"] = self.tick
                rec["ts"] = self._now_iso()
                self.history_records.append(rec)
                if len(self.history_records) > 90:
                    self.history_records = self.history_records[-90:]

                if ev_tuple is not None:
                    self._add_event(ev_tuple[0], ev_tuple[1], ev_tuple[2])

                fail_p = next_row.get(self.target_node, 0.0)
                prev_fail = curr.get(self.target_node, 0.0)
                if fail_p >= 0.65 and prev_fail < 0.65:
                    self._add_event(
                        "CRITICAL_FAILURE_RISK",
                        "critical",
                        f"Failure probability crossed critical threshold ({fail_p:.1%}). Root-cause optimizer active.",
                        variable=self.target_node,
                    )

                rediscover = (self.tick % settings.rediscovery_interval_ticks) == 0
                self._rebuild_causal_model(force_rediscover=rediscover)

            return self.get_payload_unlocked()

    def get_payload_unlocked(self) -> TwinStatePayload:
        curr = self._current_state()
        fail_p = float(curr.get(self.target_node, 0.0))
        if fail_p >= 0.60:
            status = "critical"
        elif fail_p >= 0.22:
            status = "elevated"
        else:
            status = "nominal"

        assert self.causal_graph is not None
        assert self.recommendation is not None
        return TwinStatePayload(
            scenario_id=self.scenario_id,
            scenario_name=self.scenario_name,
            domain=self.domain,
            tick=self.tick,
            timestamp=self._now_iso(),
            streaming=self.streaming,
            failure_prob=round(fail_p, 4),
            observational_ml_risk=self.obs_ml_risk,
            failure_status=status,
            current_values={k: round(float(v), 4) for k, v in curr.items()},
            active_interventions=dict(self.active_interventions),
            history=list(self.history_records),
            events=list(self.events),
            causal_graph=self.causal_graph,
            correlation_vs_causation=self.corr_vs_causation,
            recommendation=self.recommendation,
        )

    async def get_payload(self) -> TwinStatePayload:
        async with self.lock:
            return self.get_payload_unlocked()

    async def inject_fault(self, fault_type: str, magnitude: float = 1.0) -> TwinStatePayload:
        async with self.lock:
            self.active_fault = fault_type
            self.fault_magnitude = float(np.clip(magnitude, 0.4, 2.0))
            self.active_interventions = {}
            self._add_event(
                "FAULT_INJECTED",
                "critical",
                f"Injected regime fault '{fault_type}' (magnitude {self.fault_magnitude:.1f}x).",
            )
            # Advance 4 rapid ticks so fault cascade immediately manifests in live telemetry & discovery
            if self.scenario is not None:
                curr = self._current_state()
                for _ in range(4):
                    curr, _ = self.scenario.step(
                        rng=self.rng,
                        prev_state=curr,
                        overrides={},
                        fault_mode=self.active_fault,
                        fault_magnitude=self.fault_magnitude,
                        exploration_noise=0.4,
                    )
                    self.tick += 1
                    self.history_df = pd.concat(
                        [self.history_df, pd.DataFrame([curr])], ignore_index=True
                    ).tail(settings.history_window_size).reset_index(drop=True)
                    rec = dict(curr)
                    rec["tick"] = self.tick
                    rec["ts"] = self._now_iso()
                    self.history_records.append(rec)
                self.history_records = self.history_records[-90:]
            self._rebuild_causal_model(force_rediscover=True)
            return self.get_payload_unlocked()

    async def clear_fault_and_interventions(self) -> TwinStatePayload:
        async with self.lock:
            self.active_fault = None
            self.active_interventions = {}
            self._add_event(
                "TWIN_RESET_NOMINAL",
                "info",
                "Cleared injected faults and manual control overrides; returning to nominal baseline.",
            )
            if self.scenario is not None:
                curr = self._current_state()
                for _ in range(3):
                    curr, _ = self.scenario.step(
                        rng=self.rng,
                        prev_state=curr,
                        overrides={},
                        fault_mode=None,
                        exploration_noise=0.7,
                    )
                    self.tick += 1
                    self.history_df = pd.concat(
                        [self.history_df, pd.DataFrame([curr])], ignore_index=True
                    ).tail(settings.history_window_size).reset_index(drop=True)
                    rec = dict(curr)
                    rec["tick"] = self.tick
                    rec["ts"] = self._now_iso()
                    self.history_records.append(rec)
                self.history_records = self.history_records[-90:]
            self._rebuild_causal_model(force_rediscover=True)
            return self.get_payload_unlocked()

    async def apply_interventions(self, interventions: Dict[str, float]) -> TwinStatePayload:
        async with self.lock:
            spec_map = {s.name: s for s in self.specs}
            applied: Dict[str, float] = {}
            for k, v in interventions.items():
                if k in spec_map and spec_map[k].controllable:
                    clamped = float(np.clip(v, spec_map[k].min_val, spec_map[k].max_val))
                    self.active_interventions[k] = round(clamped, 3)
                    applied[k] = round(clamped, 3)

            if applied:
                # Clear escalating fault generator once corrective control overrides are engaged
                self.active_fault = None
                summary = ", ".join(f"{k}={v}" for k, v in applied.items())
                self._add_event(
                    "INTERVENTION_APPLIED",
                    "intervention",
                    f"Actuated minimum-intervention control override: {summary}.",
                )
                if self.scenario is not None:
                    curr = self._current_state()
                    for _ in range(3):
                        curr, _ = self.scenario.step(
                            rng=self.rng,
                            prev_state=curr,
                            overrides=self.active_interventions,
                            fault_mode=None,
                            exploration_noise=0.45,
                        )
                        self.tick += 1
                        self.history_df = pd.concat(
                            [self.history_df, pd.DataFrame([curr])], ignore_index=True
                        ).tail(settings.history_window_size).reset_index(drop=True)
                        rec = dict(curr)
                        rec["tick"] = self.tick
                        rec["ts"] = self._now_iso()
                        self.history_records.append(rec)
                    self.history_records = self.history_records[-90:]

            self._rebuild_causal_model(force_rediscover=False)
            return self.get_payload_unlocked()

    async def switch_scenario(self, scenario_id: str) -> TwinStatePayload:
        async with self.lock:
            self._load_builtin_scenario(scenario_id)
            return self.get_payload_unlocked()

    async def simulate_what_if(
        self,
        interventions: Dict[str, float],
        use_current_state: bool = True,
        reference_state: Optional[Dict[str, float]] = None,
    ) -> WhatIfResponse:
        async with self.lock:
            assert self.scm is not None
            state = (
                self._current_state()
                if use_current_state or not reference_state
                else reference_state
            )
            return run_what_if_simulation(
                scm=self.scm,
                df=self.history_df,
                current_state=state,
                interventions=interventions,
            )

    async def get_pareto_frontier(self) -> ParetoFrontierResponse:
        async with self.lock:
            assert self.scm is not None
            return compute_pareto_frontier(
                scm=self.scm,
                specs=self.specs,
                current_state=self._current_state(),
                target_threshold=settings.default_target_failure_prob,
            )

    async def get_counterfactual_timeline(
        self,
        interventions: Dict[str, float],
        lookback_ticks: int = 35,
    ) -> CounterfactualTimelineResponse:
        async with self.lock:
            assert self.scm is not None
            return compute_counterfactual_timeline(
                scm=self.scm,
                history_records=self.history_records,
                interventions=interventions,
                lookback_ticks=lookback_ticks,
            )

    async def get_rca_report(self) -> str:
        async with self.lock:
            assert self.scm is not None
            payload = self.get_payload_unlocked()
            pareto = compute_pareto_frontier(
                scm=self.scm,
                specs=self.specs,
                current_state=self._current_state(),
                target_threshold=settings.default_target_failure_prob,
            )
            iv = {a.variable: a.recommended_value for a in payload.recommendation.actions}
            timeline = (
                compute_counterfactual_timeline(
                    scm=self.scm,
                    history_records=self.history_records,
                    interventions=iv,
                    lookback_ticks=35,
                )
                if iv
                else None
            )
            return generate_rca_markdown_report(payload, pareto, timeline)

    async def set_streaming(self, enabled: bool) -> TwinStatePayload:
        async with self.lock:
            self.streaming = enabled
            self._add_event(
                "STREAM_STATE",
                "info",
                "Live telemetry streaming resumed." if enabled else "Live telemetry streaming paused.",
            )
            return self.get_payload_unlocked()

    async def broadcast(self, payload: TwinStatePayload) -> None:
        if not self.clients:
            return
        data = payload.model_dump_json()
        dead: List[WebSocket] = []
        for ws in list(self.clients):
            try:
                await asyncio.wait_for(ws.send_text(data), timeout=1.0)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    async def _stream_loop(self) -> None:
        while True:
            try:
                await asyncio.sleep(settings.tick_interval_seconds)
                if self.streaming and not self.is_custom_dataset:
                    payload = await self.step_once()
                    await self.broadcast(payload)
            except asyncio.CancelledError:
                break
            except Exception:
                # Keep loop alive resiliently on transient errors
                await asyncio.sleep(1.0)

    def start_background_loop(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._stream_loop())

    async def stop_background_loop(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
