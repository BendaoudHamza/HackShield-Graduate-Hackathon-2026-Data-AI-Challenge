import type { ClaimTrace } from "../../api/types";
import { Kpi } from "../../components/ui";
import { StepList } from "../../components/StepList";
import { formatMs, formatUsd, traceCost, traceDuration, traceTokens } from "../../lib/format";

/** Observability: totals and the ordered steps of the run. */
export function TraceTab({ trace }: { trace: ClaimTrace }) {
  const tokens = traceTokens(trace);
  return (
    <div className="space-y-6">
      <div className="grid gap-4 md:grid-cols-3">
        <Kpi label="Durée totale" value={formatMs(traceDuration(trace))} />
        <Kpi label="Coût total" value={formatUsd(traceCost(trace))} hint="Appels LLM uniquement" />
        <Kpi label="Tokens" value={tokens.toLocaleString("fr-FR")} />
      </div>
      <p className="font-mono text-xs text-muted">trace_id : {trace.trace_id}</p>
      <StepList steps={trace.steps} />
    </div>
  );
}
