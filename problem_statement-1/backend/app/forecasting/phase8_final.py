import json
import time
import tracemalloc
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
import lightgbm as lgb
import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from app.forecasting.feeder_encoder import CanonicalFeederEncoder
from app.forecasting.seeding import build_pre_horizon_seed
from app.forecasting.train_direct_expanded import (
    CAT_COLS,
    FEAT_NAMES,
    _build_direct_vec,
    _read_partition_slice,
    get_leakage_safe_baseline,
)
from app.forecasting.train_lgbm import ARTIFACTS_DIR, LGBM_PARAMS
from app.ingestion.parquet_reader import ParquetDataAccess, _classify_partition
from app.metrics.evaluator import compute_mae, compute_peak_wape, compute_wape

PRIMARY_FEEDER_COL = "METER_CODE"
PRIMARY_TS_COL = "INTERVAL_END_TIME"
PRIMARY_ENERGY_COL = "Int-kWh-I"


def run_phase8_pipeline(
    reader: ParquetDataAccess,
    target_train_rows: int = 1_000_000,
) -> Dict[str, Any]:
    tracemalloc.start()
    t0 = time.perf_counter()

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

    # 1. Train on Oct 2025 - Aug 2026 (train_files + val_files[0])
    oct25_aug26_sources = train_files + val_files[:1]
    per_file = max(1, target_train_rows // len(oct25_aug26_sources))
    train_recs = _read_partition_slice(reader, oct25_aug26_sources, per_file, target_train_rows)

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

    model_path = ARTIFACTS_DIR / "lgbm_direct_v4_oct25_aug26.txt"
    model.save_model(str(model_path))

    # 2. Untouched September 2026 Chronological Validation (seeded strictly < Sep 1)
    sep_seed = build_pre_horizon_seed(reader, val_files[:1], datetime(2026, 9, 1))
    sep_recs = _read_partition_slice(reader, val_files[1:2], 150_000, 150_000) if len(val_files) > 1 else []

    yt, yb, ym, hrs = [], [], [], []
    sep_excl = 0
    for m_str, ts, actual_val in sep_recs:
        b_val = get_leakage_safe_baseline(m_str, ts, sep_seed, max_weeks_back=4)
        if b_val is None:
            sep_excl += 1
            continue
        vec = _build_direct_vec(encoder, m_str, ts, b_val)
        pred_res = float(model.predict(vec.reshape(1, -1))[0])
        yt.append(actual_val)
        yb.append(max(0.0, b_val))
        ym.append(max(0.0, b_val + pred_res))
        hrs.append(ts.hour)

    yt_a, yb_a, ym_a, h_a = np.array(yt), np.array(yb), np.array(ym), np.array(hrs)
    base_wape = compute_wape(yt_a, yb_a)
    base_mae = compute_mae(yt_a, yb_a)
    base_peak = compute_peak_wape(yt_a, yb_a, h_a)

    mod_wape = compute_wape(yt_a, ym_a)
    mod_mae = compute_mae(yt_a, ym_a)
    mod_peak = compute_peak_wape(yt_a, ym_a, h_a)

    use_ml_model = bool(
        mod_wape is not None and base_wape is not None and mod_wape < base_wape
        and mod_peak is not None and base_peak is not None and mod_peak <= base_peak * 1.02
    )
    selected_strategy = "lgbm_direct_v4_oct25_aug26" if use_ml_model else "previous_week_baseline_with_hierarchy_fallback"

    # 3. Build multi-tier historical profiles for October 2026 (strictly < Oct 1)
    oct_seed = build_pre_horizon_seed(reader, val_files, datetime(2026, 10, 1))
    # Also load July train_files[-1] for feeders missing in Aug-Sep
    july_seed = build_pre_horizon_seed(reader, train_files[-1:], datetime(2026, 8, 1))

    feeder_slot_sum: Dict[Tuple[str, int], float] = defaultdict(float)
    feeder_slot_cnt: Dict[Tuple[str, int], int] = defaultdict(int)
    substation_slot_sum: Dict[Tuple[int, int], float] = defaultdict(float)
    substation_slot_cnt: Dict[Tuple[int, int], int] = defaultdict(int)
    circle_slot_sum: Dict[Tuple[int, int], float] = defaultdict(float)
    circle_slot_cnt: Dict[Tuple[int, int], int] = defaultdict(int)
    global_slot_sum: Dict[int, float] = defaultdict(float)
    global_slot_cnt: Dict[int, int] = defaultdict(int)

    for src in (july_seed, oct_seed):
        for (m_str, ts), val in src.items():
            slot = ts.hour * 4 + (ts.minute // 15)
            feeder_slot_sum[(m_str, slot)] += val
            feeder_slot_cnt[(m_str, slot)] += 1
            c_idx, _, s_idx, _, found = encoder.get_hierarchy(m_str)
            if found:
                if s_idx >= 0:
                    substation_slot_sum[(s_idx, slot)] += val
                    substation_slot_cnt[(s_idx, slot)] += 1
                if c_idx >= 0:
                    circle_slot_sum[(c_idx, slot)] += val
                    circle_slot_cnt[(c_idx, slot)] += 1
            global_slot_sum[slot] += val
            global_slot_cnt[slot] += 1

    # 4. Generate all 3,771,493 October predictions
    out_meters: List[str] = []
    out_ts: List[datetime] = []
    out_preds: List[float] = []
    out_sources: List[str] = []
    fallback_counts: Dict[str, int] = defaultdict(int)
    sample_forecasts: List[Dict[str, Any]] = []

    for entry in test_files:
        for rg_table in reader.iter_remote_row_groups(
            entry, columns=[PRIMARY_FEEDER_COL, PRIMARY_TS_COL]
        ):
            meters = rg_table[PRIMARY_FEEDER_COL].to_pylist()
            timestamps = rg_table[PRIMARY_TS_COL].to_pylist()
            for m, ts in zip(meters, timestamps):
                m_str = str(m)
                slot = ts.hour * 4 + (ts.minute // 15)

                b_val = get_leakage_safe_baseline(m_str, ts, oct_seed, max_weeks_back=1)
                if b_val is not None:
                    src_label = "direct_t_minus_7d"
                else:
                    b_val = get_leakage_safe_baseline(m_str, ts, oct_seed, max_weeks_back=8)
                    if b_val is not None:
                        src_label = "recent_aug_sep_fallback"
                    elif feeder_slot_cnt.get((m_str, slot), 0) > 0:
                        b_val = feeder_slot_sum[(m_str, slot)] / feeder_slot_cnt[(m_str, slot)]
                        src_label = "earlier_feeder_slot_profile"
                    else:
                        c_idx, _, s_idx, _, found = encoder.get_hierarchy(m_str)
                        if found and s_idx >= 0 and substation_slot_cnt.get((s_idx, slot), 0) > 0:
                            b_val = substation_slot_sum[(s_idx, slot)] / substation_slot_cnt[(s_idx, slot)]
                            src_label = "substation_slot_profile"
                        elif found and c_idx >= 0 and circle_slot_cnt.get((c_idx, slot), 0) > 0:
                            b_val = circle_slot_sum[(c_idx, slot)] / circle_slot_cnt[(c_idx, slot)]
                            src_label = "circle_slot_profile"
                        else:
                            b_val = global_slot_sum[slot] / max(1, global_slot_cnt[slot])
                            src_label = "global_slot_profile"

                if use_ml_model:
                    vec = _build_direct_vec(encoder, m_str, ts, b_val)
                    pred = max(0.0, b_val + float(model.predict(vec.reshape(1, -1))[0]))
                else:
                    pred = max(0.0, b_val)

                out_meters.append(m_str)
                out_ts.append(ts)
                out_preds.append(pred)
                out_sources.append(src_label)
                fallback_counts[src_label] += 1

                if len(sample_forecasts) < 200:
                    sample_forecasts.append(
                        {
                            "feeder_code": m_str,
                            "forecast_timestamp": ts.isoformat(),
                            "predicted_imported_energy": round(pred, 4),
                            "p10_prediction": None,
                            "p50_prediction": round(pred, 4),
                            "p90_prediction": None,
                            "model_version": selected_strategy,
                        }
                    )

    # Save full October predictions Parquet
    pred_table = pa.table(
        {
            "METER_CODE": pa.array(out_meters, type=pa.string()),
            "INTERVAL_END_TIME": pa.array(out_ts, type=pa.timestamp("us")),
            "predicted_Int_kWh_I": pa.array(out_preds, type=pa.float32()),
            "fallback_source": pa.array(out_sources, type=pa.string()),
        }
    )
    pred_parquet_path = ARTIFACTS_DIR / "october_2026_predictions.parquet"
    pq.write_table(pred_table, pred_parquet_path)

    duration = round(time.perf_counter() - t0, 2)
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    report = {
        "run_at": datetime.now(timezone.utc).isoformat(),
        "duration_sec": duration,
        "peak_ram_mb": round(peak_bytes / (1024 * 1024), 2),
        "training_rows_used": len(X_all),
        "best_iteration": model.best_iteration,
        "september_validation": {
            "total_records": len(sep_recs),
            "evaluated": len(yt),
            "excluded_missing_lag": sep_excl,
            "baseline": {"wape": base_wape, "mae": base_mae, "peak_wape_18_22": base_peak},
            "lgbm_direct_v4": {"wape": mod_wape, "mae": mod_mae, "peak_wape_18_22": mod_peak},
        },
        "selected_strategy": selected_strategy,
        "october_predictions": {
            "total_predictions": len(out_preds),
            "output_parquet": str(pred_parquet_path),
            "fallback_breakdown": dict(fallback_counts),
        },
    }

    with open(ARTIFACTS_DIR / "phase8_final_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    with open(ARTIFACTS_DIR / "october_2026_summary.json", "w", encoding="utf-8") as f:
        json.dump(
            {
                "generated_at": report["run_at"],
                "model_version": selected_strategy,
                "test_records_processed": len(out_preds),
                "total_predicted_energy_kwh": round(float(np.sum(out_preds)), 2),
                "sample_forecasts": sample_forecasts,
            },
            f,
            indent=2,
        )

    return report
