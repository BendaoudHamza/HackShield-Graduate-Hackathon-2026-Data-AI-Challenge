import { FileText } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { describeLocator, formatValue, parseSourceRef, readObservation } from "@/lib/evidence";
import type { Evidence } from "@/lib/types";

import { ConfidenceMeter } from "./confidence-meter";
import { SourceText } from "./source-text";

export function EvidenceCard({ evidence }: { evidence: Evidence }) {
  const obs = readObservation(evidence);
  const ref = parseSourceRef(evidence.source_ref);
  const where = describeLocator(ref?.locator ?? null);

  return (
    <article className="space-y-3 rounded-lg border bg-card p-4" id={evidence.evidence_id}>
      <header className="flex flex-wrap items-start justify-between gap-2">
        <p className="text-sm font-medium leading-snug">{evidence.claim}</p>
        <ConfidenceMeter value={evidence.confidence} />
      </header>

      {obs.field && (
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
          <dt className="text-muted-foreground">{obs.field}</dt>
          <dd className="break-all font-mono">{formatValue(obs.value)}</dd>
        </dl>
      )}

      {obs.extra.length > 0 && (
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
          {obs.extra.map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="text-muted-foreground">{k}</dt>
              <dd className="break-all font-mono">{formatValue(v)}</dd>
            </div>
          ))}
        </dl>
      )}

      {obs.sourceText && <SourceText text={obs.sourceText} value={obs.value} />}

      <footer className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <code className="rounded bg-muted px-1.5 py-0.5">{evidence.evidence_id}</code>
        {ref ? (
          <span className="inline-flex items-center gap-1">
            <FileText className="size-3" aria-hidden />
            {ref.file}
            {where && <span>· {where}</span>}
          </span>
        ) : (
          <span>No source reference</span>
        )}
        {obs.method && <Badge variant="outline">{obs.method}</Badge>}
      </footer>
    </article>
  );
}
