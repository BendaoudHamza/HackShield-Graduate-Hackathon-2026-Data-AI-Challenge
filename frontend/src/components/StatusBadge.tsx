import React from "react";

type Tone = "emerald" | "amber" | "rose" | "blue" | "slate";

const TONE_CLASSES: Record<Tone, string> = {
  emerald: "bg-emerald-50 text-emerald-700 border-emerald-200",
  amber: "bg-amber-50 text-amber-800 border-amber-200",
  rose: "bg-rose-50 text-rose-700 border-rose-200",
  blue: "bg-blue-50 text-blue-700 border-blue-200",
  slate: "bg-slate-100 text-slate-700 border-slate-200",
};

export function toneForDecision(decision: string): Tone {
  if (decision === "covered") return "emerald";
  if (decision === "not_covered") return "slate";
  return "amber";
}

export function toneForRoute(route: string): Tone {
  if (route === "automatic") return "blue";
  if (route === "fraud_review") return "rose";
  return "amber";
}

export function toneForRisk(risk: string): Tone {
  if (risk === "low") return "emerald";
  if (risk === "high") return "rose";
  return "amber";
}

export function StatusBadge({
  label,
  tone = "slate",
}: {
  label: string;
  tone?: Tone;
}) {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold ${TONE_CLASSES[tone]}`}
    >
      {label}
    </span>
  );
}
