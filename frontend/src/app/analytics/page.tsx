import Link from "next/link";

import { BarList } from "@/components/analytics/bar-list";
import { StatTile } from "@/components/analytics/stat-tile";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import {
  formatMs,
  formatPercent,
  formatUsd,
  labelOf,
  openReviews,
  sumTokens,
  toBars,
  usageCost,
  usageRows,
} from "@/lib/analytics";
import { dataMode, getAnalytics } from "@/lib/api";

const REASONS = {
  invalid: "This is not a valid claim ID.",
  forbidden: "Access denied: this account does not have access to this view.",
  unavailable: "The backend is unavailable. Try again later.",
  not_found: "No analytics for this claim.",
  not_assessed: "Mock mode has one recorded fixture for all four synthetic claims and no per-claim view.",
} as const;

const n = (v: number) => v.toLocaleString("en-GB");

export default async function AnalyticsPage({ searchParams }: { searchParams: Promise<{ claim_id?: string }> }) {
  const { claim_id } = await searchParams;
  const result = await getAnalytics(claim_id);
  const mode = dataMode();

  const header = (
    <section className="staff-heading"><div className="staff-kicker">Performance reporting</div><div className="flex flex-wrap items-end justify-between gap-4">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight">Operations analytics</h1>
        <p className="text-sm text-muted-foreground">
          {result.ok && result.scope
            ? <>Scoped to <span className="font-mono">{result.scope}</span>. </>
            : "All claims in your workspace. "}
          {mode === "mock" && "Recorded synthetic run (fixtures/phase6/analytics.json)."}
        </p>
      </div>
      <form action="/analytics" className="flex gap-2">
        <Input
          name="claim_id"
          defaultValue={claim_id ?? ""}
          placeholder="Claim ID (optional)"
          pattern="[A-Za-z0-9_-]{1,128}"
          aria-label="Scope to claim ID"
          className="w-48"
        />
        <Button type="submit" variant="outline">Apply</Button>
        {claim_id && (
          <Button variant="ghost" render={<Link href="/analytics" />}>
            Clear
          </Button>
        )}
      </form></div>
    </section>
  );

  if (!result.ok) {
    return (
      <div className="space-y-6">
        {header}
        <p className="rounded-md border border-dashed p-6 text-sm text-muted-foreground">
          {REASONS[result.reason]}
          {result.traceId && <span className="mt-2 block font-mono text-xs">Trace ID: {result.traceId}</span>}
        </p>
      </div>
    );
  }

  const a = result.data;
  const rows = usageRows(a.model_usage);
  const tokens = sumTokens(rows);
  const agents = Object.entries(a.agent_stats).sort(([x], [y]) => x.localeCompare(y));
  const routeBars = toBars(a.route_rates);
  const fallbacks = toBars(a.fallback_events, "key");

  return (
    <div className="space-y-6">
      {header}

      <section aria-label="Headline figures" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <StatTile label="Processed claims" value={n(a.processed_claims)} note="Latest automated recommendation per claim" />
        <StatTile
          label="Processing runs"
          value={n(a.completed_runs)}
          note={a.failed_runs > 0 ? `${n(a.failed_runs)} failed` : "No failed runs"}
          tone={a.failed_runs > 0 ? "warning" : undefined}
        />
        <StatTile
          label="Processing time"
          value={formatMs(a.average_processing_ms)}
          note={`Average · p95 ${formatMs(a.p95_processing_ms)}`}
        />
        <StatTile
          label="Open reviews"
          value={n(openReviews(a.review_workload))}
          note={Object.entries(a.review_workload).map(([k, v]) => `${n(v)} ${labelOf(k).toLowerCase()}`).join(" · ") || "Queue empty"}
        />
      </section>

      <section className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Automated decisions</CardTitle>
            <CardDescription>Latest automated recommendation per claim, before human review.</CardDescription>
          </CardHeader>
          <CardContent>
            <BarList bars={toBars(a.decision_distribution)} unit="claim" />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Routing</CardTitle>
            <CardDescription>Share of processed claims sent to each route.</CardDescription>
          </CardHeader>
          <CardContent>
            <BarList bars={routeBars} format={(v) => formatPercent(v)} share="value" />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Risk bands</CardTitle>
            <CardDescription>Fraud-risk band of the latest recommendation. A band is a reason for review, not proof of fraud.</CardDescription>
          </CardHeader>
          <CardContent>
            <BarList bars={toBars(a.fraud_risk_distribution)} unit="claim" />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>First completions per day</CardTitle>
            <CardDescription>Claims reaching their first automated decision (database day, UTC).</CardDescription>
          </CardHeader>
          <CardContent>
            <BarList bars={toBars(a.daily_first_completions, "key")} unit="claim" mono />
          </CardContent>
        </Card>
      </section>

      <Card>
        <CardHeader>
          <CardTitle>Extraction agents</CardTitle>
          <CardDescription>Extraction receipts by modality. Partial and skipped receipts are counted separately.</CardDescription>
        </CardHeader>
        <CardContent>
          {agents.length === 0 ? (
            <p className="text-sm text-muted-foreground">No extraction receipts.</p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Modality</TableHead>
                  <TableHead className="text-right">Calls</TableHead>
                  <TableHead className="text-right">Success</TableHead>
                  <TableHead className="text-right">Partial</TableHead>
                  <TableHead className="text-right">Failed</TableHead>
                  <TableHead className="text-right">Skipped</TableHead>
                  <TableHead className="text-right">Success rate</TableHead>
                  <TableHead className="text-right">Avg time</TableHead>
                  <TableHead className="text-right">Retries</TableHead>
                  <TableHead className="text-right">Checkpoint hits</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {agents.map(([modality, s]) => (
                  <TableRow key={modality}>
                    <TableCell className="font-medium">{labelOf(modality)}</TableCell>
                    <TableCell className="text-right tabular-nums">{n(s.calls)}</TableCell>
                    <TableCell className="text-right tabular-nums">{n(s.success)}</TableCell>
                    <TableCell className="text-right tabular-nums">{n(s.partial)}</TableCell>
                    <TableCell className="text-right tabular-nums">{n(s.failed)}</TableCell>
                    <TableCell className="text-right tabular-nums">{n(s.skipped)}</TableCell>
                    <TableCell className="text-right tabular-nums">{formatPercent(s.success_rate)}</TableCell>
                    <TableCell className="text-right tabular-nums">{formatMs(s.calls ? s.total_ms / s.calls : null)}</TableCell>
                    <TableCell className="text-right tabular-nums">{n(s.retries)}</TableCell>
                    <TableCell className="text-right tabular-nums">{n(s.checkpoint_hits)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Model usage</CardTitle>
          <CardDescription>
            Every physical Gemini attempt, by agent or API route. Token counts are what the provider reported;
            cost is an estimate from configured rates. Estimated processing cost:{" "}
            <span className="font-medium text-foreground">{formatUsd(a.estimated_processing_usd)}</span>
            {a.processing_unpriced_calls > 0 && <> ({n(a.processing_unpriced_calls)} unpriced processing calls)</>}.
            Reported tokens: {n(tokens.input)} in, {n(tokens.output)} out.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {rows.length === 0 ? (
            <p className="text-sm text-muted-foreground">No model calls recorded (offline processing).</p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Agent or route</TableHead>
                  <TableHead>Model</TableHead>
                  <TableHead>Operation</TableHead>
                  <TableHead className="text-right">Attempts</TableHead>
                  <TableHead className="text-right" title="Retries · failures · circuit open">Retry · fail · open</TableHead>
                  <TableHead className="text-right">Avg time</TableHead>
                  <TableHead className="text-right">Tokens in / out</TableHead>
                  <TableHead className="text-right">Est. cost</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((r) => (
                  <TableRow key={`${r.scope}|${r.model}|${r.operation}`}>
                    <TableCell className="max-w-56 truncate font-mono text-xs" title={r.scope}>{r.scope}</TableCell>
                    <TableCell className="font-mono text-xs">{r.model}</TableCell>
                    <TableCell>{r.operation}</TableCell>
                    <TableCell className="text-right tabular-nums">
                      {n(r.invocations)}
                      {r.unfinished > 0 && <span className="text-muted-foreground"> ({n(r.unfinished)} unfinished)</span>}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">
                      {n(r.retries)} · {n(r.failures)} · {n(r.circuit_open)}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{formatMs(r.invocations ? r.duration_ms / r.invocations : null)}</TableCell>
                    <TableCell className="text-right tabular-nums">
                      {r.calls_reporting_input_tokens + r.calls_reporting_output_tokens === 0
                        ? "Not reported"
                        : `${n(r.input_tokens_reported)} / ${n(r.output_tokens_reported)}`}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{usageCost(r)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <section className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Fallbacks</CardTitle>
            <CardDescription>Times a deterministic path replaced a semantic or generated one.</CardDescription>
          </CardHeader>
          <CardContent>
            {fallbacks.length === 0 ? (
              <p className="text-sm text-muted-foreground">No fallback recorded.</p>
            ) : (
              <BarList bars={fallbacks} unit="event" />
            )}
          </CardContent>
        </Card>
        <StatTile label="Fraud assessment cache hits" value={n(a.fraud_cache_hits)} note="Worker reused an earlier assessment" />
      </section>

      {result.traceId && <p className="font-mono text-xs text-muted-foreground">Trace ID: {result.traceId}</p>}
    </div>
  );
}
