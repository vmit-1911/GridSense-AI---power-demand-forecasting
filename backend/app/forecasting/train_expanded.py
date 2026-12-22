import json
import time
import tracemalloc
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple
import lightgbm as lgb
import numpy as np
import pyarrow.compute as pc

from app.forecasting.features import FEATURE_NAMES, build_features_for_step
from app.forecasting.train_lgbm import ARTIFACTS_DIR, LGBM_PARAMS
from app.ingestion.parquet_reader import ParquetDataAccess, _classify_partition
from app.metrics.evaluator import compute_mae, compute_peak_wape, compute_wape

PRIMARY_FEEDER_COL = "METER_CODE"
PRIMARY_TS_COL = "INTERVAL_END_TIME"
PRIMARY_ENERGY_COL = "Int-kWh-I"


def train_expanded_lgbm(
    reader: ParquetDataAccess,
    target_train_rows: int = 3_000_000,
    max_val_rows: int = 200_000,
    num_boost_round: int = 300,
    early_stopping_rounds: int = 30,
) -> Dict[str, Any]:
    """Train expanded LightGBM residual model (~3M rows across Oct 2025-Jul 2026).

    Preserves month, feeder, and time-of-day diversity by sampling across all
    training files. Saves to separate v2-expanded-3m artifacts.
    """
    tracemalloc.start()
    t0 = time.perf_counter()

    raw_files = reader.fetch_manifest_files()
    parquet_files = [f for f in raw_files if f.get("path", "").endswith(".parquet")]

    train_files = sorted(
        [f for f in parquet_files if _classify_partition(f["path"]) == "train"],
        key=lambda x: x["path"],
    )
    val_files = sorted(
        [f for f in parquet_files if _classify_partition(f["path"]) == "validation"],
        key=lambda x: x["path"],
    )

    per_file_cap = max(1, target_train_rows // max(1, len(train_files)))
    meter_to_idx: Dict[str, int] = {}
    history: Dict[Tuple[str, datetime], float] = {}

    X_train_list: List[np.ndarray] = []
    y_train_res_list: List[float] = []

    for entry in train_files:
        file_rows = 0
        for rg_table in reader.iter_remote_row_groups(
            entry, columns=[PRIMARY_FEEDER_COL, PRIMARY_TS_COL, PRIMARY_ENERGY_COL]
        ):
            valid_mask = pc.and_(
                pc.is_valid(rg_table[PRIMARY_FEEDER_COL]),
                pc.and_(
                    pc.is_valid(rg_table[PRIMARY_TS_COL]),
                    pc.is_valid(rg_table[PRIMARY_ENERGY_COL]),
                ),
            )
            filtered = rg_table.filter(valid_mask)
            meters = filtered[PRIMARY_FEEDER_COL].to_pylist()
            timestamps = filtered[PRIMARY_TS_COL].to_pylist()
            energies = filtered[PRIMARY_ENERGY_COL].to_pylist()

            for m, ts, e in zip(meters, timestamps, energies):
                if e < 0:
                    continue
                m_str = str(m)
                if m_str not in meter_to_idx:
                    meter_to_idx[m_str] = len(meter_to_idx)
                m_idx = meter_to_idx[m_str]
                val_e = float(e)

                vec, lag_7d = build_features_for_step(m_idx, m_str, ts, history)
                if vec.size > 0:
                    X_train_list.append(vec)
                    y_train_res_list.append(val_e - lag_7d)
                    file_rows += 1

                history[(m_str, ts)] = val_e
                if file_rows >= per_file_cap or len(X_train_list) >= target_train_rows:
                    break
            if file_rows >= per_file_cap or len(X_train_list) >= target_train_rows:
                break
        if len(X_train_list) >= target_train_rows:
            break

    X_train = np.vstack(X_train_list)
    y_train = np.array(y_train_res_list, dtype=np.float32)

    split_idx = int(len(X_train) * 0.85)
    X_tr, X_es = X_train[:split_idx], X_train[split_idx:]
    y_tr, y_es = y_train[:split_idx], y_train[split_idx:]

    dtrain = lgb.Dataset(X_tr, label=y_tr, feature_name=FEATURE_NAMES)
    dval = lgb.Dataset(X_es, label=y_es, feature_name=FEATURE_NAMES, reference=dtrain)

    model = lgb.train(
        LGBM_PARAMS,
        dtrain,
        num_boost_round=num_boost_round,
        valid_sets=[dval],
        callbacks=[lgb.early_stopping(stopping_rounds=early_stopping_rounds, verbose=False)],
    )

    # Fair one-shot recursive holdout evaluation
    holdout_records: List[Tuple[str, datetime, float]] = []
    for entry in val_files[:1]:
        for rg_table in reader.iter_remote_row_groups(
            entry, columns=[PRIMARY_FEEDER_COL, PRIMARY_TS_COL, PRIMARY_ENERGY_COL]
        ):
            valid_mask = pc.and_(
                pc.is_valid(rg_table[PRIMARY_FEEDER_COL]),
                pc.and_(
                    pc.is_valid(rg_table[PRIMARY_TS_COL]),
                    pc.is_valid(rg_table[PRIMARY_ENERGY_COL]),
                ),
            )
            filtered = rg_table.filter(valid_mask)
            meters = filtered[PRIMARY_FEEDER_COL].to_pylist()
            timestamps = filtered[PRIMARY_TS_COL].to_pylist()
            energies = filtered[PRIMARY_ENERGY_COL].to_pylist()

            for m, ts, e in zip(meters, timestamps, energies):
                if e < 0:
                    continue
                holdout_records.append((str(m), ts, float(e)))
                if len(holdout_records) >= max_val_rows:
                    break
            if len(holdout_records) >= max_val_rows:
                break
        if len(holdout_records) >= max_val_rows:
            break

    holdout_records.sort(key=lambda x: x[1])

    y_true_eval: List[float] = []
    y_base_eval: List[float] = []
    y_lgbm_eval: List[float] = []
    hours_eval: List[int] = []
    excluded_missing_lag = 0

    for m_str, ts, actual_val in holdout_records:
        m_idx = meter_to_idx.get(m_str, -1)
        vec, lag_7d = build_features_for_step(m_idx, m_str, ts, history)
        if vec.size == 0:
            excluded_missing_lag += 1
            continue

        pred_res = float(model.predict(vec.reshape(1, -1))[0])
        final_pred = max(0.0, lag_7d + pred_res)
        history[(m_str, ts)] = final_pred

        y_true_eval.append(actual_val)
        y_base_eval.append(max(0.0, lag_7d))
        y_lgbm_eval.append(final_pred)
        hours_eval.append(ts.hour)

    y_true_arr = np.array(y_true_eval, dtype=np.float64)
    y_base_arr = np.array(y_base_eval, dtype=np.float64)
    y_lgbm_arr = np.array(y_lgbm_eval, dtype=np.float64)
    hours_arr = np.array(hours_eval, dtype=np.int32)

    base_wape = compute_wape(y_true_arr, y_base_arr)
    base_mae = compute_mae(y_true_arr, y_base_arr)
    base_peak = compute_peak_wape(y_true_arr, y_base_arr, hours_arr)

    lgbm_wape = compute_wape(y_true_arr, y_lgbm_arr)
    lgbm_mae = compute_mae(y_true_arr, y_lgbm_arr)
    lgbm_peak = compute_peak_wape(y_true_arr, y_lgbm_arr, hours_arr)

    abs_imp = round((base_wape - lgbm_wape) * 100.0, 2) if base_wape and lgbm_wape is not None else None
    rel_imp = round((base_wape - lgbm_wape) / base_wape * 100.0, 2) if base_wape and lgbm_wape is not None else None

    duration_sec = round(time.perf_counter() - t0, 2)
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    peak_ram_mb = round(peak_bytes / (1024 * 1024), 2)

    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    model_path = ARTIFACTS_DIR / "lgbm_residual_v2_3m.txt"
    model.save_model(str(model_path))

    passed_validation = bool(lgbm_wape is not None and base_wape is not None and lgbm_wape < base_wape)

    metadata = {
        "model_version": "v2-expanded-3m",
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "model_type": "LightGBM Residual Regressor (Expanded 3M)",
        "model_artifact": str(model_path),
        "production_ready": passed_validation,
        "best_iteration": model.best_iteration,
        "training_duration_sec": duration_sec,
        "peak_ram_mb": peak_ram_mb,
        "training_rows_used": int(len(X_train)),
        "unique_feeders_in_train": len(meter_to_idx),
        "holdout_total_records": len(holdout_records),
        "holdout_evaluated_records": len(y_true_eval),
        "excluded_missing_lag": excluded_missing_lag,
        "feature_schema": FEATURE_NAMES,
        "comparison": {
            "baseline_t_minus_7d": {
                "wape": base_wape,
                "mae": base_mae,
                "peak_wape_18_22": base_peak,
            },
            "lgbm_residual": {
                "wape": lgbm_wape,
                "mae": lgbm_mae,
                "peak_wape_18_22": lgbm_peak,
            },
            "absolute_wape_improvement_pct": abs_imp,
            "relative_wape_improvement_pct": rel_imp,
        },
    }

    meta_path = ARTIFACTS_DIR / "model_metadata_v2_3m.json"
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2)

    return metadata
