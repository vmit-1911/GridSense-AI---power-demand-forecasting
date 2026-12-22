from typing import Optional
import numpy as np


def compute_wape(y_true: np.ndarray, y_pred: np.ndarray) -> Optional[float]:
    """Weighted Absolute Percentage Error. Returns None if denominator is zero or empty."""
    if len(y_true) == 0 or len(y_pred) == 0:
        return None
    denom = float(np.sum(np.abs(y_true)))
    if denom == 0.0:
        return None
    return float(np.sum(np.abs(y_true - y_pred)) / denom)


def compute_mae(y_true: np.ndarray, y_pred: np.ndarray) -> Optional[float]:
    """Mean Absolute Error. Returns None if empty."""
    if len(y_true) == 0 or len(y_pred) == 0:
        return None
    return float(np.mean(np.abs(y_true - y_pred)))


def compute_peak_wape(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    hours: np.ndarray,
    peak_start_hour: int = 18,
    peak_end_hour: int = 22,
) -> Optional[float]:
    """WAPE restricted to peak evening hours (default 18:00-22:00)."""
    if len(y_true) == 0 or len(y_pred) == 0 or len(hours) == 0:
        return None
    mask = (hours >= peak_start_hour) & (hours < peak_end_hour)
    if not np.any(mask):
        return None
    return compute_wape(y_true[mask], y_pred[mask])
