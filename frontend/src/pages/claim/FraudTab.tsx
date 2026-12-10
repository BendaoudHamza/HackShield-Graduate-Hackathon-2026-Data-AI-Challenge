import type { ClaimResult } from "../../api/types";
import { Badge, EvidenceChip, FraudGauge } from "../../components/ui";
import { CONSISTENCY_LABEL } from "../../lib/format";

/** Fraud score and signals, consistency status and contradictions. */
export function FraudTab({ result }: { result: ClaimResult }) {
  const store = result.evidence_store;
  const status = store?.consistency.status;
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <div className="space-y-4">
        <FraudGauge score={store?.fraud.score ?? null} />
        <h3 className="font-semibold">Signaux de fraude</h3>
        {result.fraud_signals.length === 0 && <p className="text-sm text-muted">Aucun signal.</p>}
        <ul className="space-y-2">
          {result.fraud_signals.map((s, i) => (
            <li key={`${s.code}-${i}`}className="rounded-md border border-outline p-3 text-sm">
              <div className="flex items-center justify-between">
                <span className="font-mono text-xs font-semibold">{s.code}</span>
                <span className="font-mono text-xs text-muted">+{s.weight.toFixed(2)}</span>
              </div>
              <p className="mt-1">{s.message}</p>
              <div className="mt-2 flex flex-wrap gap-1">{s.evidence_ids.map((id) => <EvidenceChip key={id} id={id} />)}</div>
            </li>
          ))}
        </ul>
        <p className="text-xs text-muted">Un signal n'est pas une preuve de fraude (clause C-04).</p>
      </div>
      <div className="space-y-4">
        <div className="flex items-center gap-3">
          <h3 className="font-semibold">Cohérence des pièces</h3>
          {status && (
            <Badge tone={status === "consistent" ? "success" : status === "ambiguous" ? "warning" : "danger"}>
              {CONSISTENCY_LABEL[status]}
            </Badge>
          )}
        </div>
        {result.contradictions.length === 0 && <p className="text-sm text-muted">Aucune contradiction entre les pièces.</p>}
        <ul className="space-y-2">
          {result.contradictions.map((c, i) => (
            <li key={`${c.code}-${i}`} className="rounded-md border border-outline p-3 text-sm">
              <div className="flex items-center justify-between">
                <span className="font-mono text-xs font-semibold">{c.code}</span>
                <Badge tone={c.severity === "major" ? "danger" : "warning"}>{c.severity === "major" ? "Majeure" : "Mineure"}</Badge>
              </div>
              <p className="mt-1">{c.message}</p>
              <div className="mt-2 flex flex-wrap gap-1">{c.evidence_ids.map((id) => <EvidenceChip key={id} id={id} />)}</div>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
