import React from "react";

interface KpiCardProps {
  label: string;
  value: string;
  unit?: string;
  sublabel?: string;
  accent?: "lime" | "orange" | "neutral";
  isPlaceholder?: boolean;
}

export const KpiCard: React.FC<KpiCardProps> = ({
  label,
  value,
  unit,
  sublabel,
  accent = "neutral",
  isPlaceholder = false,
}) => {
  const barColor =
    accent === "lime"
      ? "bg-[#c8e64a]"
      : accent === "orange"
        ? "bg-[#d97736]"
        : "bg-[#323944]";

  return (
    <div className="flex flex-col justify-between border border-[#232830] bg-[#111418] p-4">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className={`h-3 w-0.5 ${barColor}`} />
          <span className="font-mono-tech text-[11px] uppercase tracking-widest text-[#7f8896]">
            {label}
          </span>
        </div>
        {isPlaceholder && (
          <span className="font-mono-tech text-[9px] uppercase tracking-wider text-[#7f8896]/80">
            NO DATA
          </span>
        )}
      </div>

      <div className="mt-3 flex items-baseline gap-2">
        <span className="font-mono-tech text-2xl font-semibold tracking-tight text-[#eef1f5]">
          {value}
        </span>
        {unit && (
          <span className="font-mono-tech text-xs uppercase text-[#7f8896]">
            {unit}
          </span>
        )}
      </div>

      {sublabel && (
        <div className="mt-2 border-t border-[#232830]/70 pt-2 font-mono-tech text-[10px] uppercase tracking-wider text-[#7f8896]">
          {sublabel}
        </div>
      )}
    </div>
  );
};
