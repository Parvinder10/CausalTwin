from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from backend.models.schemas import ScenarioSummary, VariableSpec


def _sigmoid(x: float) -> float:
    return float(1.0 / (1.0 + np.exp(-np.clip(x, -20.0, 20.0))))


@dataclass
class TwinScenario:
    id: str
    name: str
    domain: str
    description: str
    target_node: str
    specs: List[VariableSpec]
    fault_presets: Dict[str, str] = field(default_factory=dict)

    def step(
        self,
        rng: np.random.Generator,
        prev_state: Optional[Dict[str, float]],
        overrides: Dict[str, float],
        fault_mode: Optional[str] = None,
        fault_magnitude: float = 1.0,
        exploration_noise: float = 1.0,
    ) -> Tuple[Dict[str, float], Optional[Tuple[str, str, str]]]:
        """Advance the ground-truth Structural Causal Model by one tick.
        Returns (state_dict, optional_event=(event_type, severity, message))."""
        raise NotImplementedError


class ManufacturingCNCScenario(TwinScenario):
    def __init__(self) -> None:
        super().__init__(
            id="manufacturing_cnc",
            name="Precision CNC & Thermal Assembly Twin",
            domain="Smart Manufacturing",
            description=(
                "High-speed 5-axis CNC spindle cell. Ambient heat and spindle speed drive both "
                "bearing temperature (causal failure pathway) and vibration/acoustic emissions "
                "(confounded & downstream symptoms)."
            ),
            target_node="failure_prob",
            fault_presets={
                "thermal_cascade": "Spindle overspeed + coolant degradation thermal runaway",
                "coolant_drop": "Primary coolant pump pressure drop",
                "load_surge": "Ambient heatwave + high feed pressure surge",
            },
            specs=[
                VariableSpec(
                    name="ambient_temp",
                    label="Ambient Temp",
                    unit="°C",
                    category="environment",
                    controllable=False,
                    min_val=16.0,
                    max_val=42.0,
                    nominal_val=24.0,
                    cost_weight=2.0,
                    description="Shop floor ambient air temperature (exogenous).",
                ),
                VariableSpec(
                    name="spindle_rpm",
                    label="Spindle RPM",
                    unit="RPM",
                    category="control",
                    controllable=True,
                    min_val=1800.0,
                    max_val=5400.0,
                    nominal_val=3300.0,
                    cost_weight=1.1,
                    description="Main CNC spindle rotational speed (actionable lever).",
                ),
                VariableSpec(
                    name="coolant_flow",
                    label="Coolant Flow",
                    unit="L/min",
                    category="control",
                    controllable=True,
                    min_val=8.0,
                    max_val=30.0,
                    nominal_val=20.0,
                    cost_weight=0.75,
                    description="Closed-loop dielectric coolant flow rate (low-cost lever).",
                ),
                VariableSpec(
                    name="feed_pressure",
                    label="Feed Pressure",
                    unit="bar",
                    category="control",
                    controllable=True,
                    min_val=2.0,
                    max_val=8.5,
                    nominal_val=4.2,
                    cost_weight=1.4,
                    description="Hydraulic tool-head feed pressure.",
                ),
                VariableSpec(
                    name="thermal_event",
                    label="Valve Event",
                    unit="idx",
                    category="event",
                    controllable=False,
                    min_val=0.0,
                    max_val=1.0,
                    nominal_val=0.0,
                    cost_weight=2.0,
                    description="Discrete coolant bypass / lubrication micro-stall event.",
                ),
                VariableSpec(
                    name="bearing_temp",
                    label="Bearing Temp",
                    unit="°C",
                    category="sensor",
                    controllable=False,
                    min_val=35.0,
                    max_val=118.0,
                    nominal_val=58.0,
                    cost_weight=1.5,
                    description="Spindle ceramic bearing core temperature (causal mediator).",
                ),
                VariableSpec(
                    name="vibration_rms",
                    label="Vibration RMS",
                    unit="mm/s",
                    category="sensor",
                    controllable=False,
                    min_val=0.4,
                    max_val=14.0,
                    nominal_val=2.6,
                    cost_weight=1.5,
                    description="Housing accelerometer RMS (confounded by Spindle RPM & Feed).",
                ),
                VariableSpec(
                    name="acoustic_db",
                    label="Acoustic Emission",
                    unit="dBA",
                    category="sensor",
                    controllable=False,
                    min_val=50.0,
                    max_val=105.0,
                    nominal_val=67.0,
                    cost_weight=1.5,
                    description="Ultrasonic exhaust noise (downstream symptom of heat & vibration).",
                ),
                VariableSpec(
                    name="failure_prob",
                    label="Failure Risk",
                    unit="prob",
                    category="target",
                    controllable=False,
                    min_val=0.001,
                    max_val=0.999,
                    nominal_val=0.06,
                    cost_weight=1.0,
                    description="Predicted 15-min bearing seizure / thermal trip probability.",
                ),
            ],
        )

    def step(
        self,
        rng: np.random.Generator,
        prev_state: Optional[Dict[str, float]],
        overrides: Dict[str, float],
        fault_mode: Optional[str] = None,
        fault_magnitude: float = 1.0,
        exploration_noise: float = 1.0,
    ) -> Tuple[Dict[str, float], Optional[Tuple[str, str, str]]]:
        p = prev_state or {s.name: s.nominal_val for s in self.specs}
        event_info: Optional[Tuple[str, str, str]] = None

        # Exogenous ambient drift
        amb_target = 25.0 + (9.0 * fault_magnitude if fault_mode == "load_surge" else 3.0 if fault_mode == "thermal_cascade" else 0.0)
        ambient = 0.70 * p["ambient_temp"] + 0.30 * amb_target + rng.normal(0, 1.1 * exploration_noise)
        ambient = float(np.clip(ambient, 16.0, 42.0))

        # Control variables (follow overrides if operator/twin intervened, else setpoint + exploratory jitter)
        if "spindle_rpm" in overrides:
            rpm = float(overrides["spindle_rpm"]) + rng.normal(0, 15.0)
        else:
            rpm_target = 3350.0 + (1200.0 * fault_magnitude if fault_mode == "thermal_cascade" else 0.0)
            rpm = 0.55 * p["spindle_rpm"] + 0.45 * rpm_target + rng.normal(0, 220.0 * exploration_noise)
        rpm = float(np.clip(rpm, 1800.0, 5400.0))

        if "coolant_flow" in overrides:
            coolant = float(overrides["coolant_flow"]) + rng.normal(0, 0.12)
        else:
            cool_target = 19.5
            if fault_mode == "coolant_drop":
                cool_target = 10.0 - 1.0 * fault_magnitude
            elif fault_mode == "thermal_cascade":
                cool_target = 15.5
            coolant = 0.55 * p["coolant_flow"] + 0.45 * cool_target + rng.normal(0, 2.0 * exploration_noise)
        coolant = float(np.clip(coolant, 8.0, 30.0))

        if "feed_pressure" in overrides:
            feed = float(overrides["feed_pressure"]) + rng.normal(0, 0.05)
        else:
            feed_target = 4.2 + (2.4 * fault_magnitude if fault_mode == "load_surge" else 0.4 * fault_magnitude if fault_mode == "thermal_cascade" else 0.0)
            feed = 0.60 * p["feed_pressure"] + 0.40 * feed_target + rng.normal(0, 0.55 * exploration_noise)
        feed = float(np.clip(feed, 2.0, 8.5))

        # Discrete operational event (rare stochastic spike or fault-induced)
        ev_prob = 0.05 if fault_mode is None else 0.22
        thermal_ev = 1.0 if rng.random() < ev_prob else 0.0
        if thermal_ev > 0.5 and fault_mode is not None:
            event_info = (
                "COOLANT_BYPASS_PULSE",
                "warning",
                "Micro-cavitation pulse detected in spindle coolant manifold.",
            )

        # True structural equation for Bearing Temp (causal mediator)
        heat_gen = (
            24.5
            + 0.72 * ambient
            + 0.0135 * rpm
            + 2.55 * feed
            - 1.62 * coolant
            + 7.5 * thermal_ev
        )
        bearing_temp = 0.25 * p["bearing_temp"] + 0.75 * heat_gen + rng.normal(0, 1.1)
        bearing_temp = float(np.clip(bearing_temp, 35.0, 118.0))

        # Vibration RMS: confounded by spindle_rpm & feed_pressure, NO causal link to failure_prob!
        vib = (
            0.35
            + 0.00145 * rpm
            + 0.45 * feed
            + 0.20 * thermal_ev
            + rng.normal(0, 0.58)
        )
        vib = float(np.clip(vib, 0.4, 14.0))

        # Acoustic dB: pure downstream symptom of bearing_temp & vibration_rms
        acoustic = 44.0 + 0.18 * bearing_temp + 1.95 * vib + rng.normal(0, 2.1)
        acoustic = float(np.clip(acoustic, 50.0, 105.0))

        # True causal failure probability: nonlinear thermal runaway above ~71 C + feed overload + event
        logit_fail = (
            -3.3
            + 0.19 * (bearing_temp - 67.0)
            + 0.008 * max(0.0, bearing_temp - 71.0) ** 2
            + 0.32 * (feed - 4.3)
            + 0.80 * thermal_ev
            + rng.normal(0, 0.12)
        )
        fail_prob = float(np.clip(_sigmoid(logit_fail), 0.001, 0.999))

        return (
            {
                "ambient_temp": round(ambient, 3),
                "spindle_rpm": round(rpm, 2),
                "coolant_flow": round(coolant, 3),
                "feed_pressure": round(feed, 3),
                "thermal_event": round(thermal_ev, 1),
                "bearing_temp": round(bearing_temp, 3),
                "vibration_rms": round(vib, 3),
                "acoustic_db": round(acoustic, 3),
                "failure_prob": round(fail_prob, 4),
            },
            event_info,
        )


class CloudKubernetesScenario(TwinScenario):
    def __init__(self) -> None:
        super().__init__(
            id="cloud_k8s",
            name="Cloud Microservices & DB Mesh Twin",
            domain="Cloud Infrastructure",
            description=(
                "Distributed API gateway + Postgres pool cluster. Incoming RPS drives CPU and "
                "DB pool queueing, while Error Log Volume is a downstream symptom of saturation."
            ),
            target_node="failure_prob",
            fault_presets={
                "traffic_spike": "Ingress RPS surge saturating DB connection pool",
                "retry_storm": "Downstream timeout cascade & retry storm",
            },
            specs=[
                VariableSpec(
                    name="traffic_rps",
                    label="Ingress RPS",
                    unit="req/s",
                    category="environment",
                    controllable=False,
                    min_val=200.0,
                    max_val=4500.0,
                    nominal_val=1400.0,
                    cost_weight=2.0,
                    description="External API request rate (exogenous demand).",
                ),
                VariableSpec(
                    name="worker_replicas",
                    label="Pod Replicas",
                    unit="pods",
                    category="control",
                    controllable=True,
                    min_val=4.0,
                    max_val=40.0,
                    nominal_val=16.0,
                    cost_weight=1.2,
                    description="Kubernetes autoscaler active worker pods.",
                ),
                VariableSpec(
                    name="rate_limit_pct",
                    label="Rate Throttle",
                    unit="%",
                    category="control",
                    controllable=True,
                    min_val=0.0,
                    max_val=60.0,
                    nominal_val=5.0,
                    cost_weight=0.8,
                    description="Edge shed / non-critical traffic throttling percentage.",
                ),
                VariableSpec(
                    name="cache_ttl_sec",
                    label="Cache TTL",
                    unit="sec",
                    category="control",
                    controllable=True,
                    min_val=5.0,
                    max_val=180.0,
                    nominal_val=45.0,
                    cost_weight=0.6,
                    description="Redis read-through cache TTL reducing DB queries.",
                ),
                VariableSpec(
                    name="retry_event",
                    label="Retry Storm",
                    unit="idx",
                    category="event",
                    controllable=False,
                    min_val=0.0,
                    max_val=1.0,
                    nominal_val=0.0,
                    cost_weight=2.0,
                    description="Circuit-breaker half-open retry burst event.",
                ),
                VariableSpec(
                    name="db_pool_wait_ms",
                    label="DB Pool Wait",
                    unit="ms",
                    category="sensor",
                    controllable=False,
                    min_val=2.0,
                    max_val=450.0,
                    nominal_val=28.0,
                    cost_weight=1.5,
                    description="Database connection acquisition latency (causal bottleneck).",
                ),
                VariableSpec(
                    name="cpu_util_pct",
                    label="Cluster CPU",
                    unit="%",
                    category="sensor",
                    controllable=False,
                    min_val=8.0,
                    max_val=99.0,
                    nominal_val=42.0,
                    cost_weight=1.5,
                    description="Aggregate pod CPU utilization (partially confounded by RPS).",
                ),
                VariableSpec(
                    name="error_log_rate",
                    label="Log Emit Rate",
                    unit="msg/s",
                    category="sensor",
                    controllable=False,
                    min_val=1.0,
                    max_val=600.0,
                    nominal_val=24.0,
                    cost_weight=1.5,
                    description="Observability log volume (downstream symptom, non-causal).",
                ),
                VariableSpec(
                    name="failure_prob",
                    label="SLA Breach Risk",
                    unit="prob",
                    category="target",
                    controllable=False,
                    min_val=0.001,
                    max_val=0.999,
                    nominal_val=0.05,
                    cost_weight=1.0,
                    description="Probability of p99 > 2s SLA outage within 5 minutes.",
                ),
            ],
        )

    def step(
        self,
        rng: np.random.Generator,
        prev_state: Optional[Dict[str, float]],
        overrides: Dict[str, float],
        fault_mode: Optional[str] = None,
        fault_magnitude: float = 1.0,
        exploration_noise: float = 1.0,
    ) -> Tuple[Dict[str, float], Optional[Tuple[str, str, str]]]:
        p = prev_state or {s.name: s.nominal_val for s in self.specs}
        event_info: Optional[Tuple[str, str, str]] = None

        rps_target = 1400.0 + (1450.0 * fault_magnitude if fault_mode == "traffic_spike" else 750.0 if fault_mode == "retry_storm" else 0.0)
        rps = float(np.clip(0.55 * p["traffic_rps"] + 0.45 * rps_target + rng.normal(0, 180.0 * exploration_noise), 200.0, 4500.0))

        pods = float(overrides["worker_replicas"]) if "worker_replicas" in overrides else float(
            np.clip(0.55 * p["worker_replicas"] + 0.45 * (10.5 if fault_mode == "traffic_spike" else 16.0) + rng.normal(0, 3.2 * exploration_noise), 4.0, 40.0)
        )
        throttle = float(overrides["rate_limit_pct"]) if "rate_limit_pct" in overrides else float(
            np.clip(0.55 * p["rate_limit_pct"] + 0.45 * 5.0 + rng.normal(0, 6.0 * exploration_noise), 0.0, 60.0)
        )
        cache_ttl = float(overrides["cache_ttl_sec"]) if "cache_ttl_sec" in overrides else float(
            np.clip(0.55 * p["cache_ttl_sec"] + 0.45 * (18.0 if fault_mode == "retry_storm" else 48.0) + rng.normal(0, 14.0 * exploration_noise), 5.0, 180.0)
        )

        retry_ev = 1.0 if rng.random() < (0.28 if fault_mode == "retry_storm" else 0.05) else 0.0
        if retry_ev > 0.5 and fault_mode is not None:
            event_info = ("RETRY_STORM_BURST", "warning", "Upstream gateway triggered exponential retry burst.")

        effective_rps = rps * (1.0 - throttle / 100.0)
        cache_hit_factor = 1.0 - 0.42 * (cache_ttl / 180.0)
        db_load = (effective_rps * cache_hit_factor) / max(pods, 4.0)
        db_wait = float(np.clip(0.25 * p["db_pool_wait_ms"] + 0.75 * (8.0 + 0.72 * db_load + 48.0 * retry_ev + rng.normal(0, 7.0)), 2.0, 450.0))
        cpu = float(np.clip(12.0 + 0.022 * effective_rps - 0.85 * pods + 10.0 * retry_ev + rng.normal(0, 3.8), 8.0, 99.0))
        log_rate = float(np.clip(14.0 + 0.42 * db_wait + 0.95 * cpu + 40.0 * retry_ev + rng.normal(0, 18.0), 1.0, 600.0))

        logit_fail = -3.3 + 0.036 * (db_wait - 78.0) + 0.042 * (cpu - 66.0) + 0.90 * retry_ev + rng.normal(0, 0.14)
        fail_prob = float(np.clip(_sigmoid(logit_fail), 0.001, 0.999))

        return (
            {
                "traffic_rps": round(rps, 1),
                "worker_replicas": round(pods, 1),
                "rate_limit_pct": round(throttle, 2),
                "cache_ttl_sec": round(cache_ttl, 1),
                "retry_event": round(retry_ev, 1),
                "db_pool_wait_ms": round(db_wait, 2),
                "cpu_util_pct": round(cpu, 2),
                "error_log_rate": round(log_rate, 1),
                "failure_prob": round(fail_prob, 4),
            },
            event_info,
        )


class EnergyGridScenario(TwinScenario):
    def __init__(self) -> None:
        super().__init__(
            id="energy_grid",
            name="HV Substation & BESS Microgrid Twin",
            domain="Energy Systems",
            description=(
                "Grid-scale battery inverter & step-up transformer twin. High grid demand and switching "
                "frequency heat transformer oil while acoustic bus hum acts as a correlated non-causal indicator."
            ),
            target_node="failure_prob",
            fault_presets={
                "peak_harmonic": "Peak grid load + switching harmonic thermal stress",
                "cooling_stall": "Transformer forced-air cooling bank derating",
            },
            specs=[
                VariableSpec(
                    name="grid_demand_mw",
                    label="Grid Demand",
                    unit="MW",
                    category="environment",
                    controllable=False,
                    min_val=15.0,
                    max_val=95.0,
                    nominal_val=48.0,
                    cost_weight=2.0,
                    description="Regional grid power draw (exogenous).",
                ),
                VariableSpec(
                    name="inverter_freq_khz",
                    label="Switching Freq",
                    unit="kHz",
                    category="control",
                    controllable=True,
                    min_val=4.0,
                    max_val=20.0,
                    nominal_val=10.5,
                    cost_weight=1.0,
                    description="IGBT inverter PWM switching frequency.",
                ),
                VariableSpec(
                    name="cooling_fan_pct",
                    label="Cooling Bank",
                    unit="%",
                    category="control",
                    controllable=True,
                    min_val=20.0,
                    max_val=100.0,
                    nominal_val=60.0,
                    cost_weight=0.7,
                    description="Forced-air oil radiator fan speed duty cycle.",
                ),
                VariableSpec(
                    name="reactive_var_comp",
                    label="VAR Shunt",
                    unit="MVAR",
                    category="control",
                    controllable=True,
                    min_val=0.0,
                    max_val=25.0,
                    nominal_val=10.0,
                    cost_weight=1.2,
                    description="Static VAR compensator reactive power injection.",
                ),
                VariableSpec(
                    name="grid_transient_event",
                    label="Line Sag Event",
                    unit="idx",
                    category="event",
                    controllable=False,
                    min_val=0.0,
                    max_val=1.0,
                    nominal_val=0.0,
                    cost_weight=2.0,
                    description="Sub-cycle voltage sag transient event.",
                ),
                VariableSpec(
                    name="transformer_oil_c",
                    label="Oil Temp",
                    unit="°C",
                    category="sensor",
                    controllable=False,
                    min_val=38.0,
                    max_val=115.0,
                    nominal_val=62.0,
                    cost_weight=1.5,
                    description="Step-up transformer dielectric oil top temperature.",
                ),
                VariableSpec(
                    name="harmonic_thd_pct",
                    label="Harmonic THD",
                    unit="%",
                    category="sensor",
                    controllable=False,
                    min_val=0.8,
                    max_val=14.0,
                    nominal_val=3.2,
                    cost_weight=1.5,
                    description="Total harmonic distortion on HV bus.",
                ),
                VariableSpec(
                    name="bus_hum_db",
                    label="Magnetostriction Hum",
                    unit="dBA",
                    category="sensor",
                    controllable=False,
                    min_val=45.0,
                    max_val=96.0,
                    nominal_val=62.0,
                    cost_weight=1.5,
                    description="Core hum acoustic sensor (downstream symptom).",
                ),
                VariableSpec(
                    name="failure_prob",
                    label="Relay Trip Risk",
                    unit="prob",
                    category="target",
                    controllable=False,
                    min_val=0.001,
                    max_val=0.999,
                    nominal_val=0.05,
                    cost_weight=1.0,
                    description="Probability of Buchholz / over-temp protection relay trip.",
                ),
            ],
        )

    def step(
        self,
        rng: np.random.Generator,
        prev_state: Optional[Dict[str, float]],
        overrides: Dict[str, float],
        fault_mode: Optional[str] = None,
        fault_magnitude: float = 1.0,
        exploration_noise: float = 1.0,
    ) -> Tuple[Dict[str, float], Optional[Tuple[str, str, str]]]:
        p = prev_state or {s.name: s.nominal_val for s in self.specs}
        event_info: Optional[Tuple[str, str, str]] = None

        demand_t = 48.0 + (36.0 * fault_magnitude if fault_mode == "peak_harmonic" else 14.0 if fault_mode == "cooling_stall" else 0.0)
        demand = float(np.clip(0.55 * p["grid_demand_mw"] + 0.45 * demand_t + rng.normal(0, 4.5 * exploration_noise), 15.0, 95.0))

        freq = float(overrides["inverter_freq_khz"]) if "inverter_freq_khz" in overrides else float(
            np.clip(0.55 * p["inverter_freq_khz"] + 0.45 * (17.5 if fault_mode == "peak_harmonic" else 10.5) + rng.normal(0, 1.8 * exploration_noise), 4.0, 20.0)
        )
        fan = float(overrides["cooling_fan_pct"]) if "cooling_fan_pct" in overrides else float(
            np.clip(0.55 * p["cooling_fan_pct"] + 0.45 * (25.0 if fault_mode == "cooling_stall" else 62.0) + rng.normal(0, 7.5 * exploration_noise), 20.0, 100.0)
        )
        var_comp = float(overrides["reactive_var_comp"]) if "reactive_var_comp" in overrides else float(
            np.clip(0.60 * p["reactive_var_comp"] + 0.40 * 10.0 + rng.normal(0, 2.5 * exploration_noise), 0.0, 25.0)
        )

        sag_ev = 1.0 if rng.random() < (0.25 if fault_mode else 0.04) else 0.0
        if sag_ev > 0.5 and fault_mode is not None:
            event_info = ("HV_SUBCYCLE_SAG", "warning", "Grid voltage sag transient increased inverter reactive stress.")

        thd = float(np.clip(0.9 + 0.30 * freq + 0.035 * demand - 0.16 * var_comp + 1.6 * sag_ev + rng.normal(0, 0.55), 0.8, 14.0))
        oil_target = 44.0 + 0.48 * demand + 1.05 * freq + 1.25 * thd - 0.38 * fan + 5.5 * sag_ev
        oil_temp = float(np.clip(0.25 * p["transformer_oil_c"] + 0.75 * oil_target + rng.normal(0, 1.3), 38.0, 115.0))
        hum = float(np.clip(38.0 + 0.34 * oil_temp + 1.55 * thd + rng.normal(0, 3.4), 45.0, 96.0))

        logit_fail = -3.1 + 0.19 * (oil_temp - 68.0) + 0.32 * (thd - 4.6) + 0.8 * sag_ev + rng.normal(0, 0.14)
        fail_prob = float(np.clip(_sigmoid(logit_fail), 0.001, 0.999))

        return (
            {
                "grid_demand_mw": round(demand, 2),
                "inverter_freq_khz": round(freq, 2),
                "cooling_fan_pct": round(fan, 1),
                "reactive_var_comp": round(var_comp, 2),
                "grid_transient_event": round(sag_ev, 1),
                "transformer_oil_c": round(oil_temp, 2),
                "harmonic_thd_pct": round(thd, 2),
                "bus_hum_db": round(hum, 2),
                "failure_prob": round(fail_prob, 4),
            },
            event_info,
        )


SCENARIOS: Dict[str, TwinScenario] = {
    "manufacturing_cnc": ManufacturingCNCScenario(),
    "cloud_k8s": CloudKubernetesScenario(),
    "energy_grid": EnergyGridScenario(),
}


def list_scenarios() -> List[ScenarioSummary]:
    return [
        ScenarioSummary(
            id=s.id,
            name=s.name,
            domain=s.domain,
            description=s.description,
            failure_node=s.target_node,
            variables_count=len(s.specs),
        )
        for s in SCENARIOS.values()
    ]


def generate_initial_history(
    scenario: TwinScenario, n_rows: int = 180, seed: int = 42
) -> pd.DataFrame:
    """Generate historical telemetry with independent control/driver sweeps across regimes
    so PC-Stable causal discovery cleanly identifies orthogonal mechanisms without confounded lockstep."""
    rng = np.random.default_rng(seed)
    rows: List[Dict[str, float]] = []
    state: Optional[Dict[str, float]] = None
    ctrl_specs = [s for s in scenario.specs if s.controllable]
    for i in range(n_rows):
        overrides: Dict[str, float] = {}
        # Independent staggered single-lever sweeps so controls remain statistically separable
        if ctrl_specs:
            def _sweep_target(sp: VariableSpec) -> float:
                up = sp.max_val - sp.nominal_val
                dn = sp.nominal_val - sp.min_val
                if up >= dn:
                    return float(np.clip(sp.nominal_val + 0.65 * up, sp.min_val, sp.max_val))
                return float(np.clip(sp.nominal_val - 0.65 * dn, sp.min_val, sp.max_val))

            if 25 <= i <= 45:
                overrides[ctrl_specs[0].name] = _sweep_target(ctrl_specs[0])
            elif 60 <= i <= 80 and len(ctrl_specs) > 1:
                overrides[ctrl_specs[1].name] = _sweep_target(ctrl_specs[1])
            elif 95 <= i <= 115 and len(ctrl_specs) > 2:
                overrides[ctrl_specs[2].name] = _sweep_target(ctrl_specs[2])

        fault = None
        if 130 <= i <= 145:
            fault = next(iter(scenario.fault_presets.keys()))

        state, _ = scenario.step(
            rng=rng,
            prev_state=state,
            overrides=overrides,
            fault_mode=fault,
            fault_magnitude=0.95,
            exploration_noise=1.35,
        )
        rows.append(state)
    return pd.DataFrame(rows)
