import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { EvidenceItem, StageResult, SubmitResponse } from "@/lib/api";

// Backend stage name -> label shown to the user (the names of the claim-processing steps).
const STAGE_LABEL: Record<string, string> = {
  intake: "Input validation",
  form_agent: "Form extraction",
  image_agent: "Image analysis",
  document_agent: "Document analysis",
  contract_reasoner: "Policy retrieval",
  consistency_auditor: "Consistency checking",
  fraud_aggregator: "Fraud analysis",
  arbiter: "Final arbitration",
  citation_validator: "Citation validation",
};

const DECISION_LABEL = { covered: "Covered", not_covered: "Not covered", undetermined: "Undetermined" } as const;
const ROUTE_LABEL = { automatic: "Automatic", human_review: "Human review", fraud_review: "Fraud review" } as const;

type Row = { key: string; label: string; status: string; message: string; duration_ms: number | null; error_state?: string | null };

// The EvidenceStore is built by the pipeline without a stage of its own, so it is shown as a derived row
// placed before policy retrieval, where the store is complete for the claim's own documents.
function buildRows(stages: StageResult[], evidence: EvidenceItem[]): Row[] {
  const rows: Row[] = stages.map((s, i) => ({
    key: `${s.stage}-${i}`,
    label: STAGE_LABEL[s.stage] ?? s.stage,
    status: s.status,
    message: s.message,
    duration_ms: s.duration_ms,
    error_state: s.error_state,
  }));
  const store: Row = {
    key: "evidencestore",
    label: "EvidenceStore creation",
    status: "ok",
    message: `${evidence.length} evidence item(s) in the store`,
    duration_ms: null,
  };
  const at = rows.findIndex((r) => r.key.startsWith("contract_reasoner"));
  const insertAt = at >= 0 ? at : rows.length;
  rows.splice(insertAt, 0, store);
  return rows;
}

function StatusBadge({ status }: { status: string }) {
  if (status === "ok") return <Badge variant="secondary">ok</Badge>;
  return (
    <Badge variant="outline" className="border-black font-semibold text-black">
      {status}
    </Badge>
  );
}

function formatMs(ms: number | null) {
  if (ms === null) return "";
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)} s` : `${ms.toFixed(0)} ms`;
}

export function PipelineResult({ result }: { result: SubmitResponse }) {
  const d = result.decision;
  const rows = buildRows(result.stages, result.evidence);

  return (
    <div className="flex flex-col gap-6">
      <Card>
        <CardHeader>
          <CardTitle>Decision</CardTitle>
          <CardDescription>
            Claim {result.claim_id} · processed in {formatMs(result.total_ms)}
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="default">{DECISION_LABEL[d.decision]}</Badge>
            <Badge variant="outline">{ROUTE_LABEL[d.route]}</Badge>
            <Badge variant="outline">
              Fraud score {d.fraud_score.toFixed(2)} ({d.fraud_risk})
            </Badge>
            {d.error_states.map((s) => (
              <Badge key={s} variant="outline" className="border-black text-black">
                {s}
              </Badge>
            ))}
          </div>
          <dl className="grid grid-cols-2 gap-2 text-sm">
            <dt className="text-neutral-500">Eligible amount</dt>
            <dd className="text-neutral-900">
              {d.eligible_amount_eur === null ? "-" : `${d.eligible_amount_eur} EUR`}
            </dd>
            <dt className="text-neutral-500">Confidence</dt>
            <dd className="text-neutral-900">{d.confidence.toFixed(2)}</dd>
            <dt className="text-neutral-500">Citations</dt>
            <dd className="flex flex-wrap gap-1">
              {d.citations.map((c) => (
                <Badge key={c} variant="outline" className="font-mono text-xs">
                  {c}
                </Badge>
              ))}
            </dd>
          </dl>
          <p className="text-sm text-neutral-800">{d.explanation}</p>
          {d.fraud_signals.length > 0 && (
            <ul className="list-disc pl-5 text-sm text-neutral-700">
              {d.fraud_signals.map((s) => (
                <li key={s}>{s}</li>
              ))}
            </ul>
          )}
          <p className="text-xs text-neutral-500">
            A fraud score is a review priority, not proof of fraud. Synthetic data only.
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Processing steps</CardTitle>
          <CardDescription>What the pipeline did, in order.</CardDescription>
        </CardHeader>
        <CardContent>
          <ol className="flex flex-col divide-y divide-neutral-200">
            {rows.map((row) => (
              <li key={row.key} className="flex items-start justify-between gap-3 py-2">
                <div className="flex flex-col">
                  <span className="text-sm font-medium text-neutral-900">{row.label}</span>
                  <span className="text-xs text-neutral-500">{row.message}</span>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  <span className="text-xs text-neutral-500">{formatMs(row.duration_ms)}</span>
                  <StatusBadge status={row.status} />
                </div>
              </li>
            ))}
          </ol>
          <p className="mt-3 text-xs text-neutral-500">
            Citation check: {result.validation.valid ? "valid" : "rejected"} · Consistency: {result.consistency.status}
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Evidence ({result.evidence.length})</CardTitle>
          <CardDescription>Every statement in the decision points to one of these items.</CardDescription>
        </CardHeader>
        <CardContent>
          <details>
            <summary className="cursor-pointer text-sm text-neutral-700">Show evidence items</summary>
            <ul className="mt-3 flex flex-col gap-3">
              {result.evidence.map((e) => (
                <li key={e.evidence_id} className="flex flex-col gap-1 rounded-md border border-neutral-200 p-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant="outline" className="font-mono text-xs">
                      {e.evidence_id}
                    </Badge>
                    <Badge variant="secondary">{e.source_type}</Badge>
                    <span className="text-xs text-neutral-500">
                      {e.method} · confidence {e.confidence.toFixed(2)}
                    </span>
                  </div>
                  <p className="text-sm text-neutral-800">{e.claim}</p>
                </li>
              ))}
            </ul>
          </details>
        </CardContent>
      </Card>
    </div>
  );
}
