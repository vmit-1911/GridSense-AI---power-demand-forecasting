from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import (
    DataQualityAudit,
    FeederMaster,
    ForecastResult,
    ModelRegistry,
)
from app.db.session import check_db_status, get_db
from app.forecasting.baseline import evaluate_previous_week_baseline
from app.ingestion.parquet_reader import ParquetDataAccess
from app.validation.auditor import audit_remote_dataset

router = APIRouter()
settings = get_settings()


@router.get("/health")
def health_check() -> Dict[str, Any]:
    db_status = check_db_status()
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "database": db_status,
        "dataset_dir": str(settings.dataset_path),
    }


@router.get("/datasets")
def list_datasets() -> Dict[str, Any]:
    reader = ParquetDataAccess()
    files = reader.list_parquet_files()
    return {
        "dataset_dir": str(reader.dataset_dir),
        "exists": reader.dataset_dir.exists(),
        "files": files,
    }


@router.get("/datasets/discover")
def discover_remote_datasets() -> Dict[str, Any]:
    """Discover remote Parquet partitions and schemas without loading row data."""
    reader = ParquetDataAccess()
    try:
        return reader.discover_remote_partitions(inspect_metadata=True)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Manifest discovery failed: {exc}") from exc


@router.post("/datasets/audit")
def run_dataset_audit(
    max_row_groups_per_file: Optional[int] = Query(
        default=1,
        ge=1,
        le=500,
        description="Limit row groups per file for fast bounded audit; omit or increase for deeper scan.",
    ),
    db: Optional[Session] = Depends(get_db),
) -> Dict[str, Any]:
    """Run streaming data quality audit on remote Parquet manifest and persist summary if DB is configured."""
    reader = ParquetDataAccess()
    try:
        report = audit_remote_dataset(reader, max_row_groups_per_file=max_row_groups_per_file)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Dataset audit failed: {exc}") from exc

    persisted = False
    if db is not None:
        try:
            summary = report["summary"]
            audit_row = DataQualityAudit(
                dataset_name="ideascore_public_manifest",
                duplicate_count=summary["duplicate_count"],
                missing_interval_count=summary["missing_interval_count"],
                invalid_reading_count=summary["negative_energy_count"] + summary["invalid_timestamp_count"],
                audit_status=report["audit_status"],
            )
            db.add(audit_row)
            db.commit()
            persisted = True
        except Exception:
            db.rollback()

    report["persisted_to_db"] = persisted
    return report


@router.post("/baseline/evaluate")
def run_baseline_evaluation(
    max_row_groups_per_file: Optional[int] = Query(
        default=1,
        ge=1,
        le=500,
        description="Limit row groups per file for fast bounded evaluation; omit for full validation scan.",
    ),
) -> Dict[str, Any]:
    """Evaluate previous-week same-slot baseline on validation partition (Aug-Sep 2026)."""
    reader = ParquetDataAccess()
    try:
        return evaluate_previous_week_baseline(
            reader, max_row_groups_per_file=max_row_groups_per_file
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Baseline evaluation failed: {exc}") from exc


@router.get("/models/latest")
def get_latest_trained_model() -> Dict[str, Any]:
    """Return saved LightGBM model metadata and validation metrics if available."""
    from app.forecasting.train_lgbm import ARTIFACTS_DIR
    import json

    meta_path = ARTIFACTS_DIR / "model_metadata.json"
    if not meta_path.exists():
        return {"status": "not_trained", "metadata": None}
    with open(meta_path, "r", encoding="utf-8") as f:
        return {"status": "trained", "metadata": json.load(f)}


@router.post("/models/train")
def trigger_lgbm_training(
    max_train_rows: int = Query(default=500_000, ge=10_000, le=3_500_000),
    max_val_rows: int = Query(default=200_000, ge=10_000, le=1_000_000),
) -> Dict[str, Any]:
    """Train LightGBM residual model and return leakage-safe holdout validation metrics."""
    from app.forecasting.train_lgbm import train_and_evaluate_lgbm

    reader = ParquetDataAccess()
    try:
        return train_and_evaluate_lgbm(
            reader, max_train_rows=max_train_rows, max_val_rows=max_val_rows
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Model training failed: {exc}") from exc


@router.get("/models/final")
def get_final_phase8_report() -> Dict[str, Any]:
    """Return Phase 8 final model selection and September validation report."""
    from app.forecasting.train_lgbm import ARTIFACTS_DIR
    import json

    report_path = ARTIFACTS_DIR / "phase8_final_report.json"
    if not report_path.exists():
        return {"status": "not_available", "report": None}
    with open(report_path, "r", encoding="utf-8") as f:
        return {"status": "ready", "report": json.load(f)}


@router.get("/models/expanded")
def get_expanded_model_metadata() -> Dict[str, Any]:
    """Return expanded 3M LightGBM model metadata and validation metrics if available."""
    from app.forecasting.train_lgbm import ARTIFACTS_DIR
    import json

    meta_path = ARTIFACTS_DIR / "model_metadata_v2_3m.json"
    if not meta_path.exists():
        return {"status": "not_trained", "metadata": None}
    with open(meta_path, "r", encoding="utf-8") as f:
        return {"status": "trained", "metadata": json.load(f)}


@router.get("/forecasts/october")
def get_october_forecasts() -> Dict[str, Any]:
    """Return generated October 2026 recursive forecast summary if available."""
    from app.forecasting.train_lgbm import ARTIFACTS_DIR
    import json

    summary_path = ARTIFACTS_DIR / "october_2026_summary.json"
    if not summary_path.exists():
        return {"status": "not_generated", "summary": None}
    with open(summary_path, "r", encoding="utf-8") as f:
        return {"status": "generated", "summary": json.load(f)}


@router.post("/forecasts/october/generate")
def trigger_october_forecast_generation(
    max_test_rows: int = Query(default=200_000, ge=1_000, le=3_771_493),
) -> Dict[str, Any]:
    """Generate recursive October 2026 forecasts from hidden test keys."""
    from app.forecasting.predict_october import generate_october_forecasts

    reader = ParquetDataAccess()
    try:
        return generate_october_forecasts(reader, max_test_rows=max_test_rows)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Forecast generation failed: {exc}") from exc


@router.get("/explorer/october")
def explore_october_prediction(
    feeder_code: str = Query(..., description="METER_CODE"),
    date: str = Query(..., description="YYYY-MM-DD in October 2026"),
    interval: str = Query("12:00", description="HH:MM (15-min slot)"),
) -> Dict[str, Any]:
    """Selective read from october_2026_predictions.parquet using PyArrow filter pushdown."""
    from datetime import datetime
    import pyarrow.parquet as pq
    from app.forecasting.train_lgbm import ARTIFACTS_DIR

    pred_path = ARTIFACTS_DIR / "october_2026_predictions.parquet"
    if not pred_path.exists():
        raise HTTPException(status_code=404, detail="October predictions artifact not found.")

    try:
        target_dt = datetime.fromisoformat(f"{date}T{interval}:00")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid date or interval: {exc}") from exc

    table = pq.read_table(
        pred_path,
        filters=[("METER_CODE", "==", feeder_code)],
    )
    if table.num_rows == 0:
        raise HTTPException(status_code=404, detail=f"No October predictions found for feeder {feeder_code}.")

    ts_list = table["INTERVAL_END_TIME"].to_pylist()
    pred_list = table["predicted_Int_kWh_I"].to_pylist()
    src_list = table["fallback_source"].to_pylist()

    matched = None
    day_trend = []
    for ts, pred, src in sorted(zip(ts_list, pred_list, src_list), key=lambda x: x[0]):
        if ts.strftime("%Y-%m-%d") == date:
            day_trend.append(
                {
                    "timestamp": ts.strftime("%H:%M"),
                    "predicted_kwh": round(float(pred), 4),
                    "fallback_source": src,
                }
            )
        if ts == target_dt:
            matched = {
                "feeder_code": feeder_code,
                "timestamp": ts.isoformat(),
                "predicted_kwh": round(float(pred), 4),
                "fallback_source": src,
            }

    if matched is None:
        raise HTTPException(
            status_code=404,
            detail=f"No prediction found for feeder {feeder_code} at {target_dt.isoformat()}.",
        )

    return {
        "mode": "october_hidden_test",
        "prediction": matched,
        "day_trend": day_trend,
    }


@router.get("/operations/overview")
def get_grid_operations_overview(
    substation: Optional[str] = Query(default=None, description="Filter by substation name"),
) -> Dict[str, Any]:
    """Return logical distribution hierarchy, SCADA status rules, and forecast demand."""
    from collections import defaultdict
    import pyarrow.parquet as pq
    from app.forecasting.train_lgbm import ARTIFACTS_DIR

    feeders_resp = list_feeders(limit=2000)
    all_feeders = feeders_resp.get("items", [])
    if not all_feeders:
        raise HTTPException(status_code=404, detail="No feeder master records available.")

    substations = sorted({f["substation"] for f in all_feeders if f.get("substation")})
    selected_sub = substation if substation in substations else (substations[0] if substations else None)

    sub_feeders = [f for f in all_feeders if f.get("substation") == selected_sub][:8]
    if not sub_feeders:
        sub_feeders = all_feeders[:4]

    pred_path = ARTIFACTS_DIR / "october_2026_predictions.parquet"
    if not pred_path.exists():
        raise HTTPException(status_code=404, detail="October predictions artifact not found.")

    codes = [f["feeder_code"] for f in sub_feeders]
    table = pq.read_table(
        pred_path,
        filters=[("METER_CODE", "in", codes)],
    )

    by_feeder: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    agg_by_ts: Dict[str, float] = defaultdict(float)

    for m, ts, pred, src in zip(
        table["METER_CODE"].to_pylist(),
        table["INTERVAL_END_TIME"].to_pylist(),
        table["predicted_Int_kWh_I"].to_pylist(),
        table["fallback_source"].to_pylist(),
    ):
        if ts.strftime("%Y-%m-%d") == "2026-10-01":
            t_str = ts.strftime("%H:%M")
            val = round(float(pred), 4)
            by_feeder[str(m)].append({"time": t_str, "kwh": val, "source": src})
            agg_by_ts[t_str] += val

    for m in by_feeder:
        by_feeder[m].sort(key=lambda x: x["time"])

    feeders_out = []
    alerts = []
    total_demand_kwh = 0.0

    for idx, f in enumerate(sub_feeders, start=1):
        code = f["feeder_code"]
        hist = by_feeder.get(code, [])
        latest = hist[len(hist) // 2] if hist else {"kwh": 0.0, "source": "unavailable", "time": "12:00"}
        kwh_vals = [h["kwh"] for h in hist]
        avg_kwh = round(sum(kwh_vals) / len(kwh_vals), 4) if kwh_vals else 0.0
        min_kwh = min(kwh_vals) if kwh_vals else 0.0
        max_kwh = max(kwh_vals) if kwh_vals else 0.0
        pred_kwh = latest["kwh"]
        src = latest["source"]
        total_demand_kwh += pred_kwh

        # Defensible forecast/data-quality status rules
        status = "NORMAL"
        alert_reason = None
        if pred_kwh == 0.0 or (avg_kwh > 0 and pred_kwh > 2.5 * avg_kwh):
            status = "CRITICAL"
            alert_reason = "Zero forecast or >2.5x daily avg"
            alerts.append(
                {
                    "feeder_code": code,
                    "category": "DEMAND_ANOMALY",
                    "value": pred_kwh,
                    "threshold": round(2.5 * avg_kwh, 4),
                    "severity": "CRITICAL",
                }
            )
        elif src != "direct_t_minus_7d" or (avg_kwh > 0 and pred_kwh > 1.5 * avg_kwh):
            status = "WARNING"
            alert_reason = f"Fallback: {src}" if src != "direct_t_minus_7d" else ">1.5x daily avg"
            alerts.append(
                {
                    "feeder_code": code,
                    "category": "FALLBACK_USED" if src != "direct_t_minus_7d" else "PEAK_DEVIATION",
                    "value": pred_kwh,
                    "threshold": round(1.5 * avg_kwh, 4),
                    "severity": "WARNING",
                }
            )

        feeders_out.append(
            {
                "slot_id": f"F{idx:02d}",
                "feeder_code": code,
                "circle": f.get("circle"),
                "division": f.get("division"),
                "substation": f.get("substation"),
                "predicted_kwh": pred_kwh,
                "avg_kwh": avg_kwh,
                "min_kwh": min_kwh,
                "max_kwh": max_kwh,
                "fallback_source": src,
                "status": status,
                "alert_reason": alert_reason,
                "history": hist,
            }
        )

    for f in feeders_out:
        f["share_pct"] = round((f["predicted_kwh"] / total_demand_kwh * 100.0), 1) if total_demand_kwh > 0 else 0.0

    agg_history = [
        {"time": t, "kwh": round(v, 4)} for t, v in sorted(agg_by_ts.items())
    ]

    return {
        "bus_label": "11.0 kV (Logical Distribution Level)",
        "selected_substation": selected_sub,
        "circle": sub_feeders[0].get("circle") if sub_feeders else None,
        "division": sub_feeders[0].get("division") if sub_feeders else None,
        "substations": substations[:50],
        "total_demand_kwh": round(total_demand_kwh, 4),
        "feeder_count": len(feeders_out),
        "alert_count": len(alerts),
        "alerts": alerts,
        "feeders": feeders_out,
        "aggregate_history": agg_history,
    }


@router.get("/datasets/schema")
def get_dataset_schema(file: str = Query(..., description="Relative path to parquet file")) -> Dict[str, Any]:
    reader = ParquetDataAccess()
    try:
        schema = reader.read_schema(file)
        return {"file": file, "schema": schema}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


_FEEDER_CACHE: Optional[list] = None


@router.get("/feeders")
def list_feeders(
    limit: int = Query(50, ge=1, le=2000),
    db: Optional[Session] = Depends(get_db),
) -> Dict[str, Any]:
    global _FEEDER_CACHE
    if db is not None:
        try:
            rows = db.query(FeederMaster).limit(limit).all()
            if rows:
                return {
                    "database_connected": True,
                    "source": "postgresql",
                    "total": len(rows),
                    "items": [
                        {
                            "feeder_code": r.feeder_code,
                            "circle": r.circle,
                            "division": r.division,
                            "substation": r.substation,
                            "multiplying_factor": r.multiplying_factor,
                        }
                        for r in rows
                    ],
                }
        except Exception:
            pass

    # Fallback to feeder_master Parquet from manifest when PostgreSQL is unconfigured/empty
    if _FEEDER_CACHE is None:
        try:
            from app.ingestion.parquet_reader import _classify_partition

            reader = ParquetDataAccess()
            raw_files = reader.fetch_manifest_files()
            master_files = [
                f
                for f in raw_files
                if f.get("path", "").endswith(".parquet")
                and _classify_partition(f["path"]) == "feeder_master"
            ]
            if master_files:
                table = reader.read_remote_small_table(master_files[0])
                meters = table["METER_CODE"].to_pylist()
                circles = table["circle"].to_pylist() if "circle" in table.schema.names else [None] * len(meters)
                divisions = table["division"].to_pylist() if "division" in table.schema.names else [None] * len(meters)
                substations = table["substation"].to_pylist() if "substation" in table.schema.names else [None] * len(meters)
                mfs = table["multiplying_factor"].to_pylist() if "multiplying_factor" in table.schema.names else [1.0] * len(meters)
                _FEEDER_CACHE = [
                    {
                        "feeder_code": str(m),
                        "circle": str(c) if c is not None else None,
                        "division": str(d) if d is not None else None,
                        "substation": str(s) if s is not None else None,
                        "multiplying_factor": float(mf) if mf is not None else 1.0,
                    }
                    for m, c, d, s, mf in zip(meters, circles, divisions, substations, mfs)
                ]
            else:
                _FEEDER_CACHE = []
        except Exception as exc:
            return {"database_connected": False, "source": "unavailable", "items": [], "detail": str(exc)}

    return {
        "database_connected": False,
        "source": "parquet_manifest",
        "total": len(_FEEDER_CACHE),
        "items": _FEEDER_CACHE[:limit],
    }


@router.get("/models")
def list_models(db: Optional[Session] = Depends(get_db)) -> Dict[str, Any]:
    if db is None:
        return {"database_connected": False, "items": [], "detail": "PostgreSQL not configured."}
    try:
        rows = db.query(ModelRegistry).order_by(ModelRegistry.created_at.desc()).all()
        return {
            "database_connected": True,
            "items": [
                {
                    "model_name": r.model_name,
                    "model_version": r.model_version,
                    "training_period": r.training_period,
                    "validation_period": r.validation_period,
                    "model_status": r.model_status,
                    "evaluation_metrics": r.evaluation_metrics,
                }
                for r in rows
            ],
        }
    except Exception as exc:
        return {"database_connected": False, "items": [], "detail": str(exc)}


@router.get("/forecasts")
def list_forecasts(
    feeder_code: Optional[str] = None,
    limit: int = Query(100, ge=1, le=1000),
    db: Optional[Session] = Depends(get_db),
) -> Dict[str, Any]:
    if db is None:
        return {"database_connected": False, "items": [], "detail": "PostgreSQL not configured."}
    try:
        query = db.query(ForecastResult)
        if feeder_code:
            query = query.filter(ForecastResult.feeder_code == feeder_code)
        rows = query.order_by(ForecastResult.forecast_timestamp.asc()).limit(limit).all()
        return {
            "database_connected": True,
            "items": [
                {
                    "feeder_code": r.feeder_code,
                    "forecast_timestamp": r.forecast_timestamp.isoformat(),
                    "predicted_imported_energy": r.predicted_imported_energy,
                    "p10_prediction": r.p10_prediction,
                    "p50_prediction": r.p50_prediction,
                    "p90_prediction": r.p90_prediction,
                    "model_version": r.model_version,
                }
                for r in rows
            ],
        }
    except Exception as exc:
        return {"database_connected": False, "items": [], "detail": str(exc)}


@router.get("/audits")
def list_audits(db: Optional[Session] = Depends(get_db)) -> Dict[str, Any]:
    if db is None:
        return {"database_connected": False, "items": [], "detail": "PostgreSQL not configured."}
    try:
        rows = db.query(DataQualityAudit).order_by(DataQualityAudit.audit_timestamp.desc()).limit(50).all()
        return {
            "database_connected": True,
            "items": [
                {
                    "dataset_name": r.dataset_name,
                    "audit_timestamp": r.audit_timestamp.isoformat() if r.audit_timestamp else None,
                    "duplicate_count": r.duplicate_count,
                    "missing_interval_count": r.missing_interval_count,
                    "invalid_reading_count": r.invalid_reading_count,
                    "audit_status": r.audit_status,
                }
                for r in rows
            ],
        }
    except Exception as exc:
        return {"database_connected": False, "items": [], "detail": str(exc)}
