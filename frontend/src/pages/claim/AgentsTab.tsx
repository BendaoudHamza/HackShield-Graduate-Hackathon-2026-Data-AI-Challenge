import type { ClaimResult, StepStatus } from "../../api/types";
import { Badge, ErrorChip } from "../../components/ui";
import { AGENTS, countEvidences, formatMs } from "../../lib/format";

const STATUS: Record<StepStatus, { tone: "success" | "danger" | "neutral"; label: string }> = {
  ok: { tone: "success", label: "OK" },
  failed: { tone: "danger", label: "Échec" },
  timeout: { tone: "danger", label: "Délai dépassé" },
  skipped: { tone: "neutral", label: "Non exécuté" },
};

/** One card per agent: status, latency and the evidences it produced (from the trace). */
export function AgentsTab({ result }: { result: ClaimResult }) {
  const evidences = result.evidence_store?.evidences ?? [];
  return (
    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-5">
      {AGENTS.map((agent) => {
        const step = result.trace.steps.find((s) => s.name === agent.step);
        const status = step ? STATUS[step.status] : { tone: "neutral" as const, label: "Non atteint" };
        const count = countEvidences(evidences, agent.prefixes);
        return (
          <div key={agent.step} className="rounded-md border border-outline p-4">
            <div className="flex items-center justify-between">
              <span className="font-mono text-sm font-semibold">{agent.name}</span>
              <Badge tone={status.tone}>{status.label}</Badge>
            </div>
            <p className="mt-3 text-sm text-muted tabular-nums">{step ? formatMs(step.latency_ms) : "—"}</p>
            {agent.prefixes.length > 0 && <p className="text-sm">{count} preuve{count > 1 ? "s" : ""}</p>}
            {step?.used_fallback && <p className="mt-1 text-xs text-on-warning-tint">Repli utilisé</p>}
            {step?.error_state && <div className="mt-2"><ErrorChip state={step.error_state} /></div>}
            {step?.message && <p className="mt-2 text-xs text-muted">{step.message}</p>}
          </div>
        );
      })}
    </div>
  );
}
