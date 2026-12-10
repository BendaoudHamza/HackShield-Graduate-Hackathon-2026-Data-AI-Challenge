"use client";

import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { CheckCircle2, CircleAlert } from "lucide-react";
import Link from "next/link";
import { use } from "react";
import { DECISION, ROUTE } from "@/components/claim-views";
import { ApiNotice, EvidenceChip, KeyValue, Loading, PageHeader, Panel, StateBadge, Tone, pct } from "@/components/ui";
import { api, type ContractClause, type Evidence } from "@/lib/api/client";
import { SIGNAL_LABEL } from "@/lib/evidence-graph";
import { FrText } from "@/components/fr-text";
import { clauseTitleFr, fr } from "@/lib/fr";

const RISK_FR: Record<string, string> = { high: "élevé", medium: "moyen", low: "faible" };
const eur = new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR", maximumFractionDigits: 2 });
const amountOf = (e: Evidence | undefined) => {
  const v = (e?.attributes as Record<string, unknown> | undefined)?.amount_eur;
  return typeof v === "number" ? v : null;
};
const clauseOf = (e: Evidence) => {
  const v = (e.attributes as Record<string, unknown> | undefined)?.clause_id;
  return typeof v === "string" ? v : null;
};

export default function DecisionPage({ params }: { params: Promise<{ claimId: string }> }) {
  const { claimId } = use(params);
  const id = decodeURIComponent(claimId);
  const status = useQuery({ queryKey: ["status", id], queryFn: () => api.status(id) });
  const settled = status.data && !["processing", "created"].includes(status.data.state);
  const decision = useQuery({ queryKey: ["decision", id], queryFn: () => api.decision(id), enabled: !!settled });
  const evidence = useQuery({ queryKey: ["evidence", id], queryFn: () => api.evidence(id), enabled: !!settled });
  const clauses = useQuery({ queryKey: ["clauses", id], queryFn: () => api.clauses(id), enabled: !!settled });
  const fraud = useQuery({ queryKey: ["fraud-assessment", id], queryFn: () => api.fraudAssessment(id), enabled: !!settled, retry: false });

  const d = decision.data;
  const evidences = evidence.data?.evidences ?? [];
  const byId = new Map(evidences.map((e) => [e.evidence_id, e]));
  const clauseById = new Map<string, ContractClause>((clauses.data ?? []).map((c) => [c.clause_id, c]));
  const contractClauseIds = new Set(evidences.map(clauseOf).filter((c): c is string => !!c));

  // citation check: an evidence id must exist in the EvidenceStore, a clause id in the contract evidence or clause list
  const citations = (d?.citations ?? []).map((ref) => {
    const ev = byId.get(ref);
    const isClause = /^C-\d+$/i.test(ref);
    const clause = clauseById.get(ref);
    const found = isClause ? contractClauseIds.has(ref) || !!clause : !!ev;
    return { ref, isClause, found, text: isClause ? clauseTitleFr(clause?.title) || fr(clause?.text) : fr(ev?.claim), sourceRef: isClause ? clause?.source_ref : ev?.source_ref };
  });
  const valid = citations.filter((c) => c.found).length;

  const estimate = evidences.find((e) => e.source_type === "pdf" && amountOf(e) != null);
  const declared = evidences.find((e) => e.source_type === "form" && amountOf(e) != null);
  const estimateCited = !!estimate && (d?.citations ?? []).includes(estimate.evidence_id);
  const gap = d?.eligible_amount_eur != null && amountOf(estimate) != null ? amountOf(estimate)! - d.eligible_amount_eur : null;
  const ready = decision.isSuccess && evidence.isSuccess;

  return (
    <>
      <PageHeader
        title={`Décision détaillée · ${id}`}
        intro="Ce que la décision affirme, sur quoi elle s'appuie, et ce qui a été vérifié. Les textes d'origine du moteur de décision sont affichés tels quels."
        actions={
          <div className="flex flex-wrap items-center gap-3">
            {status.data && <StateBadge state={status.data.state} />}
            <Link href={`/claims/${encodeURIComponent(id)}`} className="text-sm text-evidence underline-offset-2 hover:underline">
              Retour au dossier
            </Link>
          </div>
        }
      />
      {status.isPending && <Loading label="Lecture du dossier" />}
      {status.isError && <ApiNotice error={status.error} what={`le dossier ${id}`} />}
      {status.data && !settled && <Loading label="Analyse en cours : la décision n'est pas encore disponible" />}
      {decision.isError && <ApiNotice error={decision.error} what="la décision" />}
      {evidence.isError && <ApiNotice error={evidence.error} what="les preuves" />}
      {settled && !ready && !decision.isError && !evidence.isError && <Loading />}

      {ready && d && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
          <div className="space-y-6">
            <Panel title="Verdict">
              <div className="flex flex-wrap items-center gap-3">
                <Tone tone={DECISION[d.decision].tone}>{DECISION[d.decision].label}</Tone>
                <span className="text-sm text-ink-soft">{ROUTE[d.route]}</span>
                {d.needs_human_review && <Tone tone="alert">Revue humaine requise</Tone>}
              </div>
              <div className="mt-4">
                <KeyValue
                  items={[
                    ["Montant éligible", d.eligible_amount_eur == null ? "aucun" : eur.format(d.eligible_amount_eur)],
                    ["Confiance", pct(d.confidence)],
                    ["Explication", <FrText key="x" text={d.explanation} />],
                  ]}
                />
              </div>
            </Panel>

            <Panel title="Calcul du montant">
              {d.eligible_amount_eur == null ? (
                <p className="text-sm text-ink-soft">
                  La décision n&apos;attribue pas de montant ({DECISION[d.decision].label.toLowerCase()}, {ROUTE[d.route].toLowerCase()}).
                </p>
              ) : (
                <>
                  <KeyValue
                    items={[
                      ["Montant déclaré", declared ? <AmountWithSource key="d" e={declared} /> : "non trouvé dans les preuves"],
                      ["Montant du devis", estimate ? <AmountWithSource key="e" e={estimate} /> : "non trouvé dans les preuves"],
                      ["Montant éligible (décision)", eur.format(d.eligible_amount_eur)],
                      ["Écart devis − éligible", gap == null ? "non calculable" : eur.format(gap)],
                    ]}
                  />
                  {gap != null && gap > 0 && (d.citations ?? []).some((c) => /franchise|deductible/i.test(clauseById.get(c)?.title ?? "")) && (
                    <p className="mt-3 text-sm text-ink-soft">
                      La décision cite la clause de franchise : l&apos;écart de {eur.format(gap)} correspond à la franchise déduite.
                    </p>
                  )}
                  {estimate && !estimateCited && (
                    <p className="mt-3 flex items-start gap-2 rounded-md border border-alert/30 bg-alert-tint px-3 py-2 text-sm text-alert" role="note">
                      <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
                      Le montant éligible dépend du devis, mais la décision ne cite pas {estimate.evidence_id}.
                    </p>
                  )}
                </>
              )}
            </Panel>

            <Panel title="Raisonnement, affirmation par affirmation">
              {(d.assertions ?? []).length === 0 && <p className="text-sm text-ink-soft">La décision ne détaille aucune affirmation.</p>}
              <ol className="space-y-3">
                {(d.assertions ?? []).map((a) => (
                  <li key={a.assertion_id} className="rounded-md border border-line px-4 py-3">
                    <p className="text-ink">
                      <FrText text={a.text} />
                    </p>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {(a.evidence_ids ?? []).map((e) => (
                        <EvidenceChip key={e} id={e} href={`/claims/${encodeURIComponent(id)}#${e}`} title={fr(byId.get(e)?.claim)} />
                      ))}
                      {(a.clause_ids ?? []).map((c) => (
                        <span key={c} className="rounded-[var(--radius-chip)] border border-line-strong px-1.5 py-0.5 font-mono text-[0.78rem] text-ink" title={fr(clauseById.get(c)?.text)}>
                          {c}
                        </span>
                      ))}
                    </div>
                  </li>
                ))}
              </ol>
            </Panel>
          </div>

          <div className="space-y-6">
            <Panel title="Contrôle des citations" aside={`${valid}/${citations.length} vérifiées`}>
              <ul className="space-y-2 text-sm">
                {citations.map((c) => (
                  <li key={c.ref} className="flex items-start gap-2">
                    {c.found ? (
                      <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-covered" aria-label="citation vérifiée" />
                    ) : (
                      <CircleAlert className="mt-0.5 size-4 shrink-0 text-excluded" aria-label="citation introuvable" />
                    )}
                    <div className="min-w-0">
                      <span className={clsx("font-mono text-xs", c.found ? "text-evidence" : "text-excluded")}>{c.ref}</span>
                      <span className="ml-2 text-xs text-ink-faint">{c.isClause ? "clause" : "preuve"}</span>
                      <p className="text-ink-soft">{c.found ? c.text : "Absente de l'EvidenceStore et des clauses du dossier."}</p>
                      {c.sourceRef && <p className="font-mono text-xs text-ink-faint [overflow-wrap:anywhere]">{c.sourceRef}</p>}
                    </div>
                  </li>
                ))}
              </ul>
            </Panel>

            <Panel title="Clauses du contrat appliquées">
              {clauses.isPending && <Loading />}
              {clauses.isError && <ApiNotice error={clauses.error} what="les clauses" />}
              {clauses.data && clauses.data.length === 0 && <p className="text-sm text-ink-soft">Aucune clause retenue.</p>}
              <ul className="space-y-3">
                {(clauses.data ?? []).map((c) => (
                  <li key={c.clause_id}>
                    <p className="font-medium text-ink">
                      <span className="font-mono text-sm">{c.clause_id}</span> · {clauseTitleFr(c.title)}
                    </p>
                    <blockquote className="mt-1 border-l-2 border-line-strong pl-3 text-sm text-ink-soft">
                      <FrText text={c.text} quote />
                    </blockquote>
                    <p className="mt-0.5 font-mono text-xs text-ink-faint">{c.source_ref}</p>
                  </li>
                ))}
              </ul>
            </Panel>

            <Panel
              title="Indicateur de risque"
              aside={
                <Link href={`/fraud?claim=${encodeURIComponent(id)}`} className="text-evidence underline-offset-2 hover:underline">
                  Détail des signaux
                </Link>
              }
            >
              {fraud.isPending && <Loading />}
              {fraud.isError && <ApiNotice error={fraud.error} what="l'indicateur de risque" />}
              {fraud.data && (
                <>
                  <KeyValue
                    items={[
                      ["Niveau", RISK_FR[fraud.data.risk_level] ?? fraud.data.risk_level],
                      ["Indicateur", pct(fraud.data.score)],
                      [
                        "Signaux",
                        fraud.data.signals?.length
                          ? fraud.data.signals.map((s) => SIGNAL_LABEL[s.code] ?? s.code).join(", ")
                          : "aucun",
                      ],
                    ]}
                  />
                  <p className="mt-3 text-xs text-ink-faint">Indicateur de revue, jamais une preuve de fraude.</p>
                </>
              )}
            </Panel>
          </div>
        </div>
      )}
    </>
  );
}

function AmountWithSource({ e }: { e: Evidence }) {
  return (
    <span className="flex flex-wrap items-center gap-2">
      {eur.format(amountOf(e) ?? 0)}
      <EvidenceChip id={e.evidence_id} title={e.source_ref ?? undefined} />
    </span>
  );
}
