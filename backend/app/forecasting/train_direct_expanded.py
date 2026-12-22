import json
import time
import tracemalloc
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
FEAT_NAMES = [
    "meter_idx", "circle_idx", "division_idx", "substation_idx", "multiplying_factor",
    "hour", "minute", "slot_of_day", "day_of_week", "day_of_month", "month", "lag_7d",
]


def get_leakage_safe_baseline(
    meter_code: str,
    ts: datetime,
    pre_origin_history: Dict[Tuple[str, datetime], float],
    max_weeks_back: int = 4,
) -> Optional[float]:
    """Return actual(t - 7d) if available in pre_origin_history, else deterministic
    same-weekday same-slot fallback from prior pre-origin weeks (never recursive predictions).
    """
    for w in range(1, max_weeks_back + 1):
        val = pre_origin_history.get((meter_code, ts - timedelta(days=7 * w)))
        if val is not None:
            return val
    return None


def _build_direct_vec(
    encoder: CanonicalFeederEncoder,
    meter_code: str,
    ts: datetime,
    baseline_val: float,
) -> np.ndarray:
    m_idx = encoder.encode_meter(meter_code)
    c_idx, d_idx, s_idx, mf, _ = encoder.get_hierarchy(meter_code)
    slot_of_day = ts.hour * 4 + (ts.minute // 15)
    return np.array(
        [
            float(m_idx), float(c_idx), float(d_idx), float(s_idx), float(mf),
            float(ts.hour), float(ts.minute), float(slot_of_day),
            float(ts.weekday()), float(ts.day), float(ts.month), float(baseline_val),
        ],
        dtype=np.float32,
    )


def _read_partition_slice(
    reader: ParquetDataAccess,
    entries: List[Dict[str, Any]],
    per_file_cap: int,
    total_cap: int,
) -> List[Tuple[str, datetime, float]]:
    records: List[Tuple[str, datetime, float]] = []
    for entry in entries:
        file_count = 0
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
            for m, ts, e in zip(
                filtered[PRIMARY_FEEDER_COL].to_pylist(),
                filtered[PRIMARY_TS_COL].to_pylist(),
                filtered[PRIMARY_ENERGY_COL].to_pylist(),
            ):
                if e < 0:
                    continue
                records.append((str(m), ts, float(e)))
                file_count += 1
                if file_count >= per_file_cap or len(records) >= total_cap:
                    break
            if file_count >= per_file_cap or len(records) >= total_cap:
                break
        if len(records) >= total_cap:
            break
    return records


def run_phase7_expanded(reader: ParquetDataAccess) -> Dict[str, Any]:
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
    test_files = sorted(
        [f for f in parquet_files if _classify_partition(f["path"]) == "test"],
        key=lambda x: x["path"],
    )

    # Load Holdout 1 (Phase 6.6 slice: val_files[0], 150K) and Holdout 2 (val_files[1], 100K)
    holdout1 = _read_partition_slice(reader, val_files[:1], 150_000, 150_000)
    holdout1.sort(key=lambda x: x[1])
    holdout2 = _read_partition_slice(reader, val_files[1:2], 100_000, 100_000) if len(val_files) > 1 else []
    holdout2.sort(key=lambda x: x[1])

    # Load July seed for Holdout 1 baseline
    july_seed = _read_partition_slice(reader, train_files[-1:], 300_000, 300_000)
    seed_hist = {(m, ts): e for m, ts, e in july_seed}

    # Evaluate invariant baseline on Holdout 1
    def eval_holdout(model: Optional[lgb.Booster], records: List[Tuple[str, datetime, float]], hist: Dict[Tuple[str, datetime], float]) -> Dict[str, Any]:
        yt, yp, hrs = [], [], []
        excl = 0
        for m_str, ts, actual_val in records:
            b_val = get_leakage_safe_baseline(m_str, ts, hist, max_weeks_back=4)
            if b_val is None:
                excl += 1
                continue
            if model is None:
                pred = max(0.0, b_val)
            else:
                vec = _build_direct_vec(encoder, m_str, ts, b_val)
                pred_res = float(model.predict(vec.reshape(1, -1))[0])
                pred = max(0.0, b_val + pred_res)
            yt.append(actual_val)
            yp.append(pred)
            hrs.append(ts.hour)
        return {
            "wape": compute_wape(np.array(yt), np.array(yp)),
            "mae": compute_mae(np.array(yt), np.array(yp)),
            "peak_wape_18_22": compute_peak_wape(np.array(yt), np.array(yp), np.array(hrs)),
            "evaluated": len(yt),
            "excluded": excl,
        }

    base_h1 = eval_holdout(None, holdout1, seed_hist)
    base_h2 = eval_holdout(None, holdout2, seed_hist) if holdout2 else None

    results: Dict[str, Any] = {
        "run_at": datetime.now(timezone.utc).isoformat(),
        "baseline_holdout1": base_h1,
        "baseline_holdout2": base_h2,
        "models": {},
    }

    for target_rows, tag in [(500_000, "direct_v3_500k"), (1_000_000, "direct_v3_1m")]:
        tracemalloc.start()
        t0 = time.perf_counter()

        per_file = max(1, target_rows // len(train_files))
        train_recs = _read_partition_slice(reader, train_files, per_file, target_rows)
        train_hist: Dict[Tuple[str, datetime], float] = {}
        X_list, y_list = [], []

        for m_str, ts, val_e in train_recs:
            b_val = get_leakage_safe_baseline(m_str, ts, train_hist, max_weeks_back=1)
            if b_val is not None:
                X_list.append(_build_direct_vec(encoder, m_str, ts, b_val))
                y_list.append(val_e - b_val)
            train_hist[(m_str, ts)] = val_e

        X_all = np.vstack(X_list)
        y_all = np.array(y_list, dtype=np.float32)
        split = int(len(X_all) * 0.85)

        dtrain = lgb.Dataset(X_all[:split], label=y_all[:split], feature_name=FEAT_NAMES, categorical_feature=CAT_COLS)
        dval = lgb.Dataset(X_all[split:], label=y_all[split:], feature_name=FEAT_NAMES, categorical_feature=CAT_COLS, reference=dtrain)

        model = lgb.train(
            LGBM_PARAMS, dtrain, num_boost_round=300, valid_sets=[dval],
            callbacks=[lgb.early_stopping(stopping_rounds=30, verbose=False)],
        )

        duration = round(time.perf_counter() - t0, 2)
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        model_path = ARTIFACTS_DIR / f"lgbm_{tag}.txt"
        model.save_model(str(model_path))

        h1_metrics = eval_holdout(model, holdout1, seed_hist)
        h2_metrics = eval_holdout(model, holdout2, seed_hist) if holdout2 else None

        results["models"][tag] = {
            "training_rows_used": len(X_all),
            "best_iteration": model.best_iteration,
            "duration_sec": duration,
            "peak_ram_mb": round(peak_bytes / (1024 * 1024), 2),
            "holdout1": h1_metrics,
            "holdout2": h2_metrics,
        }

    # Check October 2026 inference readiness (first 50K test keys)
    test_keys_checked = 0
    oct_ready_count = 0
    if test_files:
        for rg_table in reader.iter_remote_row_groups(
            test_files[0], columns=[PRIMARY_FEEDER_COL, PRIMARY_TS_COL]
        ):
            for m, ts in zip(rg_table[PRIMARY_FEEDER_COL].to_pylist(), rg_table[PRIMARY_TS_COL].to_pylist()):
                test_keys_checked += 1
                if get_leakage_safe_baseline(str(m), ts, seed_hist, max_weeks_back=12) is not None:
                    oct_ready_count += 1
                if test_keys_checked >= 50_000:
                    break
            if test_keys_checked >= 50_000:
                break

    results["october_readiness"] = {
        "test_keys_checked": test_keys_checked,
        "keys_with_pre_october_fallback": oct_ready_count,
        "coverage_pct": round(oct_ready_count / test_keys_checked * 100.0, 2) if test_keys_checked else 0.0,
    }

    out_path = ARTIFACTS_DIR / "phase7_expanded_results.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    return results
