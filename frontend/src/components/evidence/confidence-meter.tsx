import { cn } from "cn";

import { confidenceLevel } from "@/lib/evidence";

const BAR = { high: "bg-emerald-500", medium: "bg-amber-500", low: "bg-red-500" } as const;

export function ConfidenceMeter({ value }: { value: number }) {
  const level = confidenceLevel(value);
  const pct = Math.round(value * 100);
  return (
    <div className="flex items-center gap-2" title={`Extraction confidence: ${pct}% (${level})`}>
      <div className="h-1.5 w-16 overflow-hidden rounded-full bg-muted" aria-hidden>
        <div className={cn("h-full rounded-full", BAR[level])} style={{ width: `${pct}%` }} />
      </div>
      <span className="text-xs tabular-nums text-muted-foreground">{pct}%</span>
    </div>
  );
}
