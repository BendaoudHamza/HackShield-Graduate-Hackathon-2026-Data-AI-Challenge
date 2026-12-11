import type { ReactNode } from "react";

interface MetricCardProps {
  label: string;
  value: string | number;
  helper?: string;
  accent?: "default" | "navy" | "amber" | "crimson";
  icon?: ReactNode;
}

const ACCENT_TOP: Record<NonNullable<MetricCardProps["accent"]>, string> = {
  default: "border-t-slate-300",
  navy: "border-t-[#0F2942]",
  amber: "border-t-amber-500",
  crimson: "border-t-red-600",
};

export function MetricCard({
  label,
  value,
  helper,
  accent = "default",
  icon,
}: MetricCardProps) {
  return (
    <div
      className={`vc-surface border-t-2 ${ACCENT_TOP[accent]} px-4 py-3.5`}
    >
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs font-medium uppercase tracking-wide text-[#64748B]">
          {label}
        </p>
        {icon ? <span className="text-[#64748B]">{icon}</span> : null}
      </div>
      <p className="vc-tabular mt-1.5 text-2xl font-semibold tracking-tight text-[#0F172A]">
        {value}
      </p>
      {helper ? (
        <p className="mt-1 text-xs text-[#64748B]">{helper}</p>
      ) : null}
    </div>
  );
}
