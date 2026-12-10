"use client";

/**
 * KPI tile with an icon well, a tone dot and a count-up value.
 * Visual language adapted from 21st.dev "KPI Stat Card" by emiralbayrak038
 * (https://21st.dev/@emiralbayrak038/components/kpi-stat-card).
 * Deliberately WITHOUT its sparkline and delta badge: VeriClaim has no history
 * to plot, and the dashboard never shows invented trends. framer-motion is
 * replaced by a small requestAnimationFrame count-up (skipped on reduced motion).
 */
import clsx from "clsx";
import type { LucideIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";

type Tone = "ink" | "brand" | "covered" | "alert" | "excluded" | "evidence";

const TONE: Record<Tone, { dot: string; value: string; well: string }> = {
  ink: { dot: "bg-ink", value: "text-ink", well: "bg-paper text-ink" },
  brand: { dot: "bg-white", value: "text-white", well: "bg-white/15 text-white" },
  covered: { dot: "bg-covered", value: "text-covered", well: "bg-covered-tint text-covered" },
  alert: { dot: "bg-alert", value: "text-alert", well: "bg-alert-tint text-alert" },
  excluded: { dot: "bg-excluded", value: "text-excluded", well: "bg-excluded-tint text-excluded" },
  evidence: { dot: "bg-evidence", value: "text-evidence", well: "bg-evidence-tint text-evidence" },
};

function useCountUp(target: number | null | undefined, duration = 700) {
  const [anim, setAnim] = useState<number | null>(null);
  const from = useRef(0);
  useEffect(() => {
    if (target == null) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const start = performance.now();
    const origin = from.current;
    let frame = 0;
    const tick = (now: number) => {
      const t = reduce ? 1 : Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - t, 3);
      setAnim(origin + (target - origin) * eased);
      if (t < 1) frame = requestAnimationFrame(tick);
      else from.current = target;
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [target, duration]);
  return target == null ? null : (anim ?? 0);
}

export function KpiTile({
  label,
  value,
  format = (v) => Math.round(v).toLocaleString("fr-FR"),
  hint,
  icon: Icon,
  tone = "ink",
}: {
  label: string;
  value: number | null | undefined;
  format?: (v: number) => string;
  hint?: React.ReactNode;
  icon: LucideIcon;
  tone?: Tone;
}) {
  const shown = useCountUp(value);
  const t = TONE[tone];
  return (
    <div className={clsx("flex min-w-0 flex-col rounded-[16px] p-4", tone === "brand" ? "glass-axa text-white" : "glass")}>
      <div className="flex items-start justify-between gap-3">
        <span className={clsx("flex items-center gap-1.5 text-[0.8rem] font-medium", tone === "brand" ? "text-white/75" : "text-ink-faint")}>
          <span aria-hidden className={clsx("size-1.5 shrink-0 rounded-full", value == null ? "bg-line-strong" : t.dot)} />
          {label}
        </span>
        <span aria-hidden className={clsx("grid size-8 shrink-0 place-items-center rounded-[10px]", value == null && tone !== "brand" ? "bg-paper text-ink-faint" : t.well)}>
          <Icon className="size-4" />
        </span>
      </div>
      <p
        className={clsx(
          "mt-2 text-[1.75rem] font-semibold leading-none tracking-[-0.01em] tabular-nums",
          value == null ? (tone === "brand" ? "text-white/45" : "text-line-strong") : t.value,
        )}
      >
        <span aria-hidden>{shown == null ? "—" : format(shown)}</span>
        <span className="sr-only">{value == null ? "non disponible" : format(value)}</span>
      </p>
      {hint && <p className={clsx("mt-2 text-xs", tone === "brand" ? "text-white/65" : "text-ink-faint")}>{hint}</p>}
    </div>
  );
}
