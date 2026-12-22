import React from "react";
import type { FeederRecord } from "../types/grid";

interface FeederTableProps {
  feeders: FeederRecord[];
  totalCount?: number;
  page?: number;
  pageSize?: number;
  onPageChange?: (nextPage: number) => void;
}

export const FeederTable: React.FC<FeederTableProps> = ({
  feeders,
  totalCount,
  page = 1,
  pageSize = 25,
  onPageChange,
}) => {
  const total = totalCount ?? feeders.length;
  const startIdx = (page - 1) * pageSize;
  const pagedFeeders = feeders.slice(startIdx, startIdx + pageSize);
  const totalPages = Math.max(1, Math.ceil(feeders.length / pageSize));

  return (
    <div className="border border-[#232830] bg-[#111418]">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#232830] px-4 py-3">
        <span className="font-mono-tech text-xs uppercase tracking-widest text-[#eef1f5]">
          Feeder Master Registry
        </span>
        <div className="flex items-center gap-3 font-mono-tech text-[11px] uppercase tracking-wider text-[#7f8896]">
          <span>
            SHOWING {feeders.length > 0 ? startIdx + 1 : 0}–{Math.min(startIdx + pageSize, feeders.length)} OF{" "}
            <span className="text-[#c8e64a]">{total.toLocaleString()}</span> TOTAL
          </span>
          {onPageChange && feeders.length > pageSize && (
            <div className="flex items-center gap-1">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => onPageChange(page - 1)}
                className="cursor-pointer border border-[#232830] px-2 py-0.5 text-[10px] text-[#eef1f5] hover:border-[#c8e64a]/50 disabled:opacity-40"
              >
                PREV
              </button>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => onPageChange(page + 1)}
                className="cursor-pointer border border-[#232830] px-2 py-0.5 text-[10px] text-[#eef1f5] hover:border-[#c8e64a]/50 disabled:opacity-40"
              >
                NEXT
              </button>
            </div>
          )}
        </div>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left">
          <thead>
            <tr className="border-b border-[#232830] bg-[#0b0d10]/50 font-mono-tech text-[10px] uppercase tracking-widest text-[#7f8896]">
              <th className="px-4 py-2.5">Feeder Code</th>
              <th className="px-4 py-2.5">Circle</th>
              <th className="px-4 py-2.5">Division</th>
              <th className="px-4 py-2.5">Substation</th>
              <th className="px-4 py-2.5 text-right">Multiplying Factor</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#232830]/70 font-mono-tech text-xs">
            {feeders.length === 0 ? (
              <tr>
                <td colSpan={5} className="px-4 py-8 text-center text-[#7f8896]">
                  No feeder records loaded. Configure PostgreSQL and ingest{" "}
                  <span className="text-[#eef1f5]">feeder_master</span> to populate.
                </td>
              </tr>
            ) : (
              pagedFeeders.map((f) => (
                <tr key={f.feeder_code} className="hover:bg-[#161a20]">
                  <td className="px-4 py-2.5 text-[#c8e64a]">{f.feeder_code}</td>
                  <td className="px-4 py-2.5 text-[#eef1f5]">{f.circle ?? "—"}</td>
                  <td className="px-4 py-2.5 text-[#eef1f5]">{f.division ?? "—"}</td>
                  <td className="px-4 py-2.5 text-[#eef1f5]">{f.substation ?? "—"}</td>
                  <td className="px-4 py-2.5 text-right text-[#eef1f5]">
                    {f.multiplying_factor.toFixed(2)}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};
