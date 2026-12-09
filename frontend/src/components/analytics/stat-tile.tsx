import { AlertTriangle } from "lucide-react";

import { Card, CardContent } from "@/components/ui/card";

export function StatTile({
  label,
  value,
  note,
  tone,
}: {
  label: string;
  value: string;
  note?: string;
  tone?: "warning";
}) {
  return (
    <Card>
      <CardContent className="space-y-1">
        <p className="text-sm text-muted-foreground">{label}</p>
        <p className="text-3xl font-semibold tabular-nums tracking-tight">{value}</p>
        {note && (
          <p className="flex items-center gap-1 text-xs text-muted-foreground">
            {tone === "warning" && <AlertTriangle className="size-3.5 text-amber-600" aria-label="Warning" />}
            {note}
          </p>
        )}
      </CardContent>
    </Card>
  );
}
