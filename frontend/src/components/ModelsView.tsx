import React from "react";
import { StatusIndicator } from "./StatusIndicator";

interface ModelsViewProps {
  finalReport: Record<string, any> | null;
}

export const ModelsView: React.FC<ModelsViewProps> = ({ finalReport }) => {
  const sep = finalReport?.september_validation;
  const oct = finalReport?.october_predictions;
  const breakdown: Record<string, number> = oct?.fallback_breakdown ?? {};
  const totalPreds: number = oct?.total_predictions ?? 0;

  return (
    <section className="space-y-5">
      <div className="border border-[#232830] bg-[#111418]">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#232830] px-4 py-3">
          <div className="flex items-center gap-3">
            <span className="h-3 w-0.5 bg-[#c8e64a]" />
            <span className="font-mono-tech text-xs uppercase tracking-widest text-[#eef1f5]">
              Final Model Selection &amp; Validation
            </span>
            <StatusIndicator
              label={finalReport ? "STRATEGY SELECTED" : "UNAVAILABLE"}
              tone={finalReport ? "lime" : "muted"}
            />
          </div>
          <span className="font-mono-tech text-[11px] uppercase tracking-wider text-[#c8e64a]">
            {finalReport?.selected_strategy ?? "—"}
          </span>
        </div>

        <div className="grid grid-cols-1 gap-px border-b border-[#232830] bg-[#232830] md:grid-cols-2">
          <div className="bg-[#111418] p-4 font-mono-tech text-xs">
            <div className="mb-2 text-[10px] uppercase tracking-widest text-[#c8e64a]">
              Selected Strategy: Previous-Week Baseline + Hierarchy Fallback
            </div>
            <div className="space-y-1.5">
              <div className="flex justify-between">
                <span className="text-[#7f8896]">SEP 2026 WAPE:</span>
                <span className="text-[#c8e64a]">
                  {sep?.baseline?.wape != null ? `${(sep.baseline.wape * 100).toFixed(2)}%` : "—"}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#7f8896]">SEP 2026 MAE:</span>
                <span className="text-[#eef1f5]">
                  {sep?.baseline?.mae != null ? sep.baseline.mae.toFixed(4) : "—"}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#7f8896]">SEP 2026 PEAK WAPE (18-22H):</span>
                <span className="text-[#eef1f5]">
                  {sep?.baseline?.peak_wape_18_22 != null
                    ? `${(sep.baseline.peak_wape_18_22 * 100).toFixed(2)}%`
                    : "—"}
                </span>
              </div>
            </div>
          </div>

          <div className="bg-[#111418] p-4 font-mono-tech text-xs">
            <div className="mb-2 text-[10px] uppercase tracking-widest text-[#d97736]">
              Experimental Model (Not Selected): LightGBM Direct v4
            </div>
            <div className="space-y-1.5">
              <div className="flex justify-between">
                <span className="text-[#7f8896]">SEP 2026 WAPE:</span>
                <span className="text-[#d97736]">
                  {sep?.lgbm_direct_v4?.wape != null
                    ? `${(sep.lgbm_direct_v4.wape * 100).toFixed(2)}%`
                    : "—"}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#7f8896]">SEP 2026 MAE:</span>
                <span className="text-[#eef1f5]">
                  {sep?.lgbm_direct_v4?.mae != null ? sep.lgbm_direct_v4.mae.toFixed(4) : "—"}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#7f8896]">DECISION:</span>
                <span className="text-[#7f8896]">
                  REJECTED (DID NOT BEAT BASELINE ON SEP 2026)
                </span>
              </div>
            </div>
          </div>
        </div>

        <div className="p-4">
          <div className="mb-3 font-mono-tech text-[10px] uppercase tracking-widest text-[#7f8896]">
            October 2026 Fallback Coverage ({totalPreds.toLocaleString()} Total Predictions)
          </div>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-5">
            {Object.entries(breakdown).map(([source, count]) => {
              const pct = totalPreds > 0 ? ((count / totalPreds) * 100).toFixed(2) : "0.00";
              return (
                <div key={source} className="border border-[#232830] bg-[#0b0d10]/60 p-3 font-mono-tech">
                  <div className="truncate text-[10px] uppercase text-[#7f8896]" title={source}>
                    {source}
                  </div>
                  <div className="mt-1 text-sm font-semibold text-[#eef1f5]">
                    {count.toLocaleString()}
                  </div>
                  <div className="text-[10px] text-[#c8e64a]">{pct}%</div>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </section>
  );
};
