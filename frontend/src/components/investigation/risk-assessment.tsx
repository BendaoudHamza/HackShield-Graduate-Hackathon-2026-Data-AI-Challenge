import { History, ListChecks } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { FraudAssessment } from "@/lib/types";

const BAND = {
  low: "bg-emerald-100 text-emerald-800 dark:bg-emerald-500/20 dark:text-emerald-300",
  elevated: "bg-amber-100 text-amber-800 dark:bg-amber-500/20 dark:text-amber-300",
  high: "bg-red-100 text-red-800 dark:bg-red-500/20 dark:text-red-300",
} as const;

// Renders GET /fraud as docs/PHASE3.md asks: null score = "Unassessed",
// partial status shown, and each indicator's recommended action.
export function RiskAssessment({ assessment }: { assessment: FraudAssessment }) {
  const { score, band } = assessment;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Risk indicators</CardTitle>
        <CardDescription>
          Ranks what to reconcile first. An indicator is not proof of fraud, and the score is not a payment decision.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex flex-wrap items-baseline gap-3">
          <span className="text-3xl font-semibold tabular-nums">{score === null ? "Unassessed" : score.toFixed(2)}</span>
          {band && <span className={`rounded px-2 py-0.5 text-xs font-medium ${BAND[band]}`}>{band}</span>}
          {assessment.assessment_status !== "assessed" && (
            <Badge variant="outline">status: {assessment.assessment_status}</Badge>
          )}
        </div>
        {assessment.thresholds && (
          <p className="text-xs text-muted-foreground">
            Elevated from {assessment.thresholds.elevated}, high from {assessment.thresholds.high}
            {assessment.rule_version && <> · rules {assessment.rule_version}</>}. Weights are investigator priorities, not
            calibrated probabilities.
          </p>
        )}

        {assessment.signal_details.length === 0 ? (
          <p className="text-sm text-muted-foreground">No indicators recorded.</p>
        ) : (
          <ul className="space-y-3">
            {assessment.signal_details.map((s) => (
              <li key={s.signal_id} className="space-y-2 rounded-md border p-3 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant={s.severity === "high" ? "destructive" : "secondary"}>{s.severity}</Badge>
                  <span className="font-medium">{s.type.replaceAll("_", " ")}</span>
                  {s.group && <span className="text-xs text-muted-foreground">· {s.group}</span>}
                  <span className="ml-auto text-xs tabular-nums text-muted-foreground">
                    +{s.score_contribution.toFixed(2)}
                  </span>
                </div>
                <p>{s.description}</p>
                {s.recommended_action && (
                  <p className="flex gap-2 rounded bg-muted/60 p-2 text-xs">
                    <ListChecks className="size-4 shrink-0" aria-hidden />
                    {s.recommended_action}
                  </p>
                )}
                <p className="text-xs text-muted-foreground">
                  Evidence:{" "}
                  {s.evidence_ids.map((id, i) => (
                    <span key={id}>
                      {i > 0 && ", "}
                      <a className="underline" href={`#${id}`}>{id}</a>
                    </span>
                  ))}
                </p>
                {s.historical_evidence && s.historical_evidence.length > 0 && (
                  <p className="flex gap-1 text-xs text-muted-foreground">
                    <History className="size-3.5 shrink-0" aria-hidden />
                    Earlier claim{" "}
                    {[...new Set(s.historical_evidence.map((h) => h.claim_id))].map((cid) => (
                      <a key={cid} className="font-mono underline" href={`/claims/${encodeURIComponent(cid)}`}>
                        {cid}
                      </a>
                    ))}
                  </p>
                )}
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
