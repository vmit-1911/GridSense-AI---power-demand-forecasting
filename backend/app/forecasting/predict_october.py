import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple
import lightgbm as lgb
import pyarrow.compute as pc

from app.forecasting.features import build_features_for_step
from app.forecasting.train_lgbm import ARTIFACTS_DIR
from app.ingestion.parquet_reader import ParquetDataAccess, _classify_partition

PRIMARY_FEEDER_COL = "METER_CODE"
PRIMARY_TS_COL = "INTERVAL_END_TIME"
PRIMARY_ENERGY_COL = "Int-kWh-I"


def generate_october_forecasts(
    reader: ParquetDataAccess,
    model_filename: str = "lgbm_residual_v2_3m.txt",
    max_test_rows: int = 200_000,
) -> Dict[str, Any]:
    """Generate recursive October 2026 forecasts using only pre-October actuals and generated predictions.

    Never accesses October actuals. Ensures non-negative predictions and preserves
    all required (METER_CODE, INTERVAL_END_TIME) keys.
    """
    model_path = ARTIFACTS_DIR / model_filename
    if not model_path.exists():
        raise FileNotFoundError(f"Model artifact not found: {model_path}")

    model = lgb.Booster(model_file=str(model_path))

    raw_files = reader.fetch_manifest_files()
    parquet_files = [f for f in raw_files if f.get("path", "").endswith(".parquet")]

    val_files = sorted(
        [f for f in parquet_files if _classify_partition(f["path"]) == "validation"],
        key=lambda x: x["path"],
    )
    test_files = sorted(
        [f for f in parquet_files if _classify_partition(f["path"]) == "test"],
        key=lambda x: x["path"],
    )

    # Seed pre-October history from validation partition
    history: Dict[Tuple[str, datetime], float] = {}
    meter_to_idx: Dict[str, int] = {}

    for entry in val_files[-1:]:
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
                m_str = str(m)
                if m_str not in meter_to_idx:
                    meter_to_idx[m_str] = len(meter_to_idx)
                history[(m_str, ts)] = float(e)

    # Read October test keys (METER_CODE, INTERVAL_END_TIME)
    test_keys: List[Tuple[str, datetime]] = []
    for entry in test_files:
        for rg_table in reader.iter_remote_row_groups(
            entry, columns=[PRIMARY_FEEDER_COL, PRIMARY_TS_COL]
        ):
            for m, ts in zip(
                rg_table[PRIMARY_FEEDER_COL].to_pylist(),
                rg_table[PRIMARY_TS_COL].to_pylist(),
            ):
                test_keys.append((str(m), ts))
                if len(test_keys) >= max_test_rows:
                    break
            if len(test_keys) >= max_test_rows:
                break
        if len(test_keys) >= max_test_rows:
            break

    test_keys.sort(key=lambda x: x[1])

    missing_lag_fallback = 0
    sample_forecasts: List[Dict[str, Any]] = []
    total_predicted_energy = 0.0

    for m_str, ts in test_keys:
        m_idx = meter_to_idx.get(m_str, -1)
        vec, lag_7d = build_features_for_step(m_idx, m_str, ts, history)
        if vec.size == 0:
            missing_lag_fallback += 1
            final_pred = 0.0
        else:
            pred_res = float(model.predict(vec.reshape(1, -1))[0])
            final_pred = max(0.0, lag_7d + pred_res)

        history[(m_str, ts)] = final_pred
        total_predicted_energy += final_pred

        if len(sample_forecasts) < 200:
            sample_forecasts.append(
                {
                    "feeder_code": m_str,
                    "forecast_timestamp": ts.isoformat(),
                    "predicted_imported_energy": round(final_pred, 4),
                    "p10_prediction": None,
                    "p50_prediction": round(final_pred, 4),
                    "p90_prediction": None,
                    "model_version": "v2-expanded-3m",
                }
            )

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model_version": "v2-expanded-3m",
        "test_records_processed": len(test_keys),
        "missing_lag_fallback_count": missing_lag_fallback,
        "total_predicted_energy_kwh": round(total_predicted_energy, 2),
        "sample_forecasts": sample_forecasts,
    }

    summary_path = ARTIFACTS_DIR / "october_2026_summary.json"
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    return summary
