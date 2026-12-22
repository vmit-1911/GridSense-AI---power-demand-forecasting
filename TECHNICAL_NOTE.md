# GridSense AI — Technical Note

## 1. Problem Statement
Accurate 15-minute feeder-level energy demand forecasting is critical for distribution utilities (DISCOMs) to manage peak load, procurement, and grid stability across Odisha. The challenge requires forecasting October 2026 imported energy (`Int-kWh-I`) across 1,477 feeders (`3,771,493` intervals) using only pre-October historical data.

## 2. Proposed Solution
GridSense AI combines a streaming PyArrow Parquet ingestion/audit pipeline, a deterministic `feeder_master` encoder, a LightGBM residual forecasting framework, and a hierarchical fallback strategy, surfaced through a FastAPI backend and a dark industrial React dashboard.

## 3. Dataset Description
- **Total Records**: `45,023,283` rows across `15` Parquet files (`400,104,444` bytes)
- **Partitions**:
  - `train`: `34,993,825` rows (Oct 2025–Jul 2026)
  - `validation`: `6,256,488` rows (Aug–Sep 2026)
  - `test`: `3,771,493` rows (Oct 2026, `METER_CODE` and `INTERVAL_END_TIME` only)
  - `feeder_master`: `1,477` records (`circle`, `division`, `substation`, `feeder_mask_id`, `METER_CODE`, `multiplying_factor`)

## 4. System Architecture
- **Frontend**: React + TypeScript + Vite + Tailwind CSS v4 + Recharts
- **Backend**: FastAPI + SQLAlchemy + Alembic + PyArrow + LightGBM
- **Storage**: Challenge Parquet files remain outside PostgreSQL and are streamed one row group at a time; PostgreSQL stores metadata and audit/forecast outputs when configured.

## 5. Baseline Forecasting Methodology
The baseline uses the previous-week same-slot value: `baseline(t) = actual(t - 7 days)` from pre-horizon actuals, with a deterministic multi-tier fallback (`recent_aug_sep_fallback`, `earlier_feeder_slot_profile`, `substation_slot_profile`, `circle_slot_profile`) when `t - 7 days` is unavailable.

## 6. LightGBM Experiments & Why the Baseline Was Selected
- **Phase 4 (500K July-only)**: `23.54%` WAPE vs `25.88%` baseline (`+9.05%` relative improvement).
- **Phase 5 (2.73M multi-month)**: `25.81%` WAPE vs `24.55%` baseline (regressed due to dynamic `meter_idx` and recursive short-term lag compounding).
- **Phase 6.6 (Direct, no short-term lags)**: `20.95%` WAPE vs `23.82%` baseline on August 2026.
- **Phase 7.5 & 8 (Dual-Holdout)**: `direct_v3_1m` beat the baseline in August (`22.40%` vs `23.74%`) but trailed in September (`24.48%` vs `22.21%`). `lgbm_direct_v4_oct25_aug26` also trailed in September (`24.28%` vs `22.21%`).
- **Selection**: Per the strict validation gate, `previous_week_baseline_with_hierarchy_fallback` was selected for October 2026 because it outperformed all tested ML models on untouched September 2026 validation.

## 7. Fallback Methodology (Validated on 3,771,493 October Keys)
- `direct_t_minus_7d`: `634,226` (`16.82%`)
- `recent_aug_sep_fallback`: `2,789,381` (`73.96%`)
- `earlier_feeder_slot_profile`: `243,028` (`6.44%`)
- `substation_slot_profile`: `99,387` (`2.64%`)
- `circle_slot_profile`: `5,471` (`0.15%`)
- **Total Coverage**: `100%` (`3,771,493 / 3,771,493`), `0` nulls, `0` negatives.

## 8. Limitations
- `347,886` October keys (`9.22%`) lacked August–September history and relied on July feeder, substation, or circle profiles.
- PostgreSQL is optional at runtime; live DISCOM telemetry is not connected.

## 9. Proposed Future Improvements (Not Yet Implemented)
- Quantile LightGBM (`P10`/`P50`/`P90`) with seasonal weather/holiday features.
- Automated scheduled retraining and PostgreSQL persistence of full 3.77M forecasts.
