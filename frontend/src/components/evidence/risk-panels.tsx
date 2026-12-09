import { AlertTriangle, CheckCircle2, HelpCircle } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { EvidenceStore } from "@/lib/types";

export function FraudPanel({ fraud }: { fraud: EvidenceStore["fraud"] }) {
  const details = fraud.signal_details ?? [];
  return (
    <Card>
      <CardHeader>
        <CardTitle>Risk indicators</CardTitle>
        <CardDescription>Reasons for review. An indicator is not proof of fraud.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="flex items-baseline gap-2">
          <span className="text-3xl font-semibold tabular-nums">{fraud.score.toFixed(2)}</span>
          <span className="text-sm text-muted-foreground">risk score (0–1)</span>
        </div>
        {fraud.signals.length === 0 ? (
          <p className="text-sm text-muted-foreground">No indicators recorded.</p>
        ) : (
          <ul className="space-y-2 text-sm">
            {fraud.signals.map((signal) => {
              const d = details.find((x) => x.signal_id === signal);
              return (
                <li key={signal} className="rounded-md border p-2">
                  <div className="flex items-center gap-2">
                    {d && <Badge variant={d.severity === "high" ? "destructive" : "secondary"}>{d.severity}</Badge>}
                    <span>{d?.description ?? signal}</span>
                  </div>
                  {d && (
                    <p className="mt-1 text-xs text-muted-foreground">
                      Cites{" "}
                      {d.evidence_ids.map((id, i) => (
                        <span key={id}>
                          {i > 0 && ", "}
                          <a className="underline" href={`#${id}`}>
                            {id}
                          </a>
                        </span>
                      ))}
                    </p>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

const STATUS = {
  consistent: { icon: CheckCircle2, className: "text-emerald-600", label: "Consistent" },
  ambiguous: { icon: HelpCircle, className: "text-amber-600", label: "Ambiguous" },
  inconsistent: { icon: AlertTriangle, className: "text-red-600", label: "Inconsistent" },
} as const;

export function ConsistencyPanel({ consistency }: { consistency: EvidenceStore["consistency"] }) {
  const s = STATUS[consistency.status];
  return (
    <Card>
      <CardHeader>
        <CardTitle>Consistency</CardTitle>
        <CardDescription>Cross-checks between sources.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-2">
        <p className={`flex items-center gap-2 font-medium ${s.className}`}>
          <s.icon className="size-4" aria-hidden />
          {s.label}
        </p>
        {consistency.issues.length > 0 && (
          <ul className="list-disc space-y-1 pl-5 text-sm">
            {consistency.issues.map((issue) => (
              <li key={issue}>{issue}</li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
