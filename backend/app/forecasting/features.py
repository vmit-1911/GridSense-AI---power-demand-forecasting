from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
import numpy as np

FEATURE_NAMES: List[str] = [
    "meter_idx",
    "hour",
    "minute",
    "slot_of_day",
    "day_of_week",
    "day_of_month",
    "month",
    "lag_7d",
    "lag_1d",
    "rolling_mean_4",
    "trend_1d_7d",
]


def build_features_for_step(
    meter_idx: int,
    meter_code: str,
    ts: datetime,
    history: Dict[Tuple[str, datetime], float],
) -> Tuple[np.ndarray, float]:
    """Build leakage-safe feature vector for (meter_code, ts) using only `history`.

    `history` contains only pre-horizon actuals or previously generated recursive
    predictions. Held-out actuals are never accessed.
    Returns (feature_vector, baseline_lag_7d).
    """
    lag_7d = history.get((meter_code, ts - timedelta(days=7)))
    if lag_7d is None:
        return np.empty(0, dtype=np.float32), -1.0

    lag_1d = history.get((meter_code, ts - timedelta(days=1)), lag_7d)

    # Recent 4-slot (1 hour) rolling mean from 1 day ago (or t - 15m..60m if available)
    recent_vals: List[float] = []
    for k in range(1, 5):
        v = history.get((meter_code, ts - timedelta(minutes=15 * k)))
        if v is not None:
            recent_vals.append(v)
    rolling_mean_4 = float(np.mean(recent_vals)) if recent_vals else lag_1d

    trend_1d_7d = lag_1d - lag_7d
    slot_of_day = ts.hour * 4 + (ts.minute // 15)

    vec = np.array(
        [
            float(meter_idx),
            float(ts.hour),
            float(ts.minute),
            float(slot_of_day),
            float(ts.weekday()),
            float(ts.day),
            float(ts.month),
            float(lag_7d),
            float(lag_1d),
            float(rolling_mean_4),
            float(trend_1d_7d),
        ],
        dtype=np.float32,
    )
    return vec, float(lag_7d)


FEATURE_NAMES_HIERARCHY: List[str] = FEATURE_NAMES + [
    "circle_idx",
    "division_idx",
    "substation_idx",
    "multiplying_factor",
]


def build_features_v2(
    meter_idx: int,
    meter_code: str,
    ts: datetime,
    history: Dict[Tuple[str, datetime], float],
    hierarchy: Optional[Tuple[int, int, int, float]] = None,
) -> Tuple[np.ndarray, float]:
    """Build leakage-safe feature vector with optional feeder_master hierarchy fields."""
    base_vec, lag_7d = build_features_for_step(meter_idx, meter_code, ts, history)
    if base_vec.size == 0 or hierarchy is None:
        return base_vec, lag_7d
    c_idx, d_idx, s_idx, mf = hierarchy
    hier_vec = np.array([float(c_idx), float(d_idx), float(s_idx), float(mf)], dtype=np.float32)
    return np.concatenate([base_vec, hier_vec]), lag_7d
