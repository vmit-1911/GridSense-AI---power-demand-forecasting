export type NavTab = "overview" | "operations" | "feeders" | "forecasts" | "explorer" | "quality" | "models";

export interface DatabaseStatus {
  configured: boolean;
  connected: boolean;
  status: "connected" | "disconnected" | "unconfigured" | "unreachable";
  detail: string;
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  database: DatabaseStatus;
  dataset_dir: string;
}

export interface FeederRecord {
  feeder_code: string;
  circle: string | null;
  division: string | null;
  substation: string | null;
  multiplying_factor: number;
}

export interface ForecastRecord {
  feeder_code: string;
  forecast_timestamp: string;
  predicted_imported_energy: number;
  p10_prediction: number | null;
  p50_prediction: number | null;
  p90_prediction: number | null;
  model_version: string;
}

export interface PartitionSummary {
  partition: string;
  file_count: number;
  total_size_bytes: number;
  total_rows: number;
  columns: Array<{ name: string; type: string }> | null;
}

export interface DatasetDiscoveryResponse {
  source: string;
  total_files: number;
  total_size_bytes: number;
  total_rows: number;
  partitions: PartitionSummary[];
}

export interface DatasetAuditReport {
  audit_timestamp: string;
  audit_status: string;
  persisted_to_db?: boolean;
  discovery: {
    total_files: number;
    total_size_bytes: number;
    total_rows: number;
    partitions: PartitionSummary[];
  };
  feeder_master: {
    found: boolean;
    row_count: number;
    unique_feeders: number;
    hierarchy_columns: Array<{ name: string; type: string }>;
    null_counts: Record<string, number>;
  };
  feeder_coverage: {
    master_feeder_count: number;
    observed_feeder_count: number;
    matched_feeder_count: number;
    unmapped_observed_count: number;
  };
  summary: {
    rows_audited: number;
    total_null_cells: number;
    negative_energy_count: number;
    invalid_timestamp_count: number;
    duplicate_count: number;
    missing_interval_count: number;
  };
  partitions: Record<
    string,
    {
      partition: string;
      rows_audited: number;
      min_timestamp: string | null;
      max_timestamp: string | null;
      null_counts: Record<string, number>;
      negative_energy_count: number;
      invalid_timestamp_count: number;
      duplicate_count: number;
      missing_interval_count: number;
      unique_feeder_count: number;
      schema_consistent: boolean;
    }
  >;
}

export interface BaselineEvaluationReport {
  evaluated_at: string;
  baseline_method: string;
  challenge_horizon_note: string;
  validation_total_records: number;
  validation_evaluated_records: number;
  missing_lag_records: number;
  excluded_null_or_negative: number;
  validation_coverage_pct: number;
  metrics: {
    wape: number | null;
    mae: number | null;
    peak_wape_18_22: number | null;
  };
}
