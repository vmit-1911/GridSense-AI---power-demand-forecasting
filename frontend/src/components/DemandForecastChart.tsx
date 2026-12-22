import React from "react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { ForecastRecord } from "../types/grid";

interface DemandForecastChartProps {
  title: string;
  subtitle?: string;
  data: ForecastRecord[];
}

export const DemandForecastChart: React.FC<DemandForecastChartProps> = ({
  title,
  subtitle = "P10 / P50 / P90 QUANTILE BAND",
  data,
}) => {
  const hasData = data.length > 0;

  return (
    <div className="flex flex-col border border-[#232830] bg-[#111418]">
      <div className="flex items-center justify-between border-b border-[#232830] px-4 py-3">
        <span className="font-mono-tech text-xs uppercase tracking-widest text-[#eef1f5]">
          {title}
        </span>
        <span className="font-mono-tech text-[11px] uppercase tracking-wider text-[#7f8896]">
          {subtitle}
        </span>
      </div>

      <div className="grid-backdrop relative h-72 w-full p-4">
        {hasData ? (
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={data} margin={{ top: 10, right: 16, left: 0, bottom: 0 }}>
              <CartesianGrid stroke="#232830" strokeDasharray="3 3" vertical={false} />
              <XAxis
                dataKey="forecast_timestamp"
                stroke="#7f8896"
                tick={{ fill: "#7f8896", fontSize: 11 }}
                tickLine={false}
              />
              <YAxis
                stroke="#7f8896"
                domain={["auto", "auto"]}
                tick={{ fill: "#7f8896", fontSize: 11 }}
                tickLine={false}
                axisLine={false}
                label={{
                  value: "kWh / 15m",
                  angle: -90,
                  position: "insideLeft",
                  fill: "#7f8896",
                  fontSize: 10,
                }}
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#111418",
                  borderColor: "#323944",
                  color: "#eef1f5",
                  fontSize: "12px",
                }}
              />
              <Area
                type="monotone"
                dataKey="p90_prediction"
                stroke="none"
                fill="#c8e64a"
                fillOpacity={0.12}
              />
              <Line
                type="monotone"
                dataKey="p50_prediction"
                stroke="#c8e64a"
                strokeWidth={2}
                dot={false}
              />
            </ComposedChart>
          </ResponsiveContainer>
        ) : (
          <div className="flex h-full flex-col items-center justify-center border border-dashed border-[#232830] bg-[#0b0d10]/60 p-6 text-center">
            <span className="font-mono-tech text-xs uppercase tracking-widest text-[#d97736]">
              DEMO PLACEHOLDER — NO MODEL FORECASTS LOADED
            </span>
            <p className="mt-2 max-w-md text-xs text-[#7f8896]">
              Forecasting model is not yet trained or validated. Once LightGBM quantile
              predictions are generated and stored in PostgreSQL, P10–P90 demand bands
              will render here.
            </p>
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#232830] px-4 py-2 font-mono-tech text-[10px] uppercase tracking-wider text-[#7f8896]">
        <span>
          {hasData
            ? `SAMPLE WINDOW: ${data.length} FORECAST INTERVALS (${data[0].forecast_timestamp.slice(0, 10)} → ${data[data.length - 1].forecast_timestamp.slice(0, 10)})`
            : "HORIZON: —"}
        </span>
        <span>RESOLUTION: 15-MIN INTERVAL (NOT FULL-MONTH AGGREGATE)</span>
      </div>
    </div>
  );
};
