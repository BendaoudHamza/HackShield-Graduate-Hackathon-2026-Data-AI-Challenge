import { AlertTriangle, CheckCircle2, HelpCircle } from "lucide-react";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { EvidenceStore } from "@/lib/types";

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
