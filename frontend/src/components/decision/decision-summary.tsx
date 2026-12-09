import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { DISPOSITION_LABELS, FIELD_LABELS, ROUTE_LABELS, describeSignals, formatEur } from "@/lib/review";
import type { Evidence, FraudSignalDetail, RequestableField, ReviewState } from "@/lib/types";

const ACTION_LABELS: Record<ReviewState["action"], string> = {
  automated: "Automated recommendation",
  approve: "Approved",
  decline: "Declined",
  request_evidence: "Evidence requested",
  escalate: "Escalated",
};

function percent(value: number | null): string {
  return value === null ? "Not assessed" : `${Math.round(value * 100)}%`;
}

function when(at: string | null): string {
  if (!at) return "time not recorded";
  const d = new Date(at);
  return Number.isNaN(d.getTime()) ? at : d.toLocaleString("en-GB", { timeZone: "UTC" }) + " UTC";
}

function List({ items, empty }: { items: string[]; empty: string }) {
  if (items.length === 0) return <p className="text-sm text-muted-foreground">{empty}</p>;
  return (
    <ul className="list-disc space-y-1 pl-5 text-sm">
      {items.map((item) => (
        <li key={item}>{item}</li>
      ))}
    </ul>
  );
}

export function DecisionSummary({
  review,
  packet,
  signals,
}: {
  review: ReviewState;
  packet: Map<string, Evidence>;
  signals?: FraudSignalDetail[];
}) {
  const d = review.automated_recommendation;
  const human = review.action !== "automated";
  const requested = (review.detail?.requested_fields ?? []) as RequestableField[];

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardDescription>Effective disposition · version {review.version}</CardDescription>
          <CardTitle className="flex flex-wrap items-center gap-2 text-xl">
            {DISPOSITION_LABELS[review.disposition] ?? review.disposition}
            {review.disposition === "covered" && review.eligible_amount_eur !== null && (
              <span className="font-mono text-base font-normal">{formatEur(review.eligible_amount_eur)}</span>
            )}
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          <p>
            <span className="font-medium">{ACTION_LABELS[review.action]}</span>
            {human && <> by {review.actor ?? "a reviewer"}</>}, {when(review.at)}.
          </p>
          {human && review.detail?.justification && (
            <blockquote className="border-l-2 pl-3 text-muted-foreground">{review.detail.justification}</blockquote>
          )}
          {requested.length > 0 && (
            <p>Requested: {requested.map((f) => FIELD_LABELS[f] ?? f).join(", ")}</p>
          )}
          {human && (
            <p className="text-xs text-muted-foreground">
              The automated recommendation below is kept unchanged for comparison.
            </p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Automated recommendation</CardTitle>
          <CardDescription>{d.explanation}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-5">
          <div className="flex flex-wrap gap-2">
            <Badge variant="outline">Decision: {d.decision.replace("_", " ")}</Badge>
            <Badge variant={d.route === "automatic" ? "outline" : "secondary"}>Route: {ROUTE_LABELS[d.route]}</Badge>
            <Badge variant="outline">Confidence: {percent(d.confidence)}</Badge>
            <Badge variant="outline">Evidence completeness: {percent(d.evidence_completeness)}</Badge>
          </div>

          <dl className="grid grid-cols-3 gap-3 text-sm">
            {(
              [
                ["Repair amount", d.financials.repair_amount_eur],
                ["Deductible", d.financials.deductible_eur],
                ["Eligible", d.financials.eligible_amount_eur],
              ] as const
            ).map(([label, value]) => (
              <div key={label} className="rounded-md border p-3">
                <dt className="text-xs text-muted-foreground">{label}</dt>
                <dd className="font-mono">{formatEur(value)}</dd>
              </div>
            ))}
          </dl>

          <section className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1">
              <h3 className="text-sm font-semibold">Applicable clauses</h3>
              <List items={d.applicable_clauses} empty="None cited." />
            </div>
            <div className="space-y-1">
              <h3 className="text-sm font-semibold">Missing documents</h3>
              <List items={d.missing_documents} empty="None." />
            </div>
            <div className="space-y-1">
              <h3 className="text-sm font-semibold">Recommended actions</h3>
              <List items={d.recommended_actions} empty="None." />
            </div>
            <div className="space-y-1">
              <h3 className="text-sm font-semibold">Risk indicators raised</h3>
              <List items={describeSignals(d.fraud_signals, signals)} empty="No risk indicator raised." />
              {d.fraud_signals.length > 0 && (
                <p className="text-xs text-muted-foreground">Indicators call for review; they are not proof of fraud.</p>
              )}
            </div>
          </section>

          <section className="space-y-2">
            <h3 className="text-sm font-semibold">Cited evidence ({d.citations.length})</h3>
            <ul className="space-y-1 text-sm">
              {d.citations.map((id) => {
                const ev = packet.get(id);
                return (
                  <li key={id} className="flex flex-col gap-0.5 rounded-md border px-3 py-2">
                    <span className="break-all font-mono text-xs">{id}</span>
                    {ev ? (
                      <span className="text-muted-foreground">
                        {ev.claim} <span className="text-xs">({ev.source_type}, {Math.round(ev.confidence * 100)}%)</span>
                      </span>
                    ) : (
                      <span className="text-xs text-muted-foreground">Evidence text not loaded for this version.</span>
                    )}
                  </li>
                );
              })}
            </ul>
          </section>
        </CardContent>
      </Card>
    </div>
  );
}
