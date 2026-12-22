"""Initial GridSense AI schema

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-22
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "feeder_master",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("feeder_code", sa.String(length=64), nullable=False),
        sa.Column("circle", sa.String(length=128), nullable=True),
        sa.Column("division", sa.String(length=128), nullable=True),
        sa.Column("substation", sa.String(length=128), nullable=True),
        sa.Column("multiplying_factor", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("feeder_code"),
    )
    op.create_index("ix_feeder_master_feeder_code", "feeder_master", ["feeder_code"])

    op.create_table(
        "model_registry",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("model_name", sa.String(length=128), nullable=False),
        sa.Column("model_version", sa.String(length=64), nullable=False),
        sa.Column("training_period", sa.String(length=128), nullable=True),
        sa.Column("validation_period", sa.String(length=128), nullable=True),
        sa.Column("model_status", sa.String(length=32), nullable=False, server_default="registered"),
        sa.Column("evaluation_metrics", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("model_version"),
    )
    op.create_index("ix_model_registry_model_version", "model_registry", ["model_version"])

    op.create_table(
        "forecast_results",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("feeder_code", sa.String(length=64), nullable=False),
        sa.Column("forecast_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("predicted_imported_energy", sa.Float(), nullable=False),
        sa.Column("p10_prediction", sa.Float(), nullable=True),
        sa.Column("p50_prediction", sa.Float(), nullable=True),
        sa.Column("p90_prediction", sa.Float(), nullable=True),
        sa.Column("model_version", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_forecast_results_feeder_code", "forecast_results", ["feeder_code"])
    op.create_index("ix_forecast_results_timestamp", "forecast_results", ["forecast_timestamp"])
    op.create_index(
        "ix_forecast_results_feeder_ts",
        "forecast_results",
        ["feeder_code", "forecast_timestamp"],
    )

    op.create_table(
        "forecast_aggregations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("aggregation_level", sa.String(length=64), nullable=False),
        sa.Column("aggregation_identifier", sa.String(length=128), nullable=False),
        sa.Column("predicted_demand", sa.Float(), nullable=False),
        sa.Column("lower_bound", sa.Float(), nullable=True),
        sa.Column("upper_bound", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_forecast_aggregations_timestamp", "forecast_aggregations", ["timestamp"])
    op.create_index(
        "ix_forecast_agg_level_id_ts",
        "forecast_aggregations",
        ["aggregation_level", "aggregation_identifier", "timestamp"],
    )

    op.create_table(
        "data_quality_audits",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("dataset_name", sa.String(length=256), nullable=False),
        sa.Column("audit_timestamp", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("duplicate_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("missing_interval_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("invalid_reading_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("audit_status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "system_settings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("setting_key", sa.String(length=128), nullable=False),
        sa.Column("dashboard_config", sa.JSON(), nullable=True),
        sa.Column("forecast_config", sa.JSON(), nullable=True),
        sa.Column("application_settings", sa.JSON(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("setting_key"),
    )


def downgrade() -> None:
    op.drop_table("system_settings")
    op.drop_table("data_quality_audits")
    op.drop_index("ix_forecast_agg_level_id_ts", table_name="forecast_aggregations")
    op.drop_index("ix_forecast_aggregations_timestamp", table_name="forecast_aggregations")
    op.drop_table("forecast_aggregations")
    op.drop_index("ix_forecast_results_feeder_ts", table_name="forecast_results")
    op.drop_index("ix_forecast_results_timestamp", table_name="forecast_results")
    op.drop_index("ix_forecast_results_feeder_code", table_name="forecast_results")
    op.drop_table("forecast_results")
    op.drop_index("ix_model_registry_model_version", table_name="model_registry")
    op.drop_table("model_registry")
    op.drop_index("ix_feeder_master_feeder_code", table_name="feeder_master")
    op.drop_table("feeder_master")
