import React, { useEffect, useState } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { fetchGridOperations } from "../services/api";
import { KpiCard } from "./KpiCard";

type StatusFilter = "ALL" | "NORMAL" | "WARNING" | "CRITICAL";

const STATUS_COLORS = {
  NORMAL: "#c8e64a",
  WARNING: "#d97736",
  CRITICAL: "#ef4444",
};

export const GridOperations: React.FC = () => {
  const [data, setData] = useState<Awaited<ReturnType<typeof fetchGridOperations>> | null>(null);
  const [substation, setSubstation] = useState<string>("");
  const [selectedCode, setSelectedCode] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("ALL");
  const [historyMode, setHistoryMode] = useState<"feeder" | "aggregate">("feeder");
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    fetchGridOperations(substation || undefined)
      .then((res) => {
        setData(res);
        if (res.selected_substation && !substation) {
          setSubstation(res.selected_substation);
        }
        if (res.feeders.length > 0) {
          setSelectedCode(res.feeders[0].feeder_code);
        }
        setError(null);
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false));
  }, [substation]);

  if (loading && !data) {
    return (
      <div className="border border-[#232830] bg-[#111418] p-8 text-center font-mono-tech text-xs text-[#7f8896]">
        LOADING SCADA DISTRIBUTION HIERARCHY...
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="border border-[#d97736]/40 bg-[#d97736]/10 p-6 font-mono-tech text-xs text-[#d97736]">
        {error ?? "Grid Operations data unavailable."}
      </div>
    );
  }

  const filteredFeeders =
    statusFilter === "ALL"
      ? data.feeders
      : data.feeders.filter((f) => f.status === statusFilter);

  const selectedFeeder =
    data.feeders.find((f) => f.feeder_code === selectedCode) ?? data.feeders[0];

  const chartData =
    historyMode === "aggregate" ? data.aggregate_history : selectedFeeder?.history ?? [];

  const vals = chartData.map((d) => d.kwh);
  const minVal = vals.length ? Math.min(...vals) : 0;
  const maxVal = vals.length ? Math.max(...vals) : 0;
  const avgVal = vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : 0;

  const sortedByLoad = [...data.feeders].sort((a, b) => b.predicted_kwh - a.predicted_kwh);

  const rowHeight = 64;
  const svgHeight = Math.max(260, filteredFeeders.length * rowHeight + 40);
  const busX = 240;
  const busTop = 24;
  const busBottom = svgHeight - 24;

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border border-[#232830] bg-[#111418] px-4 py-2.5 font-mono-tech text-xs">
        <div className="flex items-center gap-3">
          <span className="text-[10px] uppercase tracking-widest text-[#7f8896]">
            SUBSTATION:
          </span>
          <select
            value={substation}
            onChange={(e) => setSubstation(e.target.value)}
            className="border border-[#232830] bg-[#0b0d10] px-2.5 py-1 text-xs text-[#c8e64a] focus:border-[#c8e64a] focus:outline-none"
          >
            {data.substations.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </div>

        <div className="flex items-center gap-1.5">
          {(["ALL", "NORMAL", "WARNING", "CRITICAL"] as StatusFilter[]).map((st) => (
            <button
              key={st}
              type="button"
              onClick={() => setStatusFilter(st)}
              className={`cursor-pointer border px-2.5 py-1 text-[10px] uppercase tracking-wider ${
                statusFilter === st
                  ? "border-[#c8e64a] bg-[#c8e64a]/10 text-[#c8e64a]"
                  : "border-[#232830] text-[#7f8896] hover:text-[#eef1f5]"
              }`}
            >
              {st}
            </button>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Total Aggregated Demand"
          value={data.total_demand_kwh.toFixed(2)}
          unit="kWh / 15m"
          sublabel="Derived from Oct 1 forecasts"
          accent="lime"
        />
        <KpiCard
          label="Main Bus Reference"
          value="11.00"
          unit="kV"
          sublabel="Logical distribution level"
          accent="lime"
        />
        <KpiCard
          label="Represented Feeders"
          value={String(data.feeder_count).padStart(2, "0")}
          unit={`/ ${String(data.feeder_count).padStart(2, "0")}`}
          sublabel={data.selected_substation ?? "Substation"}
          accent="lime"
        />
        <KpiCard
          label="Forecast / Quality Alerts"
          value={String(data.alert_count).padStart(2, "0")}
          unit="ALERTS"
          sublabel="Fallback or >1.5x avg rules"
          accent={data.alert_count > 0 ? "orange" : "lime"}
        />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="flex flex-col border border-[#232830] bg-[#111418] lg:col-span-8">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#232830] px-4 py-2.5">
            <span className="font-mono-tech text-xs uppercase tracking-widest text-[#eef1f5]">
              Single-Line Logical Distribution Diagram
            </span>
            <span className="font-mono-tech text-[10px] uppercase tracking-wider text-[#7f8896]">
              {data.selected_substation} / 11.0 kV BUS A
            </span>
          </div>

          <div className="grid-backdrop overflow-x-auto p-3">
            <svg
              viewBox={`0 0 760 ${svgHeight}`}
              className="w-full min-w-[640px]"
              role="img"
              aria-label="Single-Line Logical Distribution Diagram"
            >
              <g transform={`translate(20, ${svgHeight / 2 - 36})`}>
                <rect width="110" height="72" fill="#0b0d10" stroke="#c8e64a" strokeWidth="1.2" />
                <circle cx="24" cy="36" r="10" fill="none" stroke="#c8e64a" strokeWidth="1.5" />
                <circle cx="36" cy="36" r="10" fill="none" stroke="#c8e64a" strokeWidth="1.5" />
                <text x="54" y="28" fill="#7f8896" fontSize="8" fontFamily="monospace">
                  S01 INCOMER
                </text>
                <text x="54" y="42" fill="#eef1f5" fontSize="10" fontFamily="monospace" fontWeight="bold">
                  {data.total_demand_kwh.toFixed(2)}
                </text>
                <text x="54" y="54" fill="#c8e64a" fontSize="8" fontFamily="monospace">
                  kWh/15m
                </text>
              </g>

              <line x1="130" y1={svgHeight / 2} x2="165" y2={svgHeight / 2} stroke="#c8e64a" strokeWidth="2" />
              <g transform={`translate(165, ${svgHeight / 2 - 12})`}>
                <rect width="34" height="24" fill="#0b0d10" stroke="#c8e64a" strokeWidth="1.5" />
                <line x1="6" y1="6" x2="28" y2="18" stroke="#c8e64a" strokeWidth="1.5" />
                <text x="3" y="-4" fill="#7f8896" fontSize="8" fontFamily="monospace">
                  CB-01
                </text>
              </g>
              <line x1="199" y1={svgHeight / 2} x2={busX} y2={svgHeight / 2} stroke="#c8e64a" strokeWidth="2" />

              <rect x={busX - 3} y={busTop} width="6" height={busBottom - busTop} fill="#c8e64a" />
              <rect x={busX - 24} y={busTop - 16} width="48" height="14" fill="#c8e64a" />
              <text x={busX} y={busTop - 6} textAnchor="middle" fill="#0b0d10" fontSize="9" fontFamily="monospace" fontWeight="bold">
                BUS A
              </text>

              {filteredFeeders.map((f, idx) => {
                const y = 44 + idx * rowHeight;
                const color = STATUS_COLORS[f.status];
                const isSelected = f.feeder_code === selectedFeeder?.feeder_code;
                return (
                  <g key={f.feeder_code} onClick={() => setSelectedCode(f.feeder_code)} className="cursor-pointer">
                    <circle cx={busX} cy={y} r="3.5" fill={color} />
                    <line x1={busX} y1={y} x2={310} y2={y} stroke={color} strokeWidth="1.8" />
                    <rect x="310" y={y - 9} width="22" height="18" fill="#0b0d10" stroke={color} strokeWidth="1.3" />
                    <circle cx="316" cy={y} r="2" fill={color} />
                    <circle cx="326" cy={y} r="2" fill={color} />
                    <line x1="332" y1={y} x2="380" y2={y} stroke={color} strokeWidth="1.8" />
                    <rect
                      x="380"
                      y={y - 22}
                      width="360"
                      height="44"
                      fill={isSelected ? "#161d14" : "#0b0d10"}
                      stroke={isSelected ? "#c8e64a" : color}
                      strokeWidth={isSelected ? "1.8" : "1"}
                    />
                    <circle cx="396" cy={y} r="5" fill={color} />
                    <text x="410" y={y - 4} fill="#eef1f5" fontSize="10" fontFamily="monospace" fontWeight="bold">
                      {f.slot_id} · {f.feeder_code}
                    </text>
                    <text x="410" y={y + 11} fill="#7f8896" fontSize="8" fontFamily="monospace">
                      {f.substation ?? "—"} · {f.status}
                    </text>
                    <text x="728" y={y + 3} textAnchor="end" fill={color} fontSize="11" fontFamily="monospace" fontWeight="bold">
                      {f.predicted_kwh.toFixed(2)} kWh
                    </text>
                  </g>
                );
              })}
            </svg>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#232830] px-4 py-2 font-mono-tech text-[10px] uppercase tracking-wider text-[#7f8896]">
            <span>LOGICAL DISTRIBUTION HIERARCHY — NOT PHYSICAL TELEMETRY</span>
            <div className="flex items-center gap-4">
              <span className="text-[#c8e64a]">● NORMAL</span>
              <span className="text-[#d97736]">● WARNING</span>
              <span className="text-[#ef4444]">● CRITICAL</span>
            </div>
          </div>
        </div>

        <div className="flex flex-col gap-4 lg:col-span-4">
          <div className="border border-[#232830] bg-[#111418]">
            <div className="flex items-center justify-between border-b border-[#232830] px-4 py-2.5">
              <span className="font-mono-tech text-xs uppercase tracking-widest text-[#eef1f5]">
                Demand History (Oct 1)
              </span>
              <div className="flex gap-1 font-mono-tech text-[10px]">
                <button
                  type="button"
                  onClick={() => setHistoryMode("feeder")}
                  className={`cursor-pointer border px-2 py-0.5 uppercase ${
                    historyMode === "feeder" ? "border-[#c8e64a] text-[#c8e64a]" : "border-[#232830] text-[#7f8896]"
                  }`}
                >
                  Feeder
                </button>
                <button
                  type="button"
                  onClick={() => setHistoryMode("aggregate")}
                  className={`cursor-pointer border px-2 py-0.5 uppercase ${
                    historyMode === "aggregate" ? "border-[#c8e64a] text-[#c8e64a]" : "border-[#232830] text-[#7f8896]"
                  }`}
                >
                  Aggregate
                </button>
              </div>
            </div>

            <div className="h-48 p-3">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={chartData}>
                  <CartesianGrid stroke="#232830" strokeDasharray="3 3" vertical={false} />
                  <XAxis dataKey="time" stroke="#7f8896" tick={{ fill: "#7f8896", fontSize: 10 }} />
                  <YAxis stroke="#7f8896" domain={["auto", "auto"]} tick={{ fill: "#7f8896", fontSize: 10 }} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#111418",
                      borderColor: "#323944",
                      color: "#eef1f5",
                      fontSize: "11px",
                    }}
                  />
                  <Area type="monotone" dataKey="kwh" stroke="#c8e64a" fill="#c8e64a" fillOpacity={0.15} strokeWidth={2} />
                </AreaChart>
              </ResponsiveContainer>
            </div>

            <div className="grid grid-cols-3 border-t border-[#232830] px-3 py-2 text-center font-mono-tech text-[10px] uppercase text-[#7f8896]">
              <span>MIN: {minVal.toFixed(2)}</span>
              <span>AVG: {avgVal.toFixed(2)}</span>
              <span>MAX: {maxVal.toFixed(2)}</span>
            </div>
          </div>

          <div className="border border-[#232830] bg-[#111418] p-4 font-mono-tech text-xs">
            <div className="mb-2 text-[10px] uppercase tracking-widest text-[#c8e64a]">
              Forecast Summary &amp; Hierarchy
            </div>
            <div className="space-y-1.5">
              <div className="flex justify-between">
                <span className="text-[#7f8896]">FEEDER:</span>
                <span className="text-[#eef1f5]">{selectedFeeder?.feeder_code}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#7f8896]">PREDICTED (12:00):</span>
                <span className="text-[#c8e64a]">{selectedFeeder?.predicted_kwh.toFixed(4)} kWh</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#7f8896]">FALLBACK SOURCE:</span>
                <span className="text-[#eef1f5]">{selectedFeeder?.fallback_source}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#7f8896]">CIRCLE / DIV:</span>
                <span className="text-[#eef1f5]">
                  {data.circle ?? "—"} / {data.division ?? "—"}
                </span>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="border border-[#232830] bg-[#111418] p-4">
          <div className="mb-3 font-mono-tech text-xs uppercase tracking-widest text-[#eef1f5]">
            Feeder Load Distribution
          </div>
          <div className="space-y-2 font-mono-tech text-xs">
            {sortedByLoad.map((f) => (
              <div key={f.feeder_code} className="space-y-1">
                <div className="flex justify-between">
                  <span className="text-[#eef1f5]">{f.feeder_code}</span>
                  <span className="text-[#c8e64a]">
                    {f.predicted_kwh.toFixed(2)} kWh ({f.share_pct}%)
                  </span>
                </div>
                <div className="h-1.5 w-full bg-[#232830]">
                  <div className="h-1.5 bg-[#c8e64a]" style={{ width: `${Math.min(100, f.share_pct)}%` }} />
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="border border-[#232830] bg-[#111418] p-4">
          <div className="mb-3 font-mono-tech text-xs uppercase tracking-widest text-[#eef1f5]">
            Forecast &amp; Data-Quality Alerts
          </div>
          {data.alerts.length === 0 ? (
            <div className="font-mono-tech text-xs text-[#7f8896]">
              No WARNING or CRITICAL alerts for {data.selected_substation}.
            </div>
          ) : (
            <div className="space-y-2 font-mono-tech text-xs">
              {data.alerts.map((a, idx) => (
                <button
                  key={idx}
                  type="button"
                  onClick={() => setSelectedCode(a.feeder_code)}
                  className="flex w-full cursor-pointer items-center justify-between border border-[#232830] bg-[#0b0d10]/60 px-3 py-2 text-left hover:border-[#d97736]"
                >
                  <div>
                    <span className={a.severity === "CRITICAL" ? "text-[#ef4444]" : "text-[#d97736]"}>
                      [{a.severity}]
                    </span>{" "}
                    <span className="text-[#eef1f5]">{a.feeder_code}</span>
                  </div>
                  <span className="text-[11px] text-[#7f8896]">
                    {a.category} ({a.value.toFixed(2)} / thr {a.threshold.toFixed(2)})
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
    </section>
  );
};
