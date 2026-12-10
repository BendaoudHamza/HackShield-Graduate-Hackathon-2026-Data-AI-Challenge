import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import type { ClaimResult } from "../api/types";
import { Banner, Card, DecisionBadge, ErrorBox, ErrorChip, Icon, Loading, RiskDot, RouteBadge, Tabs } from "../components/ui";
import { formatDate, formatEur, formatPct, INCIDENT_LABEL, numberAttr, stringAttr } from "../lib/format";
import { useAsync } from "../lib/useAsync";
import { AgentsTab } from "./claim/AgentsTab";
import { DecisionTab } from "./claim/DecisionTab";
import { EvidenceTab } from "./claim/EvidenceTab";
import { FraudTab } from "./claim/FraudTab";
import { LetterTab } from "./claim/LetterTab";
import { TraceTab } from "./claim/TraceTab";

type TabId = "decision" | "evidence" | "agents" | "fraud" | "letter" | "trace";

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-muted uppercase">{label}</dt>
      <dd className="mt-1 font-semibold">{children}</dd>
    </div>
  );
}

function Summary({ result }: { result: ClaimResult }) {
  const evidences = result.evidence_store?.evidences ?? [];
  const byId = (id: string) => evidences.find((e) => e.evidence_id === id);
  const estimate = evidences.find((e) => e.evidence_id.startsWith("ev-pdf-") && e.evidence_id.endsWith("-amount"));
  const estimateEur = numberAttr(estimate, "amount_eur");
  const deductible = numberAttr(byId("ev-policy-deductible"), "deductible_eur");
  const policy = stringAttr(byId("ev-policy-coverage"), "policy_id") ?? (byId("ev-policy-not-found") ? "introuvable" : "—");
  const type = stringAttr(byId("ev-form-incident-type"), "incident_type");
  const decision = result.decision;

  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-6">
        <div>
          <p className="text-xs text-muted uppercase">Dossier</p>
          <h1 className="font-mono text-[28px] leading-9 font-semibold text-primary">{result.claim_id}</h1>
          <div className="mt-3 flex flex-wrap gap-2">
            <DecisionBadge decision={decision?.coverage_decision ?? null} />
            {decision && <RouteBadge route={decision.route} />}
            {result.errors.map((e, i) => <ErrorChip key={`${e.state}-${i}`} state={e.state} />)}
          </div>
        </div>
        <div className="text-right">
          <p className="text-xs text-muted uppercase">Montant éligible</p>
          <p className="text-[32px] leading-10 font-semibold text-primary tabular-nums">{formatEur(decision?.eligible_amount_eur)}</p>
          {estimateEur !== null && deductible !== null && decision?.eligible_amount_eur != null && (
            <p className="text-sm text-muted tabular-nums">Devis {formatEur(estimateEur)} − franchise {formatEur(deductible)}</p>
          )}
        </div>
      </div>
      <dl className="mt-6 grid grid-cols-2 gap-6 border-t border-outline pt-6 md:grid-cols-5">
        <Fact label="Sinistre">
          {type ? (INCIDENT_LABEL[type] ?? type) : "—"} · {formatDate(stringAttr(byId("ev-form-incident-date"), "incident_date"))}
        </Fact>
        <Fact label="Police"><span className="font-mono">{policy}</span></Fact>
        <Fact label="Confiance">{decision ? formatPct(decision.confidence) : "—"}</Fact>
        <Fact label="Risque fraude"><RiskDot risk={decision?.fraud_risk ?? null} score={result.evidence_store?.fraud.score ?? null} /></Fact>
        <Fact label="Analysé le">{formatDate(result.trace.started_at, true)}</Fact>
      </dl>
    </Card>
  );
}

function RouteBanner({ result }: { result: ClaimResult }) {
  const decision = result.decision;
  if (!decision) {
    return (
      <Banner tone="danger" icon="block" title="Dossier rejeté à l'entrée">
        {result.errors.map((e) => e.message).join(" · ")}
      </Banner>
    );
  }
  if (decision.route === "fraud_review") {
    return (
      <Banner tone="warning" icon="policy" title="Transmis à la cellule fraude pour vérification">
        Des incohérences demandent une vérification. Un signal n'est pas une preuve de fraude (clause C-04) : aucune
        conclusion n'est tirée sans examen humain.
      </Banner>
    );
  }
  if (decision.route === "human_review") {
    return (
      <Banner tone="info" icon="person" title="Revue par un gestionnaire nécessaire">
        Les éléments disponibles ne suffisent pas à une décision automatique. Voir les garde-fous appliqués.
      </Banner>
    );
  }
  return null;
}

/** Screens 3–5: full result of the last run of a claim. */
export default function ClaimDetail() {
  const { claimId = "" } = useParams();
  const claim = useAsync(() => api.claim(claimId), [claimId]);
  const [tab, setTab] = useState<TabId>("decision");

  if (claim.loading && !claim.data) return <Loading label="Chargement du dossier…" />;
  if (claim.error) {
    return (
      <div className="space-y-4">
        <ErrorBox message={claim.error.status === 404 ? `Aucun résultat pour ${claimId}.` : claim.error.message} onRetry={claim.reload} />
        <Link to="/" className="text-primary underline">Retour aux dossiers</Link>
      </div>
    );
  }
  const result = claim.data;
  if (!result) return null;
  const evidences = result.evidence_store?.evidences ?? [];

  return (
    <div className="space-y-6">
      <Link to="/" className="inline-flex items-center gap-1 text-sm text-primary hover:underline">
        <Icon name="arrow_back" className="!text-[18px]" />
        Dossiers
      </Link>
      <Summary result={result} />
      <RouteBanner result={result} />
      <div className="rounded-md border border-outline bg-surface">
        <div className="px-6">
          <Tabs<TabId>
            active={tab}
            onChange={setTab}
            tabs={[
              { id: "decision", label: "Décision", icon: "gavel" },
              { id: "evidence", label: "Preuves", icon: "fact_check", count: evidences.length },
              { id: "agents", label: "Agents", icon: "hub" },
              { id: "fraud", label: "Fraude & cohérence", icon: "policy", count: result.fraud_signals.length + result.contradictions.length },
              { id: "letter", label: "Lettre", icon: "mail" },
              { id: "trace", label: "Trace", icon: "timeline", count: result.trace.steps.length },
            ]}
          />
        </div>
        <div className="p-6">
          {tab === "decision" && <DecisionTab result={result} />}
          {tab === "evidence" && <EvidenceTab evidences={evidences} />}
          {tab === "agents" && <AgentsTab result={result} />}
          {tab === "fraud" && <FraudTab result={result} />}
          {tab === "letter" && <LetterTab letter={result.letter} method={result.letter_method} />}
          {tab === "trace" && <TraceTab trace={result.trace} />}
        </div>
      </div>
    </div>
  );
}
