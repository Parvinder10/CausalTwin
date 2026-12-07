from __future__ import annotations

import io
from typing import List, Optional, Tuple

import numpy as np
import pandas as pd

from backend.models.schemas import VariableSpec


def ingest_heterogeneous_csv(
    raw_bytes: bytes,
    target_column: Optional[str] = None,
    controllable_columns: Optional[List[str]] = None,
) -> Tuple[pd.DataFrame, List[VariableSpec], str]:
    """Ingest heterogeneous time-series & event CSV data.
    Automatically detects target failure column, encodes discrete event columns,
    drops pure timestamp/ID strings, and builds VariableSpec metadata."""
    df = pd.read_csv(io.BytesIO(raw_bytes))
    if df.empty or len(df) < 20:
        raise ValueError("CSV must contain at least 20 rows of time-series observations.")

    controllable_set = set(controllable_columns or [])

    # Drop obvious timestamp / index columns if non-numeric
    drop_cols: List[str] = []
    for col in df.columns:
        low = col.lower()
        if any(k in low for k in ("timestamp", "time", "date", "datetime", "uuid", "id")) and not pd.api.types.is_numeric_dtype(df[col]):
            drop_cols.append(col)
    df = df.drop(columns=drop_cols)

    # Encode low-cardinality categorical/event strings as numeric event flags (0/1 or ordinal)
    event_cols: set[str] = set()
    for col in list(df.columns):
        if not pd.api.types.is_numeric_dtype(df[col]):
            nunique = df[col].nunique(dropna=True)
            if nunique <= 12:
                # Encode non-nominal/non-normal state as 1 if binary-like, else factorize
                codes, _ = pd.factorize(df[col].fillna("none"))
                df[col] = codes.astype(float)
                event_cols.add(col)
            else:
                df = df.drop(columns=[col])

    # Interpolate missing numeric values safely
    df = df.apply(pd.to_numeric, errors="coerce").ffill().bfill().dropna()
    if len(df) < 20 or len(df.columns) < 3:
        raise ValueError("Need at least 3 numeric/event columns and 20 valid rows after cleaning.")

    # Infer target failure column if not explicitly given
    if target_column and target_column in df.columns:
        target = target_column
    else:
        candidates = [
            c
            for c in df.columns
            if any(k in c.lower() for k in ("fail", "fault", "risk", "outage", "anomaly", "error_prob", "target"))
        ]
        target = candidates[-1] if candidates else str(df.columns[-1])

    # Ensure target is bounded in (0.001, 0.999) as probability
    t_vals = df[target].to_numpy(dtype=float)
    if np.max(t_vals) > 1.0 or np.min(t_vals) < 0.0:
        # Min-max normalize to probability range
        t_min, t_max = float(np.min(t_vals)), float(np.max(t_vals))
        denom = max(t_max - t_min, 1e-6)
        df[target] = np.clip((t_vals - t_min) / denom, 0.01, 0.99)
    elif np.array_equal(np.unique(t_vals), np.array([0.0, 1.0])):
        # Smooth binary failure labels slightly for logit SCM stability
        df[target] = np.where(t_vals > 0.5, 0.92, 0.06)
    else:
        df[target] = np.clip(t_vals, 0.001, 0.999)

    specs: List[VariableSpec] = []
    for col in df.columns:
        vals = df[col].to_numpy(dtype=float)
        c_min = float(np.min(vals))
        c_max = float(np.max(vals))
        span = max(c_max - c_min, 1e-3)
        c_nom = float(np.median(vals))

        if col == target:
            cat = "target"
            ctrl = False
            c_min, c_max = 0.001, 0.999
        elif col in event_cols or "event" in col.lower() or "flag" in col.lower():
            cat = "event"
            ctrl = False
        elif col in controllable_set or any(
            k in col.lower()
            for k in ("rpm", "flow", "pressure", "setpoint", "throttle", "replicas", "fan", "freq", "limit", "ttl", "control")
        ):
            cat = "control"
            ctrl = True
        elif any(k in col.lower() for k in ("ambient", "demand", "traffic", "external", "weather")):
            cat = "environment"
            ctrl = False
        else:
            cat = "sensor"
            ctrl = False

        # Fallback: if no controllable variable was tagged, mark top variance non-target non-event numeric col controllable
        specs.append(
            VariableSpec(
                name=col,
                label=col.replace("_", " ").title(),
                unit="",
                category=cat,
                controllable=ctrl,
                min_val=round(c_min - 0.1 * span if cat != "target" else 0.001, 4),
                max_val=round(c_max + 0.1 * span if cat != "target" else 0.999, 4),
                nominal_val=round(c_nom, 4),
                cost_weight=1.0,
                description=f"Ingested {cat} stream '{col}'.",
            )
        )

    # Ensure at least 1 controllable lever exists if user didn't specify
    if not any(s.controllable for s in specs):
        for s in specs:
            if s.name != target and s.category != "event":
                s.controllable = True
                s.category = "control"
                break

    return df, specs, target
