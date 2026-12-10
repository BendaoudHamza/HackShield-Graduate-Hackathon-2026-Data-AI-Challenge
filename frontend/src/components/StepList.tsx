import type { StepStatus, TraceStep } from "../api/types";
import { formatMs } from "../lib/format";
import { ErrorChip, Icon } from "./ui";

const STATUS_ICON: Record<StepStatus, [string, string]> = {
  ok: ["check_circle", "text-success"],
  failed: ["cancel", "text-axa-red"],
  timeout: ["timer_off", "text-axa-red"],
  skipped: ["do_not_disturb_on", "text-outline-strong"],
};

/** Real step statuses of a trace, in execution order. */
export function StepList({ steps }: { steps: TraceStep[] }) {
  return (
    <ol className="space-y-2 text-sm">
      {steps.map((s, i) => {
        const [icon, color] = STATUS_ICON[s.status];
        return (
          <li key={`${s.name}-${i}`} className="flex items-start gap-2">
            <Icon name={icon} className={color} />
            <div className="min-w-0 flex-1">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-xs">{s.name}</span>
                <span className="text-xs text-muted tabular-nums">{formatMs(s.latency_ms)}</span>
              </div>
              {(s.error_state || s.used_fallback) && (
                <div className="mt-1 flex flex-wrap items-center gap-1 text-xs text-muted">
                  {s.error_state && <ErrorChip state={s.error_state} />}
                  {s.used_fallback && <span>repli utilisé</span>}
                </div>
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
