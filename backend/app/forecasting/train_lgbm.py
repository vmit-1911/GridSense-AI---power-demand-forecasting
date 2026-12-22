import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import lightgbm as lgb
import numpy as np
import pyarrow.compute as pc

from app.forecasting.features import FEATURE_NAMES, build_features_for_step
from app.ingestion.parquet_reader import ParquetDataAccess, _classify_partition
from app.metrics.evaluator import compute_mae, compute_peak_wape, compute_wape

PRIMARY_FEEDER_COL = "METER_CODE"
PRIMARY_TS_COL = "INTERVAL_END_TIME"
PRIMARY_ENERGY_COL = "Int-kWh-I"

ARTIFACTS_DIR = Path(__file__).resolve().parents[2] / "artifacts"

LGBM_PARAMS: Dict[str, Any] = {
    "objective": "regression",
    "boosting_type": "gbdt",
    "learning_rate": 0.05,
    "num_leaves": 31,
    "max_bin": 63,
    "feature_fraction": 0.85,
    "bagging_fraction": 0.8,
    "bagging_freq": 1,
    "min_child_samples": 100,
    "lambda_l1": 0.1,
    "lambda_l2": 1.0,
    "n_jobs": 8,
    "verbose": -1,
    "random_state": 42,
}


def train_and_evaluate_lgbm(
    reader: ParquetDataAccess,
    max_train_rows: int = 500_000,
    max_val_rows: int = 200_000,
    num_boost_round: int = 300,
    early_stopping_rounds: int = 30,
) -> Dict[str, Any]:
    """Train LightGBM residual model and run leakage-safe one-shot recursive validation."""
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

    meter_to_idx: Dict[str, int] = {}
    history: Dict[Tuple[str, datetime], float] = {}

    X_train_list: List[np.ndarray] = []
    y_train_res_list: List[float] = []

    # 1. Stream training data from the latest train file (July 2026) so pre-validation lags exist
    selected_train_files = train_files[-1:] if train_files else []
    for entry in selected_train_files:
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

                history[(m_str, ts)] = val_e
                if len(X_train_list) >= max_train_rows:
                    break
            if len(X_train_list) >= max_train_rows:
                break
        if len(X_train_list) >= max_train_rows:
            break

    X_train = np.vstack(X_train_list)
    y_train = np.array(y_train_res_list, dtype=np.float32)

    # Chronological 85/15 split within training samples for early stopping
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

    # 2. One-shot recursive holdout evaluation on validation partition
    # Collect held-out (meter, ts, actual) without inserting held-out actuals into `history`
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

    # Sort chronologically so recursive predictions feed future lags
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

        # Insert generated prediction (NEVER actual_val) into history for recursive horizon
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

    wape_imp = (
        round((base_wape - lgbm_wape) / base_wape * 100.0, 2)
        if base_wape and lgbm_wape is not None
        else None
    )

    # 3. Save model artifact and metadata
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    model_path = ARTIFACTS_DIR / "lgbm_residual_model.txt"
    model.save_model(str(model_path))

    metadata = {
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "model_type": "LightGBM Residual Regressor",
        "model_artifact": str(model_path),
        "best_iteration": model.best_iteration,
        "params": {**LGBM_PARAMS, "num_boost_round": num_boost_round, "early_stopping_rounds": early_stopping_rounds},
        "feature_schema": FEATURE_NAMES,
        "training_rows_used": int(len(X_train)),
        "holdout_total_records": len(holdout_records),
        "holdout_evaluated_records": len(y_true_eval),
        "excluded_missing_lag": excluded_missing_lag,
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
            "wape_improvement_pct": wape_imp,
        },
    }

    meta_path = ARTIFACTS_DIR / "model_metadata.json"
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2)

    return metadata
