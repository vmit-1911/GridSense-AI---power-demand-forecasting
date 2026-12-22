import json
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
import lightgbm as lgb
import numpy as np
import pyarrow.compute as pc

from app.forecasting.feeder_encoder import CanonicalFeederEncoder
from app.forecasting.train_lgbm import ARTIFACTS_DIR, LGBM_PARAMS
from app.ingestion.parquet_reader import ParquetDataAccess, _classify_partition
from app.metrics.evaluator import compute_mae, compute_peak_wape, compute_wape

PRIMARY_FEEDER_COL = "METER_CODE"
PRIMARY_TS_COL = "INTERVAL_END_TIME"
PRIMARY_ENERGY_COL = "Int-kWh-I"

CAT_COLS = ["meter_idx", "circle_idx", "division_idx", "substation_idx"]


def _build_no_short_lag_features(
    meter_idx: int,
    meter_code: str,
    ts: datetime,
    history: Dict[Tuple[str, datetime], float],
    hierarchy: Tuple[int, int, int, float],
    include_long_lags: bool = False,
) -> Tuple[np.ndarray, float]:
    lag_7d = history.get((meter_code, ts - timedelta(days=7)))
    if lag_7d is None:
        return np.empty(0, dtype=np.float32), -1.0

    c_idx, d_idx, s_idx, mf = hierarchy
    slot_of_day = ts.hour * 4 + (ts.minute // 15)

    base = [
        float(meter_idx),
        float(c_idx),
        float(d_idx),
        float(s_idx),
        float(mf),
        float(ts.hour),
        float(ts.minute),
        float(slot_of_day),
        float(ts.weekday()),
        float(ts.day),
        float(ts.month),
        float(lag_7d),
    ]

    if include_long_lags:
        lag_14d = history.get((meter_code, ts - timedelta(days=14)), lag_7d)
        lag_28d = history.get((meter_code, ts - timedelta(days=28)), lag_7d)
        base.extend([float(lag_14d), float(lag_28d)])

    return np.array(base, dtype=np.float32), float(lag_7d)


def run_phase6_6_ablation(
    reader: ParquetDataAccess,
    max_train_rows: int = 300_000,
    max_val_rows: int = 150_000,
) -> Dict[str, Any]:
    encoder = CanonicalFeederEncoder.from_manifest(reader)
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

    train_records: List[Tuple[str, datetime, float]] = []
    for rg_table in reader.iter_remote_row_groups(
        train_files[-1], columns=[PRIMARY_FEEDER_COL, PRIMARY_TS_COL, PRIMARY_ENERGY_COL]
    ):
        valid_mask = pc.and_(
            pc.is_valid(rg_table[PRIMARY_FEEDER_COL]),
            pc.and_(
                pc.is_valid(rg_table[PRIMARY_TS_COL]),
                pc.is_valid(rg_table[PRIMARY_ENERGY_COL]),
            ),
        )
        filtered = rg_table.filter(valid_mask)
        for m, ts, e in zip(
            filtered[PRIMARY_FEEDER_COL].to_pylist(),
            filtered[PRIMARY_TS_COL].to_pylist(),
            filtered[PRIMARY_ENERGY_COL].to_pylist(),
        ):
            if e < 0:
                continue
            train_records.append((str(m), ts, float(e)))
            if len(train_records) >= max_train_rows:
                break
        if len(train_records) >= max_train_rows:
            break

    holdout_records: List[Tuple[str, datetime, float]] = []
    for rg_table in reader.iter_remote_row_groups(
        val_files[0], columns=[PRIMARY_FEEDER_COL, PRIMARY_TS_COL, PRIMARY_ENERGY_COL]
    ):
        valid_mask = pc.and_(
            pc.is_valid(rg_table[PRIMARY_FEEDER_COL]),
            pc.and_(
                pc.is_valid(rg_table[PRIMARY_TS_COL]),
                pc.is_valid(rg_table[PRIMARY_ENERGY_COL]),
            ),
        )
        filtered = rg_table.filter(valid_mask)
        for m, ts, e in zip(
            filtered[PRIMARY_FEEDER_COL].to_pylist(),
            filtered[PRIMARY_TS_COL].to_pylist(),
            filtered[PRIMARY_ENERGY_COL].to_pylist(),
        ):
            if e < 0:
                continue
            holdout_records.append((str(m), ts, float(e)))
            if len(holdout_records) >= max_val_rows:
                break
        if len(holdout_records) >= max_val_rows:
            break

    holdout_records.sort(key=lambda x: x[1])
    seed_history = {(m, ts): e for m, ts, e in train_records}

    # Invariant baseline
    base_hist = dict(seed_history)
    y_tb, y_pb, hb = [], [], []
    for m_str, ts, actual_val in holdout_records:
        c_idx, d_idx, s_idx, mf, _ = encoder.get_hierarchy(m_str)
        vec, lag_7d = _build_no_short_lag_features(
            encoder.encode_meter(m_str), m_str, ts, base_hist, (c_idx, d_idx, s_idx, mf), False
        )
        if vec.size == 0:
            continue
        pred = max(0.0, lag_7d)
        base_hist[(m_str, ts)] = pred
        y_tb.append(actual_val)
        y_pb.append(pred)
        hb.append(ts.hour)

    results: Dict[str, Any] = {
        "run_at": datetime.now(timezone.utc).isoformat(),
        "baseline_invariant": {
            "wape": compute_wape(np.array(y_tb), np.array(y_pb)),
            "mae": compute_mae(np.array(y_tb), np.array(y_pb)),
            "peak_wape_18_22": compute_peak_wape(np.array(y_tb), np.array(y_pb), np.array(hb)),
            "evaluated": len(y_tb),
            "excluded": len(holdout_records) - len(y_tb),
        },
        "experiments": {},
    }

    configs = [
        {"id": "A_no_short_lags_direct", "long_lags": False, "recursive": False},
        {"id": "B_lag7d_recursive", "long_lags": False, "recursive": True},
        {"id": "C_long_lags_14d_28d", "long_lags": True, "recursive": True},
    ]

    for cfg in configs:
        t0 = time.perf_counter()
        feat_names = [
            "meter_idx", "circle_idx", "division_idx", "substation_idx", "multiplying_factor",
            "hour", "minute", "slot_of_day", "day_of_week", "day_of_month", "month", "lag_7d",
        ]
        if cfg["long_lags"]:
            feat_names.extend(["lag_14d", "lag_28d"])

        train_hist: Dict[Tuple[str, datetime], float] = {}
        X_list, y_list = [], []
        for m_str, ts, val_e in train_records:
            c_idx, d_idx, s_idx, mf, _ = encoder.get_hierarchy(m_str)
            vec, lag_7d = _build_no_short_lag_features(
                encoder.encode_meter(m_str), m_str, ts, train_hist, (c_idx, d_idx, s_idx, mf), cfg["long_lags"]
            )
            if vec.size > 0:
                X_list.append(vec)
                y_list.append(val_e - lag_7d)
            train_hist[(m_str, ts)] = val_e

        X_all = np.vstack(X_list)
        y_all = np.array(y_list, dtype=np.float32)
        split = int(len(X_all) * 0.85)

        dtrain = lgb.Dataset(X_all[:split], label=y_all[:split], feature_name=feat_names, categorical_feature=CAT_COLS)
        dval = lgb.Dataset(X_all[split:], label=y_all[split:], feature_name=feat_names, categorical_feature=CAT_COLS, reference=dtrain)

        model = lgb.train(
            LGBM_PARAMS, dtrain, num_boost_round=300, valid_sets=[dval],
            callbacks=[lgb.early_stopping(stopping_rounds=30, verbose=False)],
        )

        eval_hist = dict(seed_history)
        y_tm, y_pm, hm = [], [], []
        excluded = 0
        for m_str, ts, actual_val in holdout_records:
            c_idx, d_idx, s_idx, mf, _ = encoder.get_hierarchy(m_str)
            vec, lag_7d = _build_no_short_lag_features(
                encoder.encode_meter(m_str), m_str, ts, eval_hist, (c_idx, d_idx, s_idx, mf), cfg["long_lags"]
            )
            if vec.size == 0:
                excluded += 1
                continue
            pred_res = float(model.predict(vec.reshape(1, -1))[0])
            final_pred = max(0.0, lag_7d + pred_res)
            if cfg["recursive"]:
                eval_hist[(m_str, ts)] = final_pred
            else:
                eval_hist[(m_str, ts)] = max(0.0, lag_7d)

            y_tm.append(actual_val)
            y_pm.append(final_pred)
            hm.append(ts.hour)

        results["experiments"][cfg["id"]] = {
            "wape": compute_wape(np.array(y_tm), np.array(y_pm)),
            "mae": compute_mae(np.array(y_tm), np.array(y_pm)),
            "peak_wape_18_22": compute_peak_wape(np.array(y_tm), np.array(y_pm), np.array(hm)),
            "evaluated": len(y_tm),
            "excluded": excluded,
            "best_iteration": model.best_iteration,
            "duration_sec": round(time.perf_counter() - t0, 2),
        }

    out_path = ARTIFACTS_DIR / "ablation_results_phase6_6.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    return results
