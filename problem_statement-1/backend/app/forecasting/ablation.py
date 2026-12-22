import json
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple
import lightgbm as lgb
import numpy as np
import pyarrow.compute as pc

from app.forecasting.features import (
    FEATURE_NAMES,
    FEATURE_NAMES_HIERARCHY,
    build_features_v2,
)
from app.forecasting.feeder_encoder import CanonicalFeederEncoder
from app.forecasting.train_lgbm import ARTIFACTS_DIR, LGBM_PARAMS
from app.ingestion.parquet_reader import ParquetDataAccess, _classify_partition
from app.metrics.evaluator import compute_mae, compute_peak_wape, compute_wape

PRIMARY_FEEDER_COL = "METER_CODE"
PRIMARY_TS_COL = "INTERVAL_END_TIME"
PRIMARY_ENERGY_COL = "Int-kWh-I"


def run_ablation_suite(
    reader: ParquetDataAccess,
    max_train_rows: int = 300_000,
    max_val_rows: int = 150_000,
) -> Dict[str, Any]:
    """Run controlled ablation experiments A, B, C, D on identical train/holdout slices."""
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

    # Seed pre-horizon history from July 2026 (train_files[-1])
    seed_history: Dict[Tuple[str, datetime], float] = {}
    train_records: List[Tuple[str, datetime, float]] = []
    missing_master_train = 0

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
            m_str = str(m)
            train_records.append((m_str, ts, float(e)))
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

    # Build seed_history from train_records
    for m_str, ts, val_e in train_records:
        seed_history[(m_str, ts)] = val_e

    # Independent baseline evaluation (invariant across all experiments)
    baseline_history = dict(seed_history)
    y_true_base: List[float] = []
    y_pred_base: List[float] = []
    hours_base: List[int] = []
    excluded_base = 0

    for m_str, ts, actual_val in holdout_records:
        m_idx = encoder.encode_meter(m_str)
        vec, lag_7d = build_features_v2(m_idx, m_str, ts, baseline_history, None)
        if vec.size == 0:
            excluded_base += 1
            continue
        pred = max(0.0, lag_7d)
        baseline_history[(m_str, ts)] = pred
        y_true_base.append(actual_val)
        y_pred_base.append(pred)
        hours_base.append(ts.hour)

    base_metrics = {
        "wape": compute_wape(np.array(y_true_base), np.array(y_pred_base)),
        "mae": compute_mae(np.array(y_true_base), np.array(y_pred_base)),
        "peak_wape_18_22": compute_peak_wape(
            np.array(y_true_base), np.array(y_pred_base), np.array(hours_base)
        ),
        "evaluated": len(y_true_base),
        "excluded": excluded_base,
    }

    experiments_cfg = [
        {"id": "A_deterministic_cat", "use_hierarchy": False, "cat_cols": ["meter_idx"]},
        {"id": "B_independent_hist", "use_hierarchy": False, "cat_cols": ["meter_idx"]},
        {"id": "D_hierarchy_feats", "use_hierarchy": True, "cat_cols": ["meter_idx", "circle_idx", "division_idx", "substation_idx"]},
    ]

    results: Dict[str, Any] = {
        "run_at": datetime.now(timezone.utc).isoformat(),
        "encoder_stats": encoder.to_metadata(),
        "baseline_invariant": base_metrics,
        "experiments": {},
    }

    for exp in experiments_cfg:
        t0 = time.perf_counter()
        use_hier = exp["use_hierarchy"]
        feat_names = FEATURE_NAMES_HIERARCHY if use_hier else FEATURE_NAMES

        train_hist: Dict[Tuple[str, datetime], float] = {}
        X_list: List[np.ndarray] = []
        y_list: List[float] = []
        missing_master_count = 0

        for m_str, ts, val_e in train_records:
            m_idx = encoder.encode_meter(m_str)
            hier = None
            if use_hier:
                c_idx, d_idx, s_idx, mf, found = encoder.get_hierarchy(m_str)
                if not found:
                    missing_master_count += 1
                hier = (c_idx, d_idx, s_idx, mf)

            vec, lag_7d = build_features_v2(m_idx, m_str, ts, train_hist, hier)
            if vec.size > 0:
                X_list.append(vec)
                y_list.append(val_e - lag_7d)
            train_hist[(m_str, ts)] = val_e

        X_tr_all = np.vstack(X_list)
        y_tr_all = np.array(y_list, dtype=np.float32)
        split = int(len(X_tr_all) * 0.85)

        dtrain = lgb.Dataset(
            X_tr_all[:split],
            label=y_tr_all[:split],
            feature_name=feat_names,
            categorical_feature=exp["cat_cols"],
        )
        dval = lgb.Dataset(
            X_tr_all[split:],
            label=y_tr_all[split:],
            feature_name=feat_names,
            categorical_feature=exp["cat_cols"],
            reference=dtrain,
        )

        model = lgb.train(
            LGBM_PARAMS,
            dtrain,
            num_boost_round=300,
            valid_sets=[dval],
            callbacks=[lgb.early_stopping(stopping_rounds=30, verbose=False)],
        )

        model_hist = dict(seed_history)
        y_true_m: List[float] = []
        y_pred_m: List[float] = []
        hours_m: List[int] = []
        excluded_m = 0

        for m_str, ts, actual_val in holdout_records:
            m_idx = encoder.encode_meter(m_str)
            hier = None
            if use_hier:
                c_idx, d_idx, s_idx, mf, _ = encoder.get_hierarchy(m_str)
                hier = (c_idx, d_idx, s_idx, mf)

            vec, lag_7d = build_features_v2(m_idx, m_str, ts, model_hist, hier)
            if vec.size == 0:
                excluded_m += 1
                continue
            pred_res = float(model.predict(vec.reshape(1, -1))[0])
            final_pred = max(0.0, lag_7d + pred_res)
            model_hist[(m_str, ts)] = final_pred

            y_true_m.append(actual_val)
            y_pred_m.append(final_pred)
            hours_m.append(ts.hour)

        duration = round(time.perf_counter() - t0, 2)
        model_path = ARTIFACTS_DIR / f"lgbm_ablation_{exp['id']}.txt"
        model.save_model(str(model_path))

        results["experiments"][exp["id"]] = {
            "wape": compute_wape(np.array(y_true_m), np.array(y_pred_m)),
            "mae": compute_mae(np.array(y_true_m), np.array(y_pred_m)),
            "peak_wape_18_22": compute_peak_wape(
                np.array(y_true_m), np.array(y_pred_m), np.array(hours_m)
            ),
            "evaluated": len(y_true_m),
            "excluded": excluded_m,
            "best_iteration": model.best_iteration,
            "duration_sec": duration,
            "missing_master_mappings": missing_master_count,
            "production_ready": False,
        }

    out_path = ARTIFACTS_DIR / "ablation_results_phase6_5.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    return results
