import React, { useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { fetchOctoberExplorer } from "../services/api";
import type { FeederRecord } from "../types/grid";
import { StatusIndicator } from "./StatusIndicator";

interface ForecastExplorerProps {
  feeders: FeederRecord[];
}

const INTERVALS = [
  "00:15", "03:00", "06:00", "09:00", "12:00", "15:00", "18:00", "19:30", "21:00", "23:45",
];

const OCTOBER_DATES = Array.from({ length: 31 }, (_, i) => {
  const day = String(i + 1).padStart(2, "0");
  return `2026-10-${day}`;
});

export const ForecastExplorer: React.FC<ForecastExplorerProps> = ({ feeders }) => {
  const [feederCode, setFeederCode] = useState<string>(
    feeders[0]?.feeder_code ?? "XXX100006"
  );
  const [date, setDate] = useState<string>("2026-10-01");
  const [interval, setInterval] = useState<string>("12:00");
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<{
    prediction: {
      feeder_code: string;
      timestamp: string;
      predicted_kwh: number;
      fallback_source: string;
    };
    day_trend: Array<{ timestamp: string; predicted_kwh: number; fallback_source: string }>;
  } | null>(null);

  const handleGenerate = () => {
    setLoading(true);
    setError(null);
    fetchOctoberExplorer(feederCode, date, interval)
      .then((res) => setResult(res))
      .catch((err: Error) => {
        setResult(null);
        setError(err.message);
      })
      .finally(() => setLoading(false));
  };

  return (
    <section className="space-y-5">
      <div className="border border-[#232830] bg-[#111418]">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#232830] px-4 py-3">
          <div className="flex items-center gap-3">
            <span className="h-3 w-0.5 bg-[#c8e64a]" />
            <span className="font-mono-tech text-xs uppercase tracking-widest text-[#eef1f5]">
              Interactive Forecast Explorer — October 2026 Hidden-Test
            </span>
            <StatusIndicator
              label={result ? "PREDICTION RETRIEVED" : "READY"}
              tone={result ? "lime" : "muted"}
            />
          </div>
          <span className="font-mono-tech text-[10px] uppercase tracking-wider text-[#7f8896]">
            MODEL-GENERATED FORECASTS (NO HIDDEN ACTUALS)
          </span>
        </div>

        {/* Controls */}
        <div className="grid grid-cols-1 gap-3 border-b border-[#232830] p-4 sm:grid-cols-4">
          <div>
            <label className="mb-1 block font-mono-tech text-[10px] uppercase tracking-wider text-[#7f8896]">
              Feeder (METER_CODE)
            </label>
            <select
              value={feederCode}
              onChange={(e) => setFeederCode(e.target.value)}
              className="w-full border border-[#232830] bg-[#0b0d10] px-3 py-2 font-mono-tech text-xs text-[#eef1f5] focus:border-[#c8e64a] focus:outline-none"
            >
              {feeders.length > 0 ? (
                feeders.map((f) => (
                  <option key={f.feeder_code} value={f.feeder_code}>
                    {f.feeder_code} {f.substation ? `(${f.substation})` : ""}
                  </option>
                ))
              ) : (
                <option value="XXX100006">XXX100006</option>
              )}
            </select>
          </div>

          <div>
            <label className="mb-1 block font-mono-tech text-[10px] uppercase tracking-wider text-[#7f8896]">
              October 2026 Date
            </label>
            <select
              value={date}
              onChange={(e) => setDate(e.target.value)}
              className="w-full border border-[#232830] bg-[#0b0d10] px-3 py-2 font-mono-tech text-xs text-[#eef1f5] focus:border-[#c8e64a] focus:outline-none"
            >
              {OCTOBER_DATES.map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block font-mono-tech text-[10px] uppercase tracking-wider text-[#7f8896]">
              15-Min Interval
            </label>
            <select
              value={interval}
              onChange={(e) => setInterval(e.target.value)}
              className="w-full border border-[#232830] bg-[#0b0d10] px-3 py-2 font-mono-tech text-xs text-[#eef1f5] focus:border-[#c8e64a] focus:outline-none"
            >
              {INTERVALS.map((slot) => (
                <option key={slot} value={slot}>
                  {slot}
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-end">
            <button
              type="button"
              onClick={handleGenerate}
              disabled={loading}
              className="w-full cursor-pointer border border-[#c8e64a]/60 bg-[#c8e64a]/15 px-4 py-2 font-mono-tech text-xs uppercase tracking-wider text-[#c8e64a] transition-colors hover:bg-[#c8e64a]/25 disabled:opacity-50"
            >
              {loading ? "QUERYING PARQUET..." : "RETRIEVE FORECAST"}
            </button>
          </div>
        </div>

        {error && (
          <div className="border-b border-[#232830] bg-[#d97736]/10 px-4 py-2.5 font-mono-tech text-xs text-[#d97736]">
            {error}
          </div>
        )}

        {result && (
          <div className="space-y-4 p-4">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="border border-[#232830] bg-[#0b0d10]/60 p-3.5 font-mono-tech">
                <div className="text-[10px] uppercase tracking-widest text-[#7f8896]">
                  Predicted Energy
                </div>
                <div className="mt-1 text-xl font-semibold text-[#c8e64a]">
                  {result.prediction.predicted_kwh.toFixed(4)} kWh
                </div>
              </div>
              <div className="border border-[#232830] bg-[#0b0d10]/60 p-3.5 font-mono-tech">
                <div className="text-[10px] uppercase tracking-widest text-[#7f8896]">
                  Fallback Source
                </div>
                <div className="mt-1 text-sm font-semibold uppercase text-[#eef1f5]">
                  {result.prediction.fallback_source}
                </div>
              </div>
              <div className="border border-[#232830] bg-[#0b0d10]/60 p-3.5 font-mono-tech">
                <div className="text-[10px] uppercase tracking-widest text-[#7f8896]">
                  Target Timestamp
                </div>
                <div className="mt-1 text-sm font-semibold text-[#eef1f5]">
                  {result.prediction.timestamp}
                </div>
              </div>
            </div>

            <div className="grid-backdrop h-64 border border-[#232830] p-3">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={result.day_trend}>
                  <CartesianGrid stroke="#232830" strokeDasharray="3 3" vertical={false} />
                  <XAxis dataKey="timestamp" stroke="#7f8896" tick={{ fill: "#7f8896", fontSize: 10 }} />
                  <YAxis
                    stroke="#7f8896"
                    domain={["auto", "auto"]}
                    tick={{ fill: "#7f8896", fontSize: 10 }}
                    label={{ value: "kWh / 15m", angle: -90, position: "insideLeft", fill: "#7f8896", fontSize: 10 }}
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#111418",
                      borderColor: "#323944",
                      color: "#eef1f5",
                      fontSize: "12px",
                    }}
                  />
                  <Line type="monotone" dataKey="predicted_kwh" stroke="#c8e64a" strokeWidth={2} dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
        )}
      </div>
    </section>
  );
};
