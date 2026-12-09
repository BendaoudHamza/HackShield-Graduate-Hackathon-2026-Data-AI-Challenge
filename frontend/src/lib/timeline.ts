// Processing timeline (GET /api/v1/claims/{id}/events, docs/PHASE4.md). Pure helpers:
// an incremental Server-Sent Events parser and the timeline summary. Unit-tested.

export interface AgentReceipt {
  asset_id?: string;
  filename?: string;
  source_type?: string;
  status?: string; // success | partial | failed | skipped
  attempts?: number;
  duration_ms?: number;
  errors?: string[];
}

export interface ProcessingEvent {
  id: number;
  stage: string;
  status: string; // queued | running | completed | failed
  progress: number;
  at?: string;
  duration_ms?: number;
  agent?: AgentReceipt;
  count?: number;
  mode?: string;
  error?: string;
  [key: string]: unknown;
}

export const STAGES: { stage: string; label: string }[] = [
  { stage: "queued", label: "Queued" },
  { stage: "attachment_validation", label: "Attachments validated" },
  { stage: "classified", label: "Attachments classified" },
  { stage: "extraction", label: "Evidence extracted" },
  { stage: "evidence_validated", label: "Evidence validated" },
  { stage: "policy_assessed", label: "Policy coverage assessed" },
  { stage: "risk_assessed", label: "Risk indicators assessed" },
  { stage: "support_audited", label: "Citations audited" },
  { stage: "arbitrated", label: "Decision arbitrated" },
  { stage: "completed", label: "Completed" },
];

const QUEUED = new Set(["queued", "retry_queued", "reprocess_queued"]);

// Parses "id:/event:/data:" blocks from a text stream that may arrive in arbitrary chunks.
export class SseParser {
  private buffer = "";

  push(chunk: string): ProcessingEvent[] {
    this.buffer += chunk.replace(/\r\n?/g, "\n");
    const out: ProcessingEvent[] = [];
    let end: number;
    while ((end = this.buffer.indexOf("\n\n")) !== -1) {
      const block = this.buffer.slice(0, end);
      this.buffer = this.buffer.slice(end + 2);
      const data = block
        .split("\n")
        .filter((line) => line.startsWith("data:"))
        .map((line) => line.slice(5).replace(/^ /, ""))
        .join("\n");
      if (!data) continue; // comments such as ": heartbeat"
      try {
        const ev = JSON.parse(data);
        if (ev && typeof ev.id === "number" && typeof ev.stage === "string") out.push(ev as ProcessingEvent);
      } catch {
        // A malformed block is ignored; the next reconnect resumes from the last good id.
      }
    }
    return out;
  }
}

// Appends events in id order without duplicates (a reconnect can resend the tail).
export function merge(events: ProcessingEvent[], incoming: ProcessingEvent[]): ProcessingEvent[] {
  const byId = new Map(events.map((e) => [e.id, e]));
  for (const e of incoming) byId.set(e.id, e);
  return [...byId.values()].sort((a, b) => a.id - b.id);
}

export type StageState = "done" | "active" | "pending" | "failed";

export interface TimelineSummary {
  progress: number;
  state: "waiting" | "running" | "completed" | "failed";
  error: string | null;
  lastId: number;
  stages: { stage: string; label: string; state: StageState; duration_ms: number | null; detail: string | null }[];
  agents: AgentReceipt[];
  runs: number; // processing runs in this job (retries and reprocessing add one)
}

export function summarize(events: ProcessingEvent[]): TimelineSummary {
  // A job can be queued again (retry or new evidence); show the latest run.
  let start = 0;
  events.forEach((e, i) => {
    if (QUEUED.has(e.stage)) start = i;
  });
  const run = events.slice(start);
  const last = run.at(-1);
  const failed = last?.stage === "error" || last?.status === "failed";
  const completed = last?.stage === "completed";
  const seen = new Map<string, ProcessingEvent>();
  for (const e of run) seen.set(QUEUED.has(e.stage) ? "queued" : e.stage, e);
  const reached = STAGES.reduce((max, s, i) => (seen.has(s.stage) ? i : max), -1);

  const stages = STAGES.map((s, i) => {
    const e = seen.get(s.stage);
    let state: StageState = "pending";
    if (completed || i < reached) state = "done";
    else if (i === reached) state = failed ? "done" : "active";
    if (failed && i === reached + 1) state = "failed";
    let detail: string | null = null;
    if (s.stage === "classified" && typeof e?.count === "number") detail = `${e.count} attachments`;
    if (s.stage === "policy_assessed" && e?.mode) detail = `${e.mode} retrieval`;
    if (s.stage === "queued" && e && e.stage !== "queued") detail = e.stage === "reprocess_queued" ? "new evidence" : "retry";
    return { ...s, state, duration_ms: s.stage === "extraction" ? null : (e?.duration_ms ?? null), detail };
  });

  return {
    progress: completed ? 100 : Math.max(0, Math.min(100, last?.progress ?? 0)),
    state: !last ? "waiting" : completed ? "completed" : failed ? "failed" : "running",
    error: failed ? (typeof last?.error === "string" ? last.error : "processing_failed") : null,
    lastId: events.at(-1)?.id ?? 0,
    stages,
    agents: run.filter((e) => e.stage === "extraction" && e.agent).map((e) => e.agent as AgentReceipt),
    runs: events.filter((e) => QUEUED.has(e.stage)).length,
  };
}
