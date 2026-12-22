import type {
  BaselineEvaluationReport,
  DatasetAuditReport,
  DatasetDiscoveryResponse,
  HealthResponse,
} from "../types/grid";

const API_BASE = "/api/v1";

export async function fetchHealth(): Promise<HealthResponse> {
  const res = await fetch(`${API_BASE}/health`);
  if (!res.ok) {
    throw new Error(`Health check failed: ${res.status}`);
  }
  return res.json();
}

export async function fetchDatasets(): Promise<{
  dataset_dir: string;
  exists: boolean;
  files: Array<{ name: string; relative_path: string; size_bytes: number; num_rows?: number }>;
}> {
  const res = await fetch(`${API_BASE}/datasets`);
  if (!res.ok) {
    throw new Error(`Dataset check failed: ${res.status}`);
  }
  return res.json();
}

export async function discoverRemoteDatasets(): Promise<DatasetDiscoveryResponse> {
  const res = await fetch(`${API_BASE}/datasets/discover`);
  if (!res.ok) {
    throw new Error(`Dataset discovery failed: ${res.status}`);
  }
  return res.json();
}

export async function runDatasetAudit(maxRowGroups = 1): Promise<DatasetAuditReport> {
  const res = await fetch(`${API_BASE}/datasets/audit?max_row_groups_per_file=${maxRowGroups}`, {
    method: "POST",
  });
  if (!res.ok) {
    throw new Error(`Dataset audit failed: ${res.status}`);
  }
  return res.json();
}

export async function runBaselineEvaluation(
  maxRowGroups = 1
): Promise<BaselineEvaluationReport> {
  const res = await fetch(
    `${API_BASE}/baseline/evaluate?max_row_groups_per_file=${maxRowGroups}`,
    { method: "POST" }
  );
  if (!res.ok) {
    throw new Error(`Baseline evaluation failed: ${res.status}`);
  }
  return res.json();
}

export async function fetchFeeders(limit = 100): Promise<{
  database_connected: boolean;
  source?: string;
  total?: number;
  items: Array<{
    feeder_code: string;
    circle: string | null;
    division: string | null;
    substation: string | null;
    multiplying_factor: number;
  }>;
}> {
  const res = await fetch(`${API_BASE}/feeders?limit=${limit}`);
  if (!res.ok) {
    throw new Error(`Feeders fetch failed: ${res.status}`);
  }
  return res.json();
}

export async function fetchFinalReport(): Promise<{
  status: string;
  report: Record<string, any> | null;
}> {
  const res = await fetch(`${API_BASE}/models/final`);
  if (!res.ok) {
    throw new Error(`Final report fetch failed: ${res.status}`);
  }
  return res.json();
}

export async function fetchOctoberExplorer(
  feederCode: string,
  date: string,
  interval: string
): Promise<{
  mode: string;
  prediction: {
    feeder_code: string;
    timestamp: string;
    predicted_kwh: number;
    fallback_source: string;
  };
  day_trend: Array<{
    timestamp: string;
    predicted_kwh: number;
    fallback_source: string;
  }>;
}> {
  const params = new URLSearchParams({ feeder_code: feederCode, date, interval });
  const res = await fetch(`${API_BASE}/explorer/october?${params.toString()}`);
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail ?? `Explorer request failed: ${res.status}`);
  }
  return res.json();
}

export async function fetchGridOperations(substation?: string): Promise<{
  bus_label: string;
  selected_substation: string | null;
  circle: string | null;
  division: string | null;
  substations: string[];
  total_demand_kwh: number;
  feeder_count: number;
  alert_count: number;
  alerts: Array<{
    feeder_code: string;
    category: string;
    value: number;
    threshold: number;
    severity: "WARNING" | "CRITICAL";
  }>;
  feeders: Array<{
    slot_id: string;
    feeder_code: string;
    circle: string | null;
    division: string | null;
    substation: string | null;
    predicted_kwh: number;
    avg_kwh: number;
    min_kwh: number;
    max_kwh: number;
    share_pct: number;
    fallback_source: string;
    status: "NORMAL" | "WARNING" | "CRITICAL";
    alert_reason: string | null;
    history: Array<{ time: string; kwh: number; source: string }>;
  }>;
  aggregate_history: Array<{ time: string; kwh: number }>;
}> {
  const query = substation ? `?substation=${encodeURIComponent(substation)}` : "";
  const res = await fetch(`${API_BASE}/operations/overview${query}`);
  if (!res.ok) {
    throw new Error(`Grid operations fetch failed: ${res.status}`);
  }
  return res.json();
}

export async function fetchExpandedModel(): Promise<{
  status: string;
  metadata: Record<string, any> | null;
}> {
  const res = await fetch(`${API_BASE}/models/expanded`);
  if (!res.ok) {
    throw new Error(`Expanded model fetch failed: ${res.status}`);
  }
  return res.json();
}

export async function fetchOctoberForecasts(): Promise<{
  status: string;
  summary: {
    model_version: string;
    test_records_processed: number;
    total_predicted_energy_kwh: number;
    sample_forecasts: Array<{
      feeder_code: string;
      forecast_timestamp: string;
      predicted_imported_energy: number;
      p10_prediction: number | null;
      p50_prediction: number | null;
      p90_prediction: number | null;
      model_version: string;
    }>;
  } | null;
}> {
  const res = await fetch(`${API_BASE}/forecasts/october`);
  if (!res.ok) {
    throw new Error(`October forecasts fetch failed: ${res.status}`);
  }
  return res.json();
}
