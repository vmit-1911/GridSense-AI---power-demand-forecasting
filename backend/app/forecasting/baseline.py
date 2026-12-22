from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from app.ingestion.parquet_reader import ParquetDataAccess, _classify_partition
from app.metrics.evaluator import compute_mae, compute_peak_wape, compute_wape

PRIMARY_FEEDER_COL = "METER_CODE"
PRIMARY_TS_COL = "INTERVAL_END_TIME"
PRIMARY_ENERGY_COL = "Int-kWh-I"


def evaluate_previous_week_baseline(
    reader: ParquetDataAccess,
    max_val_files: Optional[int] = None,
    max_row_groups_per_file: Optional[int] = None,
) -> Dict[str, Any]:
    """Evaluate baseline(t) = actual(t - 7 days) on the validation partition (Aug-Sep 2026).

    Never uses hidden October 2026 actuals.
    Streams validation and late-July/August/September row groups without loading all 45M rows.
    """
    raw_files = reader.fetch_manifest_files()
    parquet_files = [f for f in raw_files if f.get("path", "").endswith(".parquet")]

    val_files = [f for f in parquet_files if _classify_partition(f["path"]) == "validation"]
    if max_val_files is not None:
        val_files = val_files[:max_val_files]

    # Build lookup of historical actuals: (meter_code, timestamp) -> Int-kWh-I
    # We also check the last train file (July 2026) so early August has t - 7 days.
    train_files = sorted(
        [f for f in parquet_files if _classify_partition(f["path"]) == "train"],
        key=lambda x: x["path"],
    )
    history_sources = (train_files[-1:] if train_files else []) + val_files

    actuals: Dict[Tuple[str, datetime], float] = {}
    val_records: List[Tuple[str, datetime, float]] = []
    excluded_null_or_neg = 0

    for entry in history_sources:
        part = _classify_partition(entry["path"])
        rg_count = 0
        for rg_table in reader.iter_remote_row_groups(
            entry, columns=[PRIMARY_FEEDER_COL, PRIMARY_TS_COL, PRIMARY_ENERGY_COL]
        ):
            rg_count += 1
            if max_row_groups_per_file is not None and rg_count > max_row_groups_per_file:
                break

            # Filter out nulls
            valid_mask = pc.and_(
                pc.is_valid(rg_table[PRIMARY_FEEDER_COL]),
                pc.and_(
                    pc.is_valid(rg_table[PRIMARY_TS_COL]),
                    pc.is_valid(rg_table[PRIMARY_ENERGY_COL]),
                ),
            )
            filtered = rg_table.filter(valid_mask)
            excluded_null_or_neg += rg_table.num_rows - filtered.num_rows

            meters = filtered[PRIMARY_FEEDER_COL].to_pylist()
            timestamps = filtered[PRIMARY_TS_COL].to_pylist()
            energies = filtered[PRIMARY_ENERGY_COL].to_pylist()

            for m, ts, e in zip(meters, timestamps, energies):
                if e < 0:
                    excluded_null_or_neg += 1
                    continue
                key = (str(m), ts)
                actuals[key] = float(e)
                if part == "validation":
                    val_records.append((str(m), ts, float(e)))

    y_true_list: List[float] = []
    y_pred_list: List[float] = []
    hours_list: List[int] = []
    missing_lag_count = 0

    for meter, ts, actual_val in val_records:
        lag_ts = ts - timedelta(days=7)
        pred_val = actuals.get((meter, lag_ts))
        if pred_val is None:
            missing_lag_count += 1
            continue
        y_true_list.append(actual_val)
        y_pred_list.append(pred_val)
        hours_list.append(ts.hour)

    y_true = np.array(y_true_list, dtype=np.float64)
    y_pred = np.array(y_pred_list, dtype=np.float64)
    hours = np.array(hours_list, dtype=np.int32)

    total_val = len(val_records)
    evaluated = len(y_true)
    coverage_pct = (evaluated / total_val * 100.0) if total_val > 0 else 0.0

    return {
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "baseline_method": "previous_week_same_slot (t - 7 days)",
        "challenge_horizon_note": (
            "Hidden test partition (October 2026) contains only METER_CODE and "
            "INTERVAL_END_TIME without actuals, indicating one-shot full-month "
            "evaluation. A pure t - 7d lag can only cover the first 7 days of "
            "October unless recursive or seasonal fallback is used."
        ),
        "validation_total_records": total_val,
        "validation_evaluated_records": evaluated,
        "missing_lag_records": missing_lag_count,
        "excluded_null_or_negative": excluded_null_or_neg,
        "validation_coverage_pct": round(coverage_pct, 2),
        "metrics": {
            "wape": compute_wape(y_true, y_pred),
            "mae": compute_mae(y_true, y_pred),
            "peak_wape_18_22": compute_peak_wape(y_true, y_pred, hours),
        },
    }
