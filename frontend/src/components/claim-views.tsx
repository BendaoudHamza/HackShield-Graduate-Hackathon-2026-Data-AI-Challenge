"use client";

import type { DecisionResult, Evidence, EvidenceStore } from "@/lib/api/client";
import { EvidenceChip, KeyValue, Tone, pct } from "./ui";
import { FrText } from "./fr-text";

const SOURCE_LABEL: Record<string, string> = {
  form: "Formulaire",
  image: "Images",
  pdf: "Documents",
  audio: "Déclaration vocale",
  contract: "Contrat",
};

export const DECISION = {
  covered: { label: "Couvert", tone: "covered" },
  not_covered: { label: "Non couvert", tone: "excluded" },
  undetermined: { label: "Non déterminé", tone: "alert" },
} as const;
export const ROUTE = {
  automatic: "Décision automatique",
  human_review: "Revue humaine",
  fraud_review: "Revue fraude",
} as const;

export function evidenceAnchor(id: string) {
  return `#${id}`;
}

export function EvidenceList({ store }: { store: EvidenceStore }) {
  const groups = Object.entries(
    (store.evidences ?? []).reduce<Record<string, Evidence[]>>((acc, e) => {
      (acc[e.source_type] ??= []).push(e);
      return acc;
    }, {}),
  );
  if (!groups.length) return <p className="text-sm text-ink-soft">L&apos;EvidenceStore ne contient encore aucune preuve.</p>;
  return (
    <div className="space-y-6">
      {groups.map(([source, evs]) => (
        <section key={source}>
          <h3 className="mb-2 text-sm font-semibold text-ink">{SOURCE_LABEL[source] ?? source}</h3>
          <ul className="divide-y divide-line rounded-md border border-line">
            {evs.map((e) => (
              <li key={e.evidence_id} id={e.evidence_id} className="scroll-mt-6 px-4 py-3 target:bg-evidence-tint">
                <div className="flex flex-wrap items-center gap-2">
                  <EvidenceChip id={e.evidence_id} />
                  <span className="text-xs text-ink-faint">confiance {pct(e.confidence)}</span>
                </div>
                <p className="mt-1 text-sm text-ink">
                  <FrText text={e.claim} quote={e.source_type === "contract"} />
                </p>
                {e.source_ref && <p className="mt-0.5 font-mono text-xs text-ink-faint">{e.source_ref}</p>}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

export function DecisionView({ decision, evidenceIds }: { decision: DecisionResult; evidenceIds: Set<string> }) {
  const d = DECISION[decision.decision];
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        <Tone tone={d.tone}>{d.label}</Tone>
        <span className="text-sm text-ink-soft">{ROUTE[decision.route]}</span>
        {decision.needs_human_review && <Tone tone="alert">Revue humaine requise</Tone>}
      </div>
      <p className="text-ink">
        <FrText text={decision.explanation} />
      </p>
      <KeyValue
        items={[
          ["Montant éligible", decision.eligible_amount_eur == null ? "—" : `${decision.eligible_amount_eur.toLocaleString("fr-FR")} EUR`],
          ["Confiance", pct(decision.confidence)],
          [
            "Indicateur de risque",
            decision.fraud_score == null ? (
              "—"
            ) : (
              <span key="f">
                {pct(decision.fraud_score)}{" "}
                <span className="text-xs text-ink-faint">— indicateur de revue, jamais une preuve de fraude</span>
              </span>
            ),
          ],
        ]}
      />
      <div>
        <p className="mb-2 text-sm text-ink-faint">Éléments cités</p>
        <div className="flex flex-wrap gap-1.5">
          {decision.citations.map((c) =>
            c.startsWith("ev-") ? (
              evidenceIds.has(c) ? (
                <EvidenceChip key={c} id={c} href={evidenceAnchor(c)} />
              ) : (
                <span key={c} className="rounded border border-excluded/40 bg-excluded-tint px-1.5 py-0.5 font-mono text-xs text-excluded" title="Cette preuve n'existe pas dans l'EvidenceStore">
                  {c} introuvable
                </span>
              )
            ) : (
              <span key={c} className="rounded border border-line-strong px-1.5 py-0.5 font-mono text-xs text-ink-soft">
                {c}
              </span>
            ),
          )}
        </div>
      </div>
      {decision.assertions && decision.assertions.length > 0 && (
        <div>
          <p className="mb-2 text-sm text-ink-faint">Raisonnement, affirmation par affirmation</p>
          <ol className="space-y-2">
            {decision.assertions.map((a) => (
              <li key={a.assertion_id} className="rounded-md border border-line px-3 py-2 text-sm">
                <p className="text-ink">
                  <FrText text={a.text} />
                </p>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {a.evidence_ids?.map((id) => <EvidenceChip key={id} id={id} href={evidenceAnchor(id)} />)}
                  {a.clause_ids?.map((id) => (
                    <span key={id} className="rounded border border-line-strong px-1.5 py-0.5 font-mono text-xs text-ink-soft">
                      {id}
                    </span>
                  ))}
                </div>
              </li>
            ))}
          </ol>
        </div>
      )}
    </div>
  );
}
