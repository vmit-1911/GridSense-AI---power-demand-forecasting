from datetime import datetime
from typing import Optional
from sqlalchemy import (
    DateTime,
    Float,
    Index,
    Integer,
    JSON,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class FeederMaster(Base):
    __tablename__ = "feeder_master"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    feeder_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    circle: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    division: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    substation: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    multiplying_factor: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ModelRegistry(Base):
    __tablename__ = "model_registry"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_name: Mapped[str] = mapped_column(String(128), nullable=False)
    model_version: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    training_period: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    validation_period: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    model_status: Mapped[str] = mapped_column(String(32), nullable=False, default="registered")
    evaluation_metrics: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ForecastResult(Base):
    __tablename__ = "forecast_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    feeder_code: Mapped[str] = mapped_column(String(64), nullable=False)
    forecast_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    predicted_imported_energy: Mapped[float] = mapped_column(Float, nullable=False)
    p10_prediction: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    p50_prediction: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    p90_prediction: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_forecast_results_feeder_code", "feeder_code"),
        Index("ix_forecast_results_timestamp", "forecast_timestamp"),
        Index("ix_forecast_results_feeder_ts", "feeder_code", "forecast_timestamp"),
    )


class ForecastAggregation(Base):
    __tablename__ = "forecast_aggregations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    aggregation_level: Mapped[str] = mapped_column(String(64), nullable=False)
    aggregation_identifier: Mapped[str] = mapped_column(String(128), nullable=False)
    predicted_demand: Mapped[float] = mapped_column(Float, nullable=False)
    lower_bound: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    upper_bound: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_forecast_agg_level_id_ts", "aggregation_level", "aggregation_identifier", "timestamp"),
    )


class DataQualityAudit(Base):
    __tablename__ = "data_quality_audits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset_name: Mapped[str] = mapped_column(String(256), nullable=False)
    audit_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    duplicate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    missing_interval_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    invalid_reading_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    audit_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")


class SystemSetting(Base):
    __tablename__ = "system_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    setting_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    dashboard_config: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    forecast_config: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    application_settings: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
