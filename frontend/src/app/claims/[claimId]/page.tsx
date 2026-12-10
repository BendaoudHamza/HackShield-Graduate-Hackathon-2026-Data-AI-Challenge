"use client";

import { useQuery } from "@tanstack/react-query";
import dynamic from "next/dynamic";
import Link from "next/link";
import { use, useEffect, useMemo, useRef } from "react";
import { AgentTimeline } from "@/components/agent-timeline";
import { DecisionView, EvidenceList } from "@/components/claim-views";
import { EvidenceLinks } from "@/components/evidence-links";
import { ApiNotice, KeyValue, Loading, PageHeader, Panel, StateBadge } from "@/components/ui";
import { api } from "@/lib/api/client";
import { buildEvidenceGraph } from "@/lib/evidence-graph";
import { FrText } from "@/components/fr-text";

// React Flow ships in its own bundle, loaded only when a claim page shows a graph.
const EvidenceGraphView = dynamic(() => import("@/components/evidence-graph"), {
  ssr: false,
  loading: () => <Loading label="Chargement du graphe" />,
});

const fmt = new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeStyle: "medium" });

export default function ClaimPage({ params }: { params: Promise<{ claimId: string }> }) {
  const { claimId } = use(params);
  const id = decodeURIComponent(claimId);
  const status = useQuery({
    queryKey: ["status", id],
    queryFn: () => api.status(id),
    refetchInterval: (q) => (q.state.data?.state === "processing" || q.state.data?.state === "created" ? 3_000 : false),
  });
  const settled = status.data && !["processing", "created"].includes(status.data.state);
  const evidence = useQuery({ queryKey: ["evidence", id], queryFn: () => api.evidence(id), enabled: !!settled });
  const decision = useQuery({ queryKey: ["decision", id], queryFn: () => api.decision(id), enabled: !!settled });
  const events = useQuery({ queryKey: ["events", id], queryFn: () => api.events(id), refetchInterval: settled ? false : 3_000 });
  const letter = useQuery({ queryKey: ["letter", id], queryFn: () => api.letter(id), enabled: !!settled });
  const results = useQuery({ queryKey: ["results", id], queryFn: () => api.results(id), enabled: !!settled });
  const relations = useQuery({ queryKey: ["relations", id], queryFn: () => api.relations(id), enabled: !!settled });
  const signals = useQuery({ queryKey: ["fraud-signals", id], queryFn: () => api.fraudSignals(id), enabled: !!settled });
  const evidenceIds = new Set(evidence.data?.evidences?.map((e) => e.evidence_id) ?? []);
  const graph = useMemo(
    () => buildEvidenceGraph({ store: evidence.data, relations: relations.data, decision: decision.data, signals: signals.data }),
    [evidence.data, relations.data, decision.data, signals.data],
  );
  const graphReady = evidence.isSuccess && decision.isSuccess && !relations.isPending && !signals.isPending;
  // the graph appears after the data loads: honour a #graphe link once it exists
  const scrolledToGraph = useRef(false);
  useEffect(() => {
    if (graphReady && !scrolledToGraph.current && window.location.hash === "#graphe") {
      scrolledToGraph.current = true;
      document.getElementById("graphe")?.scrollIntoView({ block: "start" });
    }
  }, [graphReady]);

  return (
    <>
      <PageHeader
        title={`Dossier ${id}`}
        actions={
          status.data ? (
            <div className="flex flex-wrap items-center gap-3">
              <StateBadge state={status.data.state} />
              <Link href={`/claims/${encodeURIComponent(id)}/decision`} className="text-sm text-evidence underline-offset-2 hover:underline">
                Décision détaillée
              </Link>
              <a href="#graphe" className="text-sm text-evidence underline-offset-2 hover:underline">
                Graphe des preuves
              </a>
              <Link href={`/command?claim=${encodeURIComponent(id)}`} className="text-sm text-evidence underline-offset-2 hover:underline">
                Centre de contrôle
              </Link>
            </div>
          ) : undefined
        }
      />
      {status.isPending && <Loading label="Lecture de l'état du dossier" />}
      {status.isError && <ApiNotice error={status.error} what={`le dossier ${id}`} />}

      {status.data && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
          <div className="space-y-6">
            <Panel title="Décision">
              {!settled && <Loading label="Analyse en cours" />}
              {decision.isPending && settled && <Loading />}
              {decision.isError && <ApiNotice error={decision.error} what="la décision" />}
              {decision.data && <DecisionView decision={decision.data} evidenceIds={evidenceIds} />}
            </Panel>
            <Panel title="Preuves (EvidenceStore)" aside={evidence.data ? `${evidence.data.evidences?.length ?? 0} preuves` : undefined}>
              {evidence.isPending && settled && <Loading />}
              {evidence.isError && <ApiNotice error={evidence.error} what="les preuves du dossier" />}
              {evidence.data && (
                <>
                  <EvidenceList store={evidence.data} />
                  {evidence.data.consistency && evidence.data.consistency.status !== "consistent" && (
                    <div className="mt-5 rounded-md border border-alert/30 bg-alert-tint px-4 py-3 text-sm">
                      <p className="font-medium text-alert">Incohérences relevées</p>
                      <ul className="mt-1 list-disc pl-5 text-ink-soft">
                        {evidence.data.consistency.issues?.map((i) => (
                          <li key={i}>
                            <FrText text={i} />
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </>
              )}
            </Panel>
          </div>

          <div className="space-y-6">
            <Panel title="Suivi">
              <KeyValue
                items={[
                  ["État", <StateBadge key="s" state={status.data.state} />],
                  ["Mis à jour", status.data.updated_at ? fmt.format(new Date(status.data.updated_at)) : "—"],
                  ...(status.data.error_code ? ([["Erreur", status.data.error_code]] as [string, string][]) : []),
                ]}
              />
            </Panel>
            <Panel title="Exécution des agents">
              {events.isPending && <Loading />}
              {events.isError && <ApiNotice error={events.error} what="le journal d'exécution" />}
              {events.data && <AgentTimeline events={events.data} results={results.data} />}
            </Panel>
            <Panel title="Projet de lettre">
              {letter.isError && <ApiNotice error={letter.error} what="la lettre" />}
              {letter.data && (
                <article>
                  <p className="font-medium text-ink">
                    <FrText text={letter.data.subject} />
                  </p>
                  <p className="mt-2 whitespace-pre-wrap text-sm text-ink-soft">
                    <FrText text={letter.data.body} />
                  </p>
                  <p className="mt-3 text-xs text-ink-faint">Brouillon généré, à valider par un gestionnaire avant tout envoi.</p>
                </article>
              )}
              {!settled && !letter.isError && <p className="text-sm text-ink-faint">Disponible une fois l&apos;analyse terminée.</p>}
            </Panel>
          </div>
        </div>
      )}

      {settled && (
        <section id="graphe" className="mt-6 scroll-mt-6">
          <Panel
            title="Graphe des preuves"
            aside={graphReady ? `${graph.nodes.length} nœuds · ${graph.edges.length} liens` : undefined}
          >
            <p className="mb-4 text-sm text-ink-soft">
              Chaque lien vient des données du dossier : relations enregistrées, citations de la décision et preuves sur
              lesquelles reposent les signaux de risque. Un signal de risque n&apos;est jamais une fraude établie.
            </p>
            {(evidence.isError || decision.isError) && <ApiNotice error={evidence.error ?? decision.error} what="le graphe des preuves" />}
            {relations.isError && <ApiNotice error={relations.error} what="les relations entre preuves" />}
            {!graphReady && !evidence.isError && !decision.isError && <Loading label="Construction du graphe" />}
            {graphReady && (
              <>
                {graph.missing.length > 0 && (
                  <p className="mb-4 rounded-md border border-excluded/40 bg-excluded-tint px-4 py-2 text-sm text-excluded" role="alert">
                    Identifiants cités absents de l&apos;EvidenceStore : {graph.missing.join(", ")}
                  </p>
                )}
                <EvidenceGraphView graph={graph} />
                <details className="mt-5">
                  <summary className="cursor-pointer text-sm text-ink-soft">Liste des liens ({graph.edges.length})</summary>
                  <div className="mt-3">
                    <EvidenceLinks graph={graph} />
                  </div>
                </details>
              </>
            )}
          </Panel>
        </section>
      )}
    </>
  );
}
