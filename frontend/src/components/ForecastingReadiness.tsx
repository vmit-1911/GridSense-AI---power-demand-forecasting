import React from "react";
import type { BaselineEvaluationReport, DatasetAuditReport } from "../types/grid";
import { StatusIndicator } from "./StatusIndicator";

interface ForecastingReadinessProps {
  audit: DatasetAuditReport | null;
  baseline: BaselineEvaluationReport | null;
  loading: boolean;
  error: string | null;
  onEvaluateBaseline: () => void;
}

export const ForecastingReadiness: React.FC<ForecastingReadinessProps> = ({
  audit,
  baseline,
  loading,
  error,
  onEvaluateBaseline,
}) => {
  const wapePct =
    baseline?.metrics.wape !== null && baseline?.metrics.wape !== undefined
      ? `${(baseline.metrics.wape * 100).toFixed(2)}%`
      : "—";
  const maeVal =
    baseline?.metrics.mae !== null && baseline?.metrics.mae !== undefined
      ? baseline.metrics.mae.toFixed(4)
      : "—";
  const peakWapePct =
    baseline?.metrics.peak_wape_18_22 !== null &&
    baseline?.metrics.peak_wape_18_22 !== undefined
      ? `${(baseline.metrics.peak_wape_18_22 * 100).toFixed(2)}%`
      : "—";

  const warnings: string[] = [];
  if (audit && audit.summary.negative_energy_count > 0) {
    warnings.push(
      `${audit.summary.negative_energy_count.toLocaleString()} negative Int-kWh-I readings detected.`
    );
  }
  if (baseline && baseline.missing_lag_records > 0) {
    warnings.push(
      `${baseline.missing_lag_records.toLocaleString()} validation records lacked a t-7d lag.`
    );
  }

  return (
    <section className="border border-[#232830] bg-[#111418]">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#232830] px-4 py-3">
        <div className="flex items-center gap-3">
          <span className="h-3 w-0.5 bg-[#c8e64a]" />
          <span className="font-mono-tech text-xs uppercase tracking-widest text-[#eef1f5]">
            Forecasting Readiness &amp; Baseline
          </span>
          <StatusIndicator
            label={baseline ? "BASELINE EVALUATED" : loading ? "EVALUATING..." : "READY"}
            tone={baseline ? "lime" : "muted"}
          />
        </div>

        <button
          type="button"
          onClick={onEvaluateBaseline}
          disabled={loading}
          className="cursor-pointer border border-[#c8e64a]/50 bg-[#c8e64a]/10 px-3 py-1 font-mono-tech text-[11px] uppercase tracking-wider text-[#c8e64a] transition-colors hover:bg-[#c8e64a]/20 disabled:opacity-50"
        >
          {loading ? "EVALUATING..." : "EVALUATE BASELINE (t - 7d)"}
        </button>
      </div>

      {error && (
        <div className="border-b border-[#232830] bg-[#d97736]/10 px-4 py-2.5 font-mono-tech text-xs text-[#d97736]">
          {error}
        </div>
      )}

      <div className="grid grid-cols-2 gap-px border-b border-[#232830] bg-[#232830] sm:grid-cols-5">
        <div className="bg-[#111418] p-3.5">
          <div className="font-mono-tech text-[10px] uppercase tracking-widest text-[#7f8896]">
            Audit Status
          </div>
          <div className="mt-1.5 font-mono-tech text-base font-semibold text-[#eef1f5]">
            {audit ? audit.audit_status.toUpperCase() : "PENDING"}
          </div>
        </div>
        <div className="bg-[#111418] p-3.5">
          <div className="font-mono-tech text-[10px] uppercase tracking-widest text-[#7f8896]">
            Validation Coverage
          </div>
          <div className="mt-1.5 font-mono-tech text-base font-semibold text-[#c8e64a]">
            {baseline ? `${baseline.validation_coverage_pct}%` : "—"}
          </div>
        </div>
        <div className="bg-[#111418] p-3.5">
          <div className="font-mono-tech text-[10px] uppercase tracking-widest text-[#7f8896]">
            Baseline WAPE
          </div>
          <div className="mt-1.5 font-mono-tech text-base font-semibold text-[#eef1f5]">
            {wapePct}
          </div>
        </div>
        <div className="bg-[#111418] p-3.5">
          <div className="font-mono-tech text-[10px] uppercase tracking-widest text-[#7f8896]">
            Baseline MAE
          </div>
          <div className="mt-1.5 font-mono-tech text-base font-semibold text-[#eef1f5]">
            {maeVal}
          </div>
        </div>
        <div className="bg-[#111418] p-3.5">
          <div className="font-mono-tech text-[10px] uppercase tracking-widest text-[#7f8896]">
            Peak WAPE (18-22h)
          </div>
          <div className="mt-1.5 font-mono-tech text-base font-semibold text-[#eef1f5]">
            {peakWapePct}
          </div>
        </div>
      </div>

      <div className="p-4 font-mono-tech text-xs text-[#7f8896]">
        {warnings.length > 0 ? (
          <div className="space-y-1 text-[#d97736]">
            {warnings.map((w, idx) => (
              <div key={idx}>• {w}</div>
            ))}
          </div>
        ) : (
          <div>
            No data-quality warnings flagged yet. Click{" "}
            <span className="text-[#eef1f5]">EVALUATE BASELINE (t - 7d)</span> to run
            chronological validation on August–September 2026.
          </div>
        )}
      </div>
    </section>
  );
};
