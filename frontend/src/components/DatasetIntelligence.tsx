import React from "react";
import type { DatasetAuditReport, DatasetDiscoveryResponse } from "../types/grid";
import { StatusIndicator } from "./StatusIndicator";

interface DatasetIntelligenceProps {
  discovery: DatasetDiscoveryResponse | null;
  audit: DatasetAuditReport | null;
  loading: boolean;
  error: string | null;
  onRunAudit: () => void;
}

function formatNumber(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  return n.toLocaleString();
}

export const DatasetIntelligence: React.FC<DatasetIntelligenceProps> = ({
  discovery,
  audit,
  loading,
  error,
  onRunAudit,
}) => {
  const partitions = audit?.discovery.partitions ?? discovery?.partitions ?? [];
  const totalRows = audit?.discovery.total_rows ?? discovery?.total_rows ?? null;
  const totalColumns =
    partitions.find((p) => p.columns && p.columns.length > 0)?.columns?.length ?? null;

  const trainPart = audit?.partitions?.train;
  const valPart = audit?.partitions?.validation;

  return (
    <section className="border border-[#232830] bg-[#111418]">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#232830] px-4 py-3">
        <div className="flex items-center gap-3">
          <span className="h-3 w-0.5 bg-[#c8e64a]" />
          <span className="font-mono-tech text-xs uppercase tracking-widest text-[#eef1f5]">
            Dataset Intelligence
          </span>
          <StatusIndicator
            label={
              error
                ? "MANIFEST ERROR"
                : discovery || audit
                  ? "MANIFEST CONNECTED"
                  : loading
                    ? "DISCOVERING..."
                    : "UNSCANNED"
            }
            tone={error ? "orange" : discovery || audit ? "lime" : "muted"}
          />
        </div>

        <button
          type="button"
          onClick={onRunAudit}
          disabled={loading}
          className="cursor-pointer border border-[#c8e64a]/50 bg-[#c8e64a]/10 px-3 py-1 font-mono-tech text-[11px] uppercase tracking-wider text-[#c8e64a] transition-colors hover:bg-[#c8e64a]/20 disabled:opacity-50"
        >
          {loading ? "AUDITING..." : "RUN STREAMING AUDIT"}
        </button>
      </div>

      {error && (
        <div className="border-b border-[#232830] bg-[#d97736]/10 px-4 py-2.5 font-mono-tech text-xs text-[#d97736]">
          {error}
        </div>
      )}

      {/* Top Metrics */}
      <div className="grid grid-cols-2 gap-px border-b border-[#232830] bg-[#232830] sm:grid-cols-4">
        <div className="bg-[#111418] p-3.5">
          <div className="font-mono-tech text-[10px] uppercase tracking-widest text-[#7f8896]">
            Total Rows (Manifest)
          </div>
          <div className="mt-1.5 font-mono-tech text-lg font-semibold text-[#eef1f5]">
            {formatNumber(totalRows)}
          </div>
        </div>
        <div className="bg-[#111418] p-3.5">
          <div className="font-mono-tech text-[10px] uppercase tracking-widest text-[#7f8896]">
            Survey Columns
          </div>
          <div className="mt-1.5 font-mono-tech text-lg font-semibold text-[#eef1f5]">
            {formatNumber(totalColumns)}
          </div>
        </div>
        <div className="bg-[#111418] p-3.5">
          <div className="font-mono-tech text-[10px] uppercase tracking-widest text-[#7f8896]">
            Feeder Coverage
          </div>
          <div className="mt-1.5 font-mono-tech text-lg font-semibold text-[#c8e64a]">
            {audit
              ? `${audit.feeder_coverage.matched_feeder_count} / ${audit.feeder_coverage.master_feeder_count}`
              : "—"}
          </div>
        </div>
        <div className="bg-[#111418] p-3.5">
          <div className="font-mono-tech text-[10px] uppercase tracking-widest text-[#7f8896]">
            Data Quality Status
          </div>
          <div className="mt-1.5 font-mono-tech text-lg font-semibold text-[#eef1f5]">
            {audit ? audit.audit_status.toUpperCase() : "NOT AUDITED"}
          </div>
        </div>
      </div>

      {/* Date Ranges & Quality Counts */}
      <div className="grid grid-cols-1 gap-px border-b border-[#232830] bg-[#232830] md:grid-cols-2">
        <div className="bg-[#111418] p-4 font-mono-tech text-xs">
          <div className="mb-2 text-[10px] uppercase tracking-widest text-[#7f8896]">
            Partition Date Ranges (Observed)
          </div>
          <div className="space-y-1.5">
            <div className="flex justify-between">
              <span className="text-[#7f8896]">TRAIN:</span>
              <span className="text-[#eef1f5]">
                {trainPart?.min_timestamp && trainPart?.max_timestamp
                  ? `${trainPart.min_timestamp.slice(0, 10)} → ${trainPart.max_timestamp.slice(0, 10)}`
                  : "—"}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#7f8896]">VALIDATION:</span>
              <span className="text-[#eef1f5]">
                {valPart?.min_timestamp && valPart?.max_timestamp
                  ? `${valPart.min_timestamp.slice(0, 10)} → ${valPart.max_timestamp.slice(0, 10)}`
                  : "—"}
              </span>
            </div>
          </div>
        </div>

        <div className="bg-[#111418] p-4 font-mono-tech text-xs">
          <div className="mb-2 text-[10px] uppercase tracking-widest text-[#7f8896]">
            Audit Counts (Sampled Row Groups)
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div className="flex justify-between">
              <span className="text-[#7f8896]">NULL CELLS:</span>
              <span className="text-[#eef1f5]">
                {formatNumber(audit?.summary.total_null_cells)}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#7f8896]">DUPLICATES:</span>
              <span className="text-[#eef1f5]">
                {formatNumber(audit?.summary.duplicate_count)}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#7f8896]">MISSING INT:</span>
              <span className="text-[#eef1f5]">
                {formatNumber(audit?.summary.missing_interval_count)}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#7f8896]">NEG ENERGY:</span>
              <span className="text-[#d97736]">
                {formatNumber(audit?.summary.negative_energy_count)}
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Partition Discovery Table */}
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left font-mono-tech text-xs">
          <thead>
            <tr className="border-b border-[#232830] bg-[#0b0d10]/50 text-[10px] uppercase tracking-widest text-[#7f8896]">
              <th className="px-4 py-2">Partition</th>
              <th className="px-4 py-2 text-right">Files</th>
              <th className="px-4 py-2 text-right">Rows</th>
              <th className="px-4 py-2 text-right">Size (MB)</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#232830]/70">
            {partitions.length === 0 ? (
              <tr>
                <td colSpan={4} className="px-4 py-6 text-center text-[#7f8896]">
                  No partitions discovered yet. Click{" "}
                  <span className="text-[#eef1f5]">RUN STREAMING AUDIT</span> or wait for
                  manifest discovery.
                </td>
              </tr>
            ) : (
              partitions.map((p) => (
                <tr key={p.partition} className="hover:bg-[#161a20]">
                  <td className="px-4 py-2 uppercase text-[#c8e64a]">{p.partition}</td>
                  <td className="px-4 py-2 text-right text-[#eef1f5]">{p.file_count}</td>
                  <td className="px-4 py-2 text-right text-[#eef1f5]">
                    {formatNumber(p.total_rows)}
                  </td>
                  <td className="px-4 py-2 text-right text-[#7f8896]">
                    {(p.total_size_bytes / (1024 * 1024)).toFixed(2)}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
};
