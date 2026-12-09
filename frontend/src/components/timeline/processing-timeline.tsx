"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, Circle, Loader2, MinusCircle, XCircle } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { SseParser, merge, summarize, type ProcessingEvent, type StageState } from "@/lib/timeline";

const ICONS: Record<StageState, React.ReactNode> = {
  done: <CheckCircle2 className="size-4 text-emerald-600" aria-label="Done" />,
  active: <Loader2 className="size-4 animate-spin text-primary" aria-label="In progress" />,
  pending: <Circle className="size-4 text-muted-foreground/50" aria-label="Pending" />,
  failed: <XCircle className="size-4 text-destructive" aria-label="Failed" />,
};

// Receipt status icons: partial and skipped are finished states, never a spinner.
const RECEIPT_ICONS: Record<string, React.ReactNode> = {
  success: ICONS.done,
  failed: ICONS.failed,
  partial: <AlertTriangle className="size-4 text-amber-600" aria-label="Partial" />,
  skipped: <MinusCircle className="size-4 text-muted-foreground" aria-label="Skipped" />,
};

const ERRORS: Record<string, string> = {
  job_missing: "No processing job exists for this claim yet.",
  forbidden: "Access denied: the frontend server's credential does not cover this claim.",
  unavailable: "The processing stream is unavailable. Retrying…",
  validation_failed: "Processing stopped: an attachment or extracted value failed validation.",
  processing_failed: "Processing failed. The previous decision, if any, is still in effect.",
};

const ms = (v: number | null | undefined) => (v === null || v === undefined ? null : v >= 1000 ? `${(v / 1000).toFixed(2)} s` : `${Math.round(v)} ms`);

export function ProcessingTimeline({ claimId, recorded }: { claimId: string; recorded: ProcessingEvent[] | null }) {
  const router = useRouter();
  const [events, setEvents] = useState<ProcessingEvent[]>(recorded ?? []);
  const [problem, setProblem] = useState<string | null>(null);
  const lastId = useRef(0);
  const summary = useMemo(() => summarize(events), [events]);

  useEffect(() => {
    if (recorded) return; // mock mode: a finished, recorded timeline
    const abort = new AbortController();
    const openedAt = Date.now();
    let refreshed = false;

    async function follow() {
      for (let attempt = 0; attempt < 30 && !abort.signal.aborted; attempt++) {
        let res: Response;
        try {
          res = await fetch(`/api/claims/${encodeURIComponent(claimId)}/events`, {
            headers: { "Last-Event-ID": String(lastId.current) },
            signal: abort.signal,
            cache: "no-store",
          });
        } catch {
          if (abort.signal.aborted) return;
          setProblem("unavailable");
          await new Promise((r) => setTimeout(r, 2000));
          continue;
        }
        if (!res.ok || !res.body) {
          const detail = (await res.json().catch(() => ({})))?.detail;
          setProblem(typeof detail === "string" ? detail : "unavailable");
          if (res.status === 404 || res.status === 403 || res.status === 400) return; // not transient
          await new Promise((r) => setTimeout(r, 2000));
          continue;
        }
        setProblem(null);
        const parser = new SseParser();
        const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
        try {
          for (;;) {
            const { value, done } = await reader.read();
            if (done) break;
            const incoming = parser.push(value);
            if (incoming.length === 0) continue;
            lastId.current = Math.max(lastId.current, ...incoming.map((e) => e.id));
            setEvents((prev) => merge(prev, incoming));
            const end = incoming.at(-1)!;
            if (end.stage === "completed" || end.stage === "error") {
              refreshed = true;
              // Reload the other tabs only when the run ended while this page was open.
              const endedAt = end.at ? Date.parse(end.at) : NaN;
              if (!(endedAt < openedAt - 5000)) router.refresh();
            }
          }
        } catch {
          if (abort.signal.aborted) return;
        }
        // The backend closes the stream when the job is completed or failed.
        if (refreshed) return;
        await new Promise((r) => setTimeout(r, 1000));
      }
    }
    follow();
    return () => abort.abort();
  }, [claimId, recorded, router]);

  const badge =
    summary.state === "completed" ? (
      <Badge variant="outline">Completed</Badge>
    ) : summary.state === "failed" ? (
      <Badge variant="destructive">Failed</Badge>
    ) : summary.state === "running" ? (
      <Badge>Processing</Badge>
    ) : (
      <Badge variant="secondary">Waiting</Badge>
    );

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_1fr]">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">Processing {badge}</CardTitle>
          <CardDescription>
            {recorded
              ? "Recorded Phase 4 run (mock mode)."
              : "Live from the processing worker. Other tabs refresh when the run ends."}
            {summary.runs > 1 && ` Showing run ${summary.runs} of this job.`}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex items-center gap-3">
            <Progress value={summary.progress} className="flex-1" aria-label="Processing progress" />
            <span className="w-10 text-right text-sm tabular-nums">{summary.progress}%</span>
          </div>
          {(problem || summary.error) && (
            <p role="alert" className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">
              {ERRORS[summary.error ?? problem!] ?? `Processing problem: ${summary.error ?? problem}`}
            </p>
          )}
          <ol className="space-y-2">
            {summary.stages.map((s) => (
              <li key={s.stage} className="flex items-center gap-3 text-sm">
                {ICONS[s.state]}
                <span className={s.state === "pending" ? "text-muted-foreground" : undefined}>{s.label}</span>
                {s.detail && <span className="text-xs text-muted-foreground">{s.detail}</span>}
                {s.duration_ms !== null && s.duration_ms > 0 && s.state === "done" && (
                  <span className="ml-auto text-xs tabular-nums text-muted-foreground">{ms(s.duration_ms)}</span>
                )}
              </li>
            ))}
          </ol>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Extraction agents</CardTitle>
          <CardDescription>One receipt per attachment. A failed agent never blocks the others.</CardDescription>
        </CardHeader>
        <CardContent>
          {summary.agents.length === 0 ? (
            <p className="text-sm text-muted-foreground">No receipt yet.</p>
          ) : (
            <ul className="space-y-2">
              {summary.agents.map((a, i) => (
                <li key={a.asset_id ?? i} className="space-y-1 rounded-md border px-3 py-2 text-sm">
                  <div className="flex items-center gap-2">
                    {RECEIPT_ICONS[a.status ?? ""] ?? ICONS.pending}
                    <span className="min-w-0 flex-1 truncate font-mono text-xs" title={a.filename}>
                      {a.filename ?? a.asset_id}
                    </span>
                    <Badge variant="outline">{a.source_type}</Badge>
                    <Badge variant={a.status === "failed" ? "destructive" : a.status === "success" ? "outline" : "secondary"}>
                      {a.status}
                    </Badge>
                  </div>
                  <p className="text-xs text-muted-foreground">
                    {ms(a.duration_ms)}
                    {a.attempts && a.attempts > 1 ? ` · ${a.attempts} attempts` : ""}
                    {a.errors && a.errors.length > 0 ? ` · ${a.errors.join(", ")}` : ""}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
