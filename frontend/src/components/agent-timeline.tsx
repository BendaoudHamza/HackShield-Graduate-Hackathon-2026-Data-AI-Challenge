"use client";

import clsx from "clsx";
import type { AgentEvent, AgentEventType, AgentResult } from "@/lib/api/client";
import { Tone, ms } from "./ui";

export const EVENT_LABEL: Record<AgentEventType, string> = {
  pending: "en attente",
  started: "démarré",
  retrying: "nouvelle tentative",
  completed: "terminé",
  failed: "échec",
  skipped: "ignoré",
};
export const EVENT_TONE: Record<AgentEventType, "covered" | "alert" | "excluded" | "neutral" | "evidence"> = {
  pending: "neutral",
  started: "evidence",
  retrying: "alert",
  completed: "covered",
  failed: "excluded",
  skipped: "neutral",
};
export const RESULT_LABEL: Record<AgentResult["status"], string> = {
  success: "succès",
  partial: "partiel",
  failure: "échec",
  skipped: "ignoré",
};
export const RESULT_TONE: Record<AgentResult["status"], "covered" | "alert" | "excluded" | "neutral"> = {
  success: "covered",
  partial: "alert",
  failure: "excluded",
  skipped: "neutral",
};

const time = new Intl.DateTimeFormat("fr-FR", { timeStyle: "medium" });
const stamp = (t?: string | null) => (t ? new Date(t).getTime() : NaN);

export interface AgentLane {
  agent: string;
  events: AgentEvent[];
  last: AgentEvent;
  /** latency reported by the event, else measured between the first and last event */
  durationMs: number | null;
  evidenceIds: string[];
}

export interface RunSummary {
  runId: string;
  startedAt: number;
  lanes: AgentLane[];
  running: boolean;
}

/** Groups events by run (latest first), then by agent in order of first appearance. */
export function summarizeRuns(events: AgentEvent[]): RunSummary[] {
  const runs = new Map<string, AgentEvent[]>();
  for (const e of events) (runs.get(e.run_id) ?? runs.set(e.run_id, []).get(e.run_id)!).push(e);
  return [...runs.entries()]
    .map(([runId, list]) => {
      const sorted = [...list].sort((a, b) => stamp(a.timestamp) - stamp(b.timestamp));
      const lanes = new Map<string, AgentEvent[]>();
      for (const e of sorted) (lanes.get(e.agent_name) ?? lanes.set(e.agent_name, []).get(e.agent_name)!).push(e);
      const laneList: AgentLane[] = [...lanes.entries()].map(([agent, evs]) => {
        const last = evs[evs.length - 1];
        const span = stamp(last.timestamp) - stamp(evs[0].timestamp);
        return {
          agent,
          events: evs,
          last,
          durationMs: last.latency_ms ?? (Number.isFinite(span) && evs.length > 1 ? span : null),
          evidenceIds: [...new Set(evs.flatMap((e) => e.evidence_ids ?? []))],
        };
      });
      return {
        runId,
        startedAt: stamp(sorted[0]?.timestamp),
        lanes: laneList,
        running: laneList.some((l) => ["pending", "started", "retrying"].includes(l.last.event_type)),
      };
    })
    .sort((a, b) => (b.startedAt || 0) - (a.startedAt || 0));
}

export function AgentTimeline({ events, results }: { events: AgentEvent[]; results?: AgentResult[] }) {
  const runs = summarizeRuns(events);
  if (!runs.length) return <p className="text-sm text-ink-soft">Aucun événement enregistré.</p>;
  const byAgent = new Map((results ?? []).map((r) => [r.agent_name, r]));
  return (
    <div className="space-y-5">
      {runs.map((run, i) => (
        <section key={run.runId} aria-label={`Exécution ${run.runId}`}>
          <div className="mb-2 flex flex-wrap items-center gap-2 text-xs text-ink-faint">
            <span className="font-mono [overflow-wrap:anywhere]">{run.runId}</span>
            {i === 0 && <Tone tone="evidence">dernière exécution</Tone>}
            {run.running && <Tone tone="alert">en cours</Tone>}
          </div>
          <ol className="space-y-2">
            {run.lanes.map((lane) => {
              const result = i === 0 ? byAgent.get(lane.agent) : undefined;
              return (
                <li key={lane.agent} className="rounded-md border border-line px-3 py-2">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <span className="font-medium text-ink">{lane.agent}</span>
                    <Tone tone={EVENT_TONE[lane.last.event_type]}>{EVENT_LABEL[lane.last.event_type]}</Tone>
                    {result && <Tone tone={RESULT_TONE[result.status]}>résultat : {RESULT_LABEL[result.status]}</Tone>}
                    {lane.durationMs != null && <span className="text-xs text-ink-faint">{ms(lane.durationMs)}</span>}
                    {lane.last.attempt > 1 && <span className="text-xs text-ink-faint">tentative {lane.last.attempt}</span>}
                    {lane.last.error_code && <span className="text-xs text-excluded">{lane.last.error_code}</span>}
                  </div>
                  <ol className="mt-1.5 flex flex-wrap items-center gap-1 text-[0.7rem] text-ink-faint" aria-label={`Événements de ${lane.agent}`}>
                    {lane.events.map((e, j) => (
                      <li key={e.event_id} className="flex items-center gap-1">
                        {j > 0 && <span aria-hidden>→</span>}
                        <span className={clsx(e.event_type === "failed" && "text-excluded", e.event_type === "completed" && "text-covered")}>
                          {EVENT_LABEL[e.event_type]}
                        </span>
                        {e.timestamp && <span className="tabular-nums">{time.format(new Date(e.timestamp))}</span>}
                      </li>
                    ))}
                  </ol>
                  {(lane.evidenceIds.length > 0 || result) && (
                    <p className="mt-1 text-xs text-ink-soft">
                      {lane.evidenceIds.length > 0 && `${lane.evidenceIds.length} preuve${lane.evidenceIds.length > 1 ? "s" : ""} produite${lane.evidenceIds.length > 1 ? "s" : ""}`}
                      {result?.metrics.model && ` · modèle ${result.metrics.model}`}
                      {result?.metrics.prompt_tokens != null &&
                        ` · ${(result.metrics.prompt_tokens + (result.metrics.completion_tokens ?? 0)).toLocaleString("fr-FR")} jetons`}
                      {result && ` · coût ${result.metrics.estimated_cost_usd == null ? "non calculé" : `${result.metrics.estimated_cost_usd.toFixed(4)} $`}`}
                    </p>
                  )}
                </li>
              );
            })}
          </ol>
        </section>
      ))}
    </div>
  );
}
