import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple
import lightgbm as lgb
import numpy as np
import pyarrow.compute as pc

from app.forecasting.feeder_encoder import CanonicalFeederEncoder
from app.forecasting.seeding import build_pre_horizon_seed
from app.forecasting.train_direct_expanded import (
    _build_direct_vec,
    _read_partition_slice,
    get_leakage_safe_baseline,
)
from app.forecasting.train_lgbm import ARTIFACTS_DIR
from app.ingestion.parquet_reader import ParquetDataAccess, _classify_partition
from app.metrics.evaluator import compute_mae, compute_peak_wape, compute_wape

PRIMARY_FEEDER_COL = "METER_CODE"
PRIMARY_TS_COL = "INTERVAL_END_TIME"


def run_phase7_5_validation(reader: ParquetDataAccess) -> Dict[str, Any]:
    model_path = ARTIFACTS_DIR / "lgbm_direct_v3_1m.txt"
    model = lgb.Booster(model_file=str(model_path))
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

    def eval_slice(records: List[Tuple[str, datetime, float]], hist: Dict[Tuple[str, datetime], float]) -> Dict[str, Any]:
        yt, yb, ym, hrs = [], [], [], []
        excl = 0
        for m_str, ts, actual_val in records:
            b_val = get_leakage_safe_baseline(m_str, ts, hist, max_weeks_back=4)
            if b_val is None:
                excl += 1
                continue
            vec = _build_direct_vec(encoder, m_str, ts, b_val)
            pred_res = float(model.predict(vec.reshape(1, -1))[0])
            yt.append(actual_val)
            yb.append(max(0.0, b_val))
            ym.append(max(0.0, b_val + pred_res))
            hrs.append(ts.hour)

        yt_a, yb_a, ym_a, h_a = np.array(yt), np.array(yb), np.array(ym), np.array(hrs)
        return {
            "total_records": len(records),
            "evaluated": len(yt),
            "excluded_missing_lag": excl,
            "baseline": {
                "wape": compute_wape(yt_a, yb_a),
                "mae": compute_mae(yt_a, yb_a),
                "peak_wape_18_22": compute_peak_wape(yt_a, yb_a, h_a),
            },
            "direct_v3_1m": {
                "wape": compute_wape(yt_a, ym_a),
                "mae": compute_mae(yt_a, ym_a),
                "peak_wape_18_22": compute_peak_wape(yt_a, ym_a, h_a),
            },
        }

    # 1. August 2026 Holdout (seeded strictly before Aug 1)
    aug_seed = build_pre_horizon_seed(reader, train_files[-1:], datetime(2026, 8, 1))
    aug_recs = _read_partition_slice(reader, val_files[:1], 150_000, 150_000)
    aug_res = eval_slice(aug_recs, aug_seed)

    # 2. September 2026 Holdout (seeded strictly before Sep 1 using val_files[0])
    sep_seed = build_pre_horizon_seed(reader, val_files[:1], datetime(2026, 9, 1))
    sep_recs = _read_partition_slice(reader, val_files[1:2], 150_000, 150_000) if len(val_files) > 1 else []
    sep_res = eval_slice(sep_recs, sep_seed) if sep_recs else None

    # 3. Full October 2026 Inference Readiness (all 3,771,493 keys, seeded through Sep 30)
    oct_seed = build_pre_horizon_seed(reader, val_files, datetime(2026, 10, 1))
    total_test_keys = 0
    direct_7d_ok = 0
    fallback_ok = 0
    missing_all = 0

    for entry in test_files:
        for rg_table in reader.iter_remote_row_groups(
            entry, columns=[PRIMARY_FEEDER_COL, PRIMARY_TS_COL]
        ):
            for m, ts in zip(
                rg_table[PRIMARY_FEEDER_COL].to_pylist(),
                rg_table[PRIMARY_TS_COL].to_pylist(),
            ):
                total_test_keys += 1
                m_str = str(m)
                if get_leakage_safe_baseline(m_str, ts, oct_seed, max_weeks_back=1) is not None:
                    direct_7d_ok += 1
                elif get_leakage_safe_baseline(m_str, ts, oct_seed, max_weeks_back=8) is not None:
                    fallback_ok += 1
                else:
                    missing_all += 1

    out = {
        "run_at": datetime.now(timezone.utc).isoformat(),
        "august_holdout": aug_res,
        "september_holdout": sep_res,
        "october_readiness_full": {
            "total_test_keys": total_test_keys,
            "direct_7d_coverage": direct_7d_ok,
            "fallback_coverage": fallback_ok,
            "missing_all_history": missing_all,
            "total_ready_pct": round((direct_7d_ok + fallback_ok) / total_test_keys * 100.0, 2) if total_test_keys else 0.0,
        },
    }

    with open(ARTIFACTS_DIR / "phase7_5_validation.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    return out
