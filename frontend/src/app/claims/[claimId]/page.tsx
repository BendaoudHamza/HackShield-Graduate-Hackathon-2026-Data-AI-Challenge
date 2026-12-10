"use client";

import { useQuery } from "@tanstack/react-query";
import { use } from "react";
import { DecisionView, EvidenceList } from "@/components/claim-views";
import { ApiNotice, KeyValue, Loading, PageHeader, Panel, StateBadge, Tone, ms } from "@/components/ui";
import { api } from "@/lib/api/client";

const fmt = new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeStyle: "medium" });
const EVENT_LABEL = { pending: "en attente", started: "démarré", retrying: "nouvelle tentative", completed: "terminé", failed: "échec", skipped: "ignoré" } as const;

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
  const evidenceIds = new Set(evidence.data?.evidences?.map((e) => e.evidence_id) ?? []);

  return (
    <>
      <PageHeader title={`Dossier ${id}`} actions={status.data ? <StateBadge state={status.data.state} /> : undefined} />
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
                        {evidence.data.consistency.issues?.map((i) => <li key={i}>{i}</li>)}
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
              {events.data && events.data.length === 0 && <p className="text-sm text-ink-soft">Aucun événement enregistré.</p>}
              {events.data && events.data.length > 0 && (
                <ol className="space-y-1.5 text-sm">
                  {events.data.map((ev) => (
                    <li key={ev.event_id} className="flex flex-wrap items-center gap-x-2">
                      <span className="w-24 font-medium text-ink">{ev.agent_name}</span>
                      <Tone tone={ev.event_type === "failed" ? "excluded" : ev.event_type === "completed" ? "covered" : ev.event_type === "retrying" ? "alert" : "neutral"}>
                        {EVENT_LABEL[ev.event_type]}
                      </Tone>
                      {ev.attempt > 1 && <span className="text-xs text-ink-faint">tentative {ev.attempt}</span>}
                      {ev.latency_ms != null && <span className="text-xs text-ink-faint">{ms(ev.latency_ms)}</span>}
                      {ev.error_code && <span className="text-xs text-excluded">{ev.error_code}</span>}
                    </li>
                  ))}
                </ol>
              )}
            </Panel>
            <Panel title="Projet de lettre">
              {letter.isError && <ApiNotice error={letter.error} what="la lettre" />}
              {letter.data && (
                <article>
                  <p className="font-medium text-ink">{letter.data.subject}</p>
                  <p className="mt-2 whitespace-pre-wrap text-sm text-ink-soft">{letter.data.body}</p>
                  <p className="mt-3 text-xs text-ink-faint">Brouillon généré, à valider par un gestionnaire avant tout envoi.</p>
                </article>
              )}
              {!settled && !letter.isError && <p className="text-sm text-ink-faint">Disponible une fois l&apos;analyse terminée.</p>}
            </Panel>
          </div>
        </div>
      )}
    </>
  );
}
