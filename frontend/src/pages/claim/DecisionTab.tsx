import { useState } from "react";
import type { ClaimResult } from "../../api/types";
import { Badge, ClauseChip, EvidenceChip, Icon } from "../../components/ui";
import { DECISION_LABEL, formatPct, GUARDRAIL_LABEL, ROUTE_LABEL, SOURCE_ICON } from "../../lib/format";

/** Cited statements; hovering an evidence chip shows the fact it points to. */
export function DecisionTab({ result }: { result: ClaimResult }) {
  const [hovered, setHovered] = useState<string | null>(null);
  const decision = result.decision;
  const evidences = result.evidence_store?.evidences ?? [];
  const shown = evidences.find((e) => e.evidence_id === hovered);

  if (!decision) return <p className="text-muted">Aucune décision : le dossier a été rejeté à l'entrée.</p>;
  const rules = result.rule_decision;
  const disagree = rules && (rules.coverage_decision !== decision.coverage_decision || rules.route !== decision.route);

  return (
    <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
      <div className="space-y-4">
        <h3 className="font-semibold">Justification</h3>
        <ol className="space-y-3">
          {decision.statements.map((s, i) => (
            <li key={i} className="rounded-md border border-outline p-4">
              <p>{s.text}</p>
              <div className="mt-2 flex flex-wrap gap-1">
                {s.evidence_ids.map((id) => (
                  <EvidenceChip key={id} id={id} active={hovered === id} onHover={setHovered} />
                ))}
              </div>
            </li>
          ))}
        </ol>
        <div>
          <h3 className="mb-2 font-semibold">Clauses citées</h3>
          <div className="flex flex-wrap gap-2">
            {decision.clause_ids.length ? decision.clause_ids.map((c) => <ClauseChip key={c} id={c} />) : <span className="text-muted">Aucune</span>}
          </div>
        </div>
      </div>

      <aside className="space-y-4">
        <div className="min-h-32 rounded-md border border-primary-container bg-primary-tint p-4">
          <p className="text-xs font-semibold text-primary uppercase">Preuve survolée</p>
          {shown ? (
            <div className="mt-2 text-sm">
              <p className="flex items-center gap-1 font-mono text-xs text-primary">
                <Icon name={SOURCE_ICON[shown.source_type]} className="!text-[16px]" />
                {shown.evidence_id}
              </p>
              <p className="mt-1">{shown.claim}</p>
              <p className="mt-1 text-xs text-muted">
                Confiance {formatPct(shown.confidence)}
                {shown.source_ref ? ` · ${shown.source_ref}` : ""}
              </p>
            </div>
          ) : (
            <p className="mt-2 text-sm text-muted">Survolez une preuve citée pour voir le fait établi.</p>
          )}
        </div>
        <div className="rounded-md border border-outline p-4">
          <p className="text-xs font-semibold text-muted uppercase">Garde-fous appliqués</p>
          {result.guardrails_applied.length ? (
            <ul className="mt-2 space-y-1 text-sm">
              {result.guardrails_applied.map((g) => (
                <li key={g} className="flex gap-2">
                  <Icon name="shield" className="!text-[18px] text-primary" />
                  <span title={g}>{GUARDRAIL_LABEL[g] ?? g}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-2 text-sm text-muted">Aucun : décision de l'arbitre conservée.</p>
          )}
        </div>
        <div className="rounded-md border border-outline p-4 text-sm">
          <p className="text-xs font-semibold text-muted uppercase">Arbitre</p>
          <div className="mt-2 flex items-center gap-2">
            <Badge tone={result.arbiter_method === "llm" ? "info" : "neutral"}>
              {result.arbiter_method === "llm" ? "LLM" : "Règles"}
            </Badge>
            <span>confiance {formatPct(decision.confidence)}</span>
          </div>
          {rules && (
            <p className="mt-2 text-muted">
              Règles : {DECISION_LABEL[rules.coverage_decision]} / {ROUTE_LABEL[rules.route]}
              {disagree ? " (désaccord)" : " (accord)"}
            </p>
          )}
        </div>
      </aside>
    </div>
  );
}
