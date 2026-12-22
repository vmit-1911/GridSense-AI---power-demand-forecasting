import React from "react";
import type { NavTab } from "../types/grid";

interface NavigationBarProps {
  activeTab: NavTab;
  onSelect: (tab: NavTab) => void;
}

const TABS: Array<{ id: NavTab; label: string }> = [
  { id: "overview", label: "Overview" },
  { id: "operations", label: "Grid Operations" },
  { id: "feeders", label: "Feeders" },
  { id: "forecasts", label: "Forecasts" },
  { id: "explorer", label: "Demand Lookup" },
  { id: "quality", label: "Data Quality" },
  { id: "models", label: "Models" },
];

export const NavigationBar: React.FC<NavigationBarProps> = ({ activeTab, onSelect }) => {
  return (
    <nav className="flex flex-wrap items-center gap-1 border-b border-[#232830] pb-3">
      {TABS.map((tab) => {
        const active = tab.id === activeTab;
        return (
          <button
            key={tab.id}
            type="button"
            onClick={() => onSelect(tab.id)}
            className={`cursor-pointer border px-3 py-1.5 font-mono-tech text-xs uppercase tracking-wider transition-colors ${
              active
                ? "border-[#c8e64a]/60 bg-[#c8e64a]/10 text-[#c8e64a]"
                : "border-transparent bg-transparent text-[#7f8896] hover:border-[#232830] hover:text-[#eef1f5]"
            }`}
          >
            {tab.label}
          </button>
        );
      })}
    </nav>
  );
};
