import React from "react";

interface StatusIndicatorProps {
  label: string;
  tone?: "lime" | "orange" | "muted";
  pulse?: boolean;
}

export const StatusIndicator: React.FC<StatusIndicatorProps> = ({
  label,
  tone = "muted",
  pulse = false,
}) => {
  const dotColor =
    tone === "lime"
      ? "bg-[#c8e64a]"
      : tone === "orange"
        ? "bg-[#d97736]"
        : "bg-[#7f8896]";

  const borderColor =
    tone === "lime"
      ? "border-[#c8e64a]/30 text-[#c8e64a] bg-[#c8e64a]/5"
      : tone === "orange"
        ? "border-[#d97736]/40 text-[#d97736] bg-[#d97736]/10"
        : "border-[#232830] text-[#7f8896] bg-[#161a20]";

  return (
    <span
      className={`inline-flex items-center gap-2 rounded-sm border px-2.5 py-1 font-mono-tech text-[11px] uppercase tracking-wider ${borderColor}`}
    >
      <span className="relative flex h-2 w-2">
        {pulse && (
          <span
            className={`absolute inline-flex h-full w-full animate-ping rounded-full opacity-75 ${dotColor}`}
          />
        )}
        <span className={`relative inline-flex h-2 w-2 rounded-full ${dotColor}`} />
      </span>
      {label}
    </span>
  );
};
