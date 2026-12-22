import { useEffect, useState } from "react";
import { Zap } from "lucide-react";
import { DatasetIntelligence } from "./components/DatasetIntelligence";
import { DemandForecastChart } from "./components/DemandForecastChart";
import { FeederTable } from "./components/FeederTable";
import { ForecastExplorer } from "./components/ForecastExplorer";
import { ForecastingReadiness } from "./components/ForecastingReadiness";
import { GridOperations } from "./components/GridOperations";
import { KpiCard } from "./components/KpiCard";
import { ModelsView } from "./components/ModelsView";
import { NavigationBar } from "./components/NavigationBar";
import { StatusIndicator } from "./components/StatusIndicator";
import {
  discoverRemoteDatasets,
  fetchDatasets,
  fetchFeeders,
  fetchFinalReport,
  fetchHealth,
  fetchOctoberForecasts,
  runBaselineEvaluation,
  runDatasetAudit,
} from "./services/api";
import type {
  BaselineEvaluationReport,
  DatasetAuditReport,
  DatasetDiscoveryResponse,
  FeederRecord,
  ForecastRecord,
  HealthResponse,
  NavTab,
} from "./types/grid";

export function App() {
  const [activeTab, setActiveTab] = useState<NavTab>("overview");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [backendError, setBackendError] = useState<string | null>(null);
  const [parquetCount, setParquetCount] = useState<number | null>(null);
  const [discovery, setDiscovery] = useState<DatasetDiscoveryResponse | null>(null);
  const [auditReport, setAuditReport] = useState<DatasetAuditReport | null>(null);
  const [datasetLoading, setDatasetLoading] = useState<boolean>(false);
  const [datasetError, setDatasetError] = useState<string | null>(null);
  const [baselineReport, setBaselineReport] = useState<BaselineEvaluationReport | null>(null);
  const [baselineLoading, setBaselineLoading] = useState<boolean>(false);
  const [baselineError, setBaselineError] = useState<string | null>(null);
  const [finalReport, setFinalReport] = useState<Record<string, any> | null>(null);
  const [octoberSummary, setOctoberSummary] = useState<{
    model_version: string;
    test_records_processed: number;
    total_predicted_energy_kwh: number;
  } | null>(null);
  const [octoberForecasts, setOctoberForecasts] = useState<ForecastRecord[]>([]);
  const [feeders, setFeeders] = useState<FeederRecord[]>([]);
  const [totalFeeders, setTotalFeeders] = useState<number>(0);
  const [feederPage, setFeederPage] = useState<number>(1);
  const [utcNow, setUtcNow] = useState<string>(new Date().toISOString().slice(11, 19));

  useEffect(() => {
    const timer = setInterval(() => {
      setUtcNow(new Date().toISOString().slice(11, 19));
    }, 1000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    fetchHealth()
      .then((data) => {
        setHealth(data);
        setBackendError(null);
      })
      .catch((err: Error) => {
        setBackendError(err.message);
      });

    fetchDatasets()
      .then((data) => setParquetCount(data.files.length))
      .catch(() => setParquetCount(null));

    setDatasetLoading(true);
    discoverRemoteDatasets()
      .then((data) => {
        setDiscovery(data);
        setDatasetError(null);
      })
      .catch((err: Error) => {
        setDatasetError(err.message);
      })
      .finally(() => setDatasetLoading(false));

    fetchFinalReport()
      .then((res) => {
        if (res.report) setFinalReport(res.report);
      })
      .catch(() => {});

    fetchFeeders(200)
      .then((res) => {
        if (res.items) setFeeders(res.items);
        if (res.total != null) setTotalFeeders(res.total);
      })
      .catch(() => {});

    fetchOctoberForecasts()
      .then((res) => {
        if (res.summary) {
          setOctoberSummary({
            model_version: res.summary.model_version,
            test_records_processed: res.summary.test_records_processed,
            total_predicted_energy_kwh: res.summary.total_predicted_energy_kwh,
          });
          if (res.summary.sample_forecasts) {
            setOctoberForecasts(res.summary.sample_forecasts);
          }
        }
      })
      .catch(() => {});
  }, []);

  const handleRunAudit = () => {
    setDatasetLoading(true);
    setDatasetError(null);
    runDatasetAudit(1)
      .then((report) => {
        setAuditReport(report);
      })
      .catch((err: Error) => {
        setDatasetError(err.message);
      })
      .finally(() => setDatasetLoading(false));
  };

  const handleEvaluateBaseline = () => {
    setBaselineLoading(true);
    setBaselineError(null);
    runBaselineEvaluation(1)
      .then((report) => {
        setBaselineReport(report);
      })
      .catch((err: Error) => {
        setBaselineError(err.message);
      })
      .finally(() => setBaselineLoading(false));
  };

  const dbStatus = health?.database;
  const dbTone = dbStatus?.connected ? "lime" : "orange";
  const dbLabel = dbStatus
    ? `DB: ${dbStatus.status.toUpperCase()}`
    : backendError
      ? "BACKEND OFFLINE"
      : "CHECKING DB...";

  return (
    <div className="min-h-screen bg-[#0b0d10] text-[#eef1f5] flex flex-col">
      {/* Top Header */}
      <header className="border-b border-[#232830] bg-[#111418] px-6 py-4">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center border border-[#c8e64a]/40 bg-[#c8e64a]/15 text-[#c8e64a]">
              <Zap className="h-5 w-5" />
            </div>
            <div>
              <div className="font-mono-tech text-[11px] uppercase tracking-widest text-[#7f8896]">
                GRIDSENSE AI / ODISHA GRID
              </div>
              <h1 className="text-xl font-semibold tracking-tight text-[#eef1f5]">
                Demand forecasting &amp; grid monitoring
              </h1>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <span className="hidden font-mono-tech text-[11px] uppercase tracking-widest text-[#7f8896] md:inline">
              ODISHA ENERGY INNOVATION HACKATHON 2027
            </span>
            <StatusIndicator label={dbLabel} tone={dbTone} pulse={Boolean(dbStatus?.connected)} />
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="mx-auto flex w-full max-w-[1440px] flex-1 flex-col gap-5 px-6 py-5">
        <NavigationBar activeTab={activeTab} onSelect={setActiveTab} />

        {/* KPI Strip */}
        <section className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <KpiCard
            label="Predicted Oct Energy"
            value={
              octoberSummary?.total_predicted_energy_kwh != null
                ? (octoberSummary.total_predicted_energy_kwh / 1000).toFixed(1)
                : "—"
            }
            unit="MWh"
            sublabel={
              octoberSummary
                ? `Model forecast (${octoberSummary.test_records_processed.toLocaleString()} slots)`
                : "Forecast not generated"
            }
            accent="lime"
            isPlaceholder={!octoberSummary}
          />
          <KpiCard
            label="Forecast Horizon"
            value={octoberSummary ? "744" : "—"}
            unit="HRS"
            sublabel={
              octoberSummary
                ? "Oct 2026 (one-shot full month)"
                : "Horizon unavailable"
            }
            accent="neutral"
            isPlaceholder={!octoberSummary}
          />
          <KpiCard
            label="Validation WAPE"
            value={
              finalReport?.september_validation?.baseline?.wape != null
                ? (finalReport.september_validation.baseline.wape * 100).toFixed(2)
                : "—"
            }
            unit="%"
            sublabel={
              finalReport?.selected_strategy
                ? `Selected: ${finalReport.selected_strategy}`
                : "No unvalidated metrics"
            }
            accent="orange"
            isPlaceholder={!finalReport}
          />
          <KpiCard
            label="Parquet Datasets"
            value={
              discovery?.total_files != null
                ? String(discovery.total_files)
                : parquetCount !== null
                  ? String(parquetCount)
                  : "—"
            }
            unit="FILES"
            sublabel={
              discovery?.total_rows != null
                ? `${discovery.total_rows.toLocaleString()} total rows`
                : health?.dataset_dir ?? "Configurable DATASET_DIR"
            }
            accent="lime"
          />
        </section>

        {activeTab === "quality" && (
          <DatasetIntelligence
            discovery={discovery}
            audit={auditReport}
            loading={datasetLoading}
            error={datasetError}
            onRunAudit={handleRunAudit}
          />
        )}

        {activeTab === "models" && <ModelsView finalReport={finalReport} />}

        {activeTab === "explorer" && <ForecastExplorer feeders={feeders} />}

        {activeTab === "operations" && <GridOperations />}

        {activeTab === "forecasts" && (
          <div className="flex flex-col gap-5">
            <DemandForecastChart
              title="System Demand Forecast (Model-Generated — Not Live Telemetry)"
              subtitle={
                finalReport?.selected_strategy
                  ? `STRATEGY: ${String(finalReport.selected_strategy).toUpperCase()}`
                  : "P10 / P50 / P90 QUANTILE BAND"
              }
              data={octoberForecasts}
            />
            <ForecastingReadiness
              audit={auditReport}
              baseline={baselineReport}
              loading={baselineLoading}
              error={baselineError}
              onEvaluateBaseline={handleEvaluateBaseline}
            />
          </div>
        )}

        {activeTab === "feeders" && (
          <FeederTable
            feeders={feeders}
            totalCount={totalFeeders}
            page={feederPage}
            pageSize={25}
            onPageChange={setFeederPage}
          />
        )}

        {activeTab === "overview" && (
          <section className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            {/* Left 8 Columns */}
            <div className="flex flex-col gap-5 lg:col-span-8">
              <DemandForecastChart
                title="System Demand Forecast (Model-Generated — Not Live Telemetry)"
                subtitle={
                  finalReport?.selected_strategy
                    ? `STRATEGY: ${String(finalReport.selected_strategy).toUpperCase()}`
                    : "P10 / P50 / P90 QUANTILE BAND"
                }
                data={octoberForecasts}
              />
            </div>

            {/* Right 4 Columns */}
            <div className="flex flex-col gap-5 lg:col-span-4">
            {/* System & Database Status Panel */}
            <div className="border border-[#232830] bg-[#111418]">
              <div className="flex items-center justify-between border-b border-[#232830] px-4 py-3">
                <span className="font-mono-tech text-xs uppercase tracking-widest text-[#eef1f5]">
                  PostgreSQL &amp; Storage
                </span>
                <span className="font-mono-tech text-[10px] uppercase tracking-wider text-[#d97736]">
                  {dbStatus?.status ?? "UNKNOWN"}
                </span>
              </div>
              <div className="space-y-3 p-4 font-mono-tech text-xs">
                <div className="flex justify-between border-b border-[#232830]/60 pb-2">
                  <span className="text-[#7f8896]">BACKEND API</span>
                  <span className={backendError ? "text-[#d97736]" : "text-[#c8e64a]"}>
                    {backendError ? "UNREACHABLE" : "ONLINE"}
                  </span>
                </div>
                <div className="flex justify-between border-b border-[#232830]/60 pb-2">
                  <span className="text-[#7f8896]">POSTGRESQL</span>
                  <span className={dbStatus?.connected ? "text-[#c8e64a]" : "text-[#d97736]"}>
                    {dbStatus?.status?.toUpperCase() ?? "CHECKING"}
                  </span>
                </div>
                <p className="text-[11px] leading-relaxed text-[#7f8896]">
                  {dbStatus?.detail ??
                    backendError ??
                    "Checking backend and PostgreSQL connection..."}
                </p>
              </div>
            </div>

            {/* Data Quality Audit Summary Panel */}
            <div className="border border-[#232830] bg-[#111418]">
              <div className="flex items-center justify-between border-b border-[#232830] px-4 py-3">
                <span className="font-mono-tech text-xs uppercase tracking-widest text-[#eef1f5]">
                  Data Quality Audits
                </span>
                <span className="font-mono-tech text-[10px] uppercase tracking-wider text-[#7f8896]">
                  PARQUET LAYER
                </span>
              </div>
              <div className="p-4 font-mono-tech text-xs text-[#7f8896]">
                <p className="leading-relaxed">
                  Challenge Parquet files remain outside PostgreSQL and are read
                  selectively via PyArrow. No audits executed yet.
                </p>
              </div>
            </div>
          </div>
        </section>
        )}
      </main>

      {/* Footer */}
      <footer className="border-t border-[#232830] bg-[#111418] px-6 py-3">
        <div className="mx-auto flex max-w-[1440px] items-center justify-between font-mono-tech text-[11px] uppercase tracking-wider text-[#7f8896]">
          <span>GRIDSENSE AI / ODISHA GRID</span>
          <span className="flex items-center gap-2">
            <span className="h-2 w-2 rounded-full bg-[#c8e64a]" />
            UTC {utcNow}
          </span>
        </div>
      </footer>
    </div>
  );
}

export default App;
