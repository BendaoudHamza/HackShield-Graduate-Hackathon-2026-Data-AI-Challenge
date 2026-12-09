import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { DecisionVersion } from "@/lib/types";

const LABELS: Record<DecisionVersion["action"], string> = {
  automated: "Automated run",
  approve: "Approve",
  decline: "Decline",
  request_evidence: "Request evidence",
  escalate: "Escalate",
};

export function VersionHistory({ versions }: { versions: DecisionVersion[] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Decision history</CardTitle>
        <CardDescription>Append-only. Earlier versions are never changed.</CardDescription>
      </CardHeader>
      <CardContent>
        <ol className="space-y-3">
          {[...versions].reverse().map((v) => (
            <li key={v.version} className="border-l-2 pl-3 text-sm">
              <p className="font-medium">
                v{v.version} · {LABELS[v.action] ?? v.action}
              </p>
              <p className="text-xs text-muted-foreground">
                {v.actor ?? "system"} · evidence v{v.evidence_version}
                {v.at && <> · {v.at.slice(0, 19).replace("T", " ")} UTC</>}
              </p>
              {v.detail?.justification && <p className="mt-1 text-muted-foreground">{v.detail.justification}</p>}
            </li>
          ))}
        </ol>
      </CardContent>
    </Card>
  );
}
