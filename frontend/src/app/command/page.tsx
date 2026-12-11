"use client";

import { useQueries, useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { Activity, AlertOctagon, Bot, ScrollText, Timer } from "lucide-react";
import { Card } from "@/components/stitch";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useMemo } from "react";
import { AgentTimeline, EVENT_LABEL, EVENT_TONE, RESULT_LABEL, RESULT_TONE } from "@/components/agent-timeline";
import { KpiTile } from "@/components/kpi-tile";
import { ApiNotice, Empty, Loading, PageHeader, Panel, StateBadge, Tone, ms } from "@/components/ui";
import { api, type AgentEvent, type AgentResult } from "@/lib/api/client";

/** How many recent claims the control room follows (one events + one results call each). */
const FOLLOWED = 12;
const clock = new Intl.DateTimeFormat("fr-FR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
/** Nodes of claim_graph, in execution order (backend/orchestration/graph.py). */
const PIPELINE: [string, string, string][] = [
  ["specialists", "Agents spécialisés", "formulaire, documents, vision, audio en parallèle"],
  ["analyze", "Analyse", "EvidenceStore, relations, signaux"],
  ["contract_reasoner", "Contrat", "clauses retrouvées et citées"],
  ["validate_evidence", "Validation", "contrôle des preuves produites"],
  ["citation_firewall", "Pare-feu de citations", "toute citation doit exister"],
];

/**
 * Agents the architecture expects. Shown even before they report, so the room says
 * plainly which agent has not sent anything yet instead of hiding it.
 */
const EXPECTED: { name: string; role: string }[] = [
  { name: "form", role: "Formulaire de déclaration" },
  { name: "document", role: "Devis et documents (texte, PDF, OCR)" },
  { name: "vision", role: "Photos et illustrations de dommages" },
  { name: "audio", role: "Déclaration vocale (transcription seule)" },
];
const ROLE: Record<string, string> = {
  coordinator: "Orchestration LangGraph",
  deterministic_pipeline: "Preuves, règles métier et arbitre aveugle",
  "citation-firewall": "Contrôle des citations",
  ...Object.fromEntries(EXPECTED.map((a) => [a.name, a.role])),
};

interface AgentRow {
  name: string;
  role: string;
  lastEvent: AgentEvent | null;
  claims: Set<string>;
  results: AgentResult[];
  failedEvents: number;
}

function median(values: number[]) {
  if (!values.length) return null;
  const s = [...values].sort((a, b) => a - b);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}

function ControlRoom() {
  const router = useRouter();
  const params = useSearchParams();
  const claims = useQuery({ queryKey: ["claims"], queryFn: api.listClaims, refetchInterval: 10_000 });
  const followed = useMemo(
    () => [...(claims.data ?? [])].sort((a, b) => b.updated_at.localeCompare(a.updated_at)).slice(0, FOLLOWED),
    [claims.data],
  );
  const live = followed.some((c) => c.state === "processing" || c.state === "created");
  const refetchInterval = live ? 3_000 : 15_000;

  const events = useQueries({
    queries: followed.map((c) => ({ queryKey: ["events", c.claim_id], queryFn: () => api.events(c.claim_id), refetchInterval })),
  });
  const results = useQueries({
    queries: followed.map((c) => ({ queryKey: ["results", c.claim_id], queryFn: () => api.results(c.claim_id), refetchInterval })),
  });

  const allEvents = events.flatMap((q) => q.data ?? []);
  const allResults = results.flatMap((q) => q.data ?? []);
  const loading = claims.isPending || events.some((q) => q.isPending) || results.some((q) => q.isPending);
  const failedQuery = events.find((q) => q.isError) ?? results.find((q) => q.isError);

  const rows = useMemo(() => {
    const map = new Map<string, AgentRow>();
    const row = (name: string) =>
      map.get(name) ??
      map.set(name, { name, role: ROLE[name] ?? "Agent", lastEvent: null, claims: new Set(), results: [], failedEvents: 0 }).get(name)!;
    for (const a of EXPECTED) row(a.name);
    for (const e of [...allEvents].sort((a, b) => (a.timestamp ?? "").localeCompare(b.timestamp ?? ""))) {
      const r = row(e.agent_name);
      r.lastEvent = e;
      r.claims.add(e.claim_id);
      if (e.event_type === "failed") r.failedEvents += 1;
    }
    for (const res of allResults) {
      const r = row(res.agent_name);
      r.results.push(res);
      r.claims.add(res.claim_id);
    }
    const observed = (r: AgentRow) => (r.lastEvent != null || r.results.length > 0 ? 0 : 1);
    return [...map.values()].sort((a, b) => observed(a) - observed(b) || a.name.localeCompare(b.name));
  }, [allEvents, allResults]);

  const runs = new Set(allEvents.map((e) => e.run_id)).size;
  const failures = allEvents.filter((e) => e.event_type === "failed").length + allResults.filter((r) => r.status === "failure").length;
  const latency = median(allResults.map((r) => r.metrics.latency_ms).filter((v): v is number => v != null));
  const journal = [...allEvents].sort((a, b) => (b.timestamp ?? "").localeCompare(a.timestamp ?? "")).slice(0, 30);
  const observedAgents = rows.filter((r) => r.lastEvent != null || r.results.length > 0).length;

  const selectedId = params.get("claim") ?? followed[0]?.claim_id ?? null;
  const selectedIndex = followed.findIndex((c) => c.claim_id === selectedId);
  const selected = selectedIndex >= 0 ? followed[selectedIndex] : null;

  if (claims.isError) return <ApiNotice error={claims.error} what="le centre de contrôle" />;
  if (claims.isPending) return <Loading label="Lecture des dossiers" />;
  if (!followed.length) return <Empty title="Aucun dossier enregistré">Les agents apparaîtront ici dès le premier dossier traité.</Empty>;

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <KpiTile label="Exécutions observées" value={loading ? null : runs} icon={Activity} tone="brand" hint={`${followed.length} dossiers suivis`} />
        <KpiTile label="Agents actifs" value={loading ? null : observedAgents} icon={Bot} tone="evidence" hint={`sur ${rows.length} attendus ou vus`} />
        <KpiTile label="Échecs d'agent" value={loading ? null : failures} icon={AlertOctagon} tone={failures ? "excluded" : "covered"} hint="événements et résultats en échec" />
        <KpiTile
          label="Latence médiane"
          value={loading ? null : latency}
          format={(v) => ms(v)}
          icon={Timer}
          tone="ink"
          hint={latency == null ? "aucune mesure reçue" : "par agent et par dossier"}
        />
      </div>
      {failedQuery?.error != null && <ApiNotice error={failedQuery.error} what="une partie des journaux d'agents" />}

      {/* LangGraph pipeline as executed by ClaimProcessingService (backend/orchestration/graph.py) */}
      <section aria-label="Graphe d'orchestration LangGraph" className="glass-axa reveal overflow-hidden rounded-[20px] p-5 text-white">
        <p className="flex items-center justify-between font-mono text-[0.66rem] uppercase tracking-[0.14em] text-white/75">
          <span>Orchestration LangGraph · flux entre agents</span>
          <span className="flex items-center gap-1.5"><span className={clsx("size-1.5 rounded-full bg-cyan-neon", live && "animate-pulse")} />{live ? "exécution en cours" : "au repos"}</span>
        </p>
        <ol className="mt-4 grid grid-cols-1 gap-2 sm:grid-cols-5">
          {PIPELINE.map(([node, label, detail], i) => (
            <li key={node} className="row-in relative rounded-[12px] border border-white/15 bg-white/[0.08] px-3 py-2.5" style={{ animationDelay: `${i * 80}ms` }}>
              <span className="font-mono text-[0.62rem] text-white/60">{i + 1}. {node}</span>
              <span className="mt-0.5 block text-sm font-semibold">{label}</span>
              <span className="block text-[0.7rem] text-white/70">{detail}</span>
              {i < PIPELINE.length - 1 && (
                <span aria-hidden className="absolute -right-2 top-1/2 hidden h-px w-2 bg-cyan-neon sm:block" />
              )}
            </li>
          ))}
        </ol>
      </section>

      <ul className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3" aria-label="Cartes des agents">
        {rows.map((r, i) => {
          const seen = r.lastEvent != null || r.results.length > 0;
          const ok = r.results.filter((x) => x.status === "success" || x.status === "partial").length;
          const lat = median(r.results.map((x) => x.metrics.latency_ms).filter((v): v is number => v != null));
          return (
            <li key={r.name} className="glass lift row-in rounded-[16px] p-4" style={{ animationDelay: `${i * 60}ms` }}>
              <div className="flex items-start justify-between gap-2">
                <span className="flex items-center gap-2.5">
                  <span aria-hidden className={clsx("grid size-9 place-items-center rounded-[10px]", seen ? "bg-axa text-white" : "bg-paper text-ink-faint")}>
                    <Bot className="size-4" />
                  </span>
                  <span>
                    <span className="block text-[0.95rem] font-semibold text-axa">{r.name}</span>
                    <span className="block text-xs text-ink-faint">{r.role}</span>
                  </span>
                </span>
                {r.lastEvent ? (
                  <Tone tone={EVENT_TONE[r.lastEvent.event_type]}>{EVENT_LABEL[r.lastEvent.event_type]}</Tone>
                ) : (
                  <span className="shrink-0 whitespace-nowrap text-xs text-ink-faint">{seen ? "résultats seuls" : "en attente"}</span>
                )}
              </div>
              <dl className="mt-4 grid grid-cols-3 gap-2 text-center">
                <div className="rounded-[10px] bg-paper/70 px-2 py-1.5">
                  <dt className="font-mono text-[0.58rem] uppercase tracking-[0.08em] text-ink-faint">dossiers</dt>
                  <dd className="text-sm font-semibold tabular-nums text-ink">{r.claims.size}</dd>
                </div>
                <div className="rounded-[10px] bg-paper/70 px-2 py-1.5">
                  <dt className="font-mono text-[0.58rem] uppercase tracking-[0.08em] text-ink-faint">réussis</dt>
                  <dd className="text-sm font-semibold tabular-nums text-covered">{r.results.length ? `${ok}/${r.results.length}` : "—"}</dd>
                </div>
                <div className="rounded-[10px] bg-paper/70 px-2 py-1.5">
                  <dt className="font-mono text-[0.58rem] uppercase tracking-[0.08em] text-ink-faint">latence</dt>
                  <dd className="text-sm font-semibold tabular-nums text-ink">{lat == null ? "—" : ms(lat)}</dd>
                </div>
              </dl>
            </li>
          );
        })}
      </ul>

      <Panel title="Agents" aside={live ? <Tone tone="alert">mise à jour toutes les 3 s</Tone> : "mise à jour toutes les 15 s"}>
        <div className="relative overflow-x-auto">
          <table className="w-full min-w-[46rem] text-sm">
            <caption className="sr-only">État des agents sur les dossiers suivis</caption>
            <thead>
              <tr className="border-b border-line text-left text-ink-faint">
                <th className="pb-2 font-normal">Agent</th>
                <th className="pb-2 font-normal">Dernier état</th>
                <th className="pb-2 font-normal">Résultats</th>
                <th className="pb-2 font-normal">Latence médiane</th>
                <th className="pb-2 font-normal">Modèle et coût</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => {
                const seen = r.lastEvent != null || r.results.length > 0;
                const byStatus = r.results.reduce<Record<string, number>>((acc, x) => ({ ...acc, [x.status]: (acc[x.status] ?? 0) + 1 }), {});
                const lat = median(r.results.map((x) => x.metrics.latency_ms).filter((v): v is number => v != null));
                const models = [...new Set(r.results.map((x) => x.metrics.model).filter(Boolean))];
                const costs = r.results.map((x) => x.metrics.estimated_cost_usd);
                const cost = costs.length && costs.every((c) => c != null) ? costs.reduce<number>((s, c) => s + (c ?? 0), 0) : null;
                return (
                  <tr key={r.name} className={clsx("border-b border-line align-top last:border-0", !seen && "text-ink-faint")}>
                    <td className="py-2.5 pr-3">
                      <span className={clsx("font-medium", seen ? "text-ink" : "text-ink-soft")}>{r.name}</span>
                      <span className="block text-xs text-ink-faint">{r.role}</span>
                    </td>
                    <td className="py-2.5 pr-3">
                      {r.lastEvent ? (
                        <Tone tone={EVENT_TONE[r.lastEvent.event_type]}>{EVENT_LABEL[r.lastEvent.event_type]}</Tone>
                      ) : seen ? (
                        <span className="text-xs">résultats sans événement</span>
                      ) : (
                        <span className="text-xs">aucun événement reçu</span>
                      )}
                      {seen && <span className="mt-1 block text-xs text-ink-faint">{r.claims.size} dossier{r.claims.size > 1 ? "s" : ""}</span>}
                    </td>
                    <td className="py-2.5 pr-3">
                      <div className="flex flex-wrap gap-1">
                        {Object.entries(byStatus).map(([status, n]) => (
                          <Tone key={status} tone={RESULT_TONE[status as AgentResult["status"]]}>
                            {n} {RESULT_LABEL[status as AgentResult["status"]]}
                          </Tone>
                        ))}
                        {!r.results.length && <span className="text-xs">—</span>}
                      </div>
                    </td>
                    <td className="py-2.5 pr-3 tabular-nums">{lat == null ? "—" : ms(lat)}</td>
                    <td className="py-2.5 text-xs text-ink-soft">
                      {models.length ? models.join(", ") : r.results.length ? "aucun modèle" : "—"}
                      {r.results.length > 0 && (
                        <span className="block text-ink-faint">coût {cost == null ? "non calculé" : cost === 0 ? "nul" : `${cost.toFixed(4)} $`}</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Panel>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[18rem_minmax(0,1fr)]">
        <Panel title="Dossiers suivis" aside={String(followed.length)}>
          <ul className="-mx-2 space-y-1">
            {followed.map((c) => (
              <li key={c.claim_id}>
                <button
                  type="button"
                  onClick={() => router.replace(`/command?claim=${encodeURIComponent(c.claim_id)}`, { scroll: false })}
                  aria-current={c.claim_id === selected?.claim_id}
                  className={clsx(
                    "flex w-full items-center justify-between gap-2 rounded-md px-2 py-2 text-left",
                    c.claim_id === selected?.claim_id ? "bg-evidence-tint" : "hover:bg-paper",
                  )}
                >
                  <span className="truncate font-mono text-sm text-ink">{c.claim_id}</span>
                  <StateBadge state={c.state} />
                </button>
              </li>
            ))}
          </ul>
        </Panel>

        <Panel
          title={selected ? `Exécution de ${selected.claim_id}` : "Exécution"}
          aside={
            selected ? (
              <span className="flex flex-wrap gap-3">
                <Link className="text-evidence underline-offset-2 hover:underline" href={`/claims/${encodeURIComponent(selected.claim_id)}`}>
                  Dossier
                </Link>
                <Link className="text-evidence underline-offset-2 hover:underline" href={`/claims/${encodeURIComponent(selected.claim_id)}#graphe`}>
                  Graphe des preuves
                </Link>
              </span>
            ) : undefined
          }
        >
          {!selected && <p className="text-sm text-ink-soft">Ce dossier ne fait pas partie des {FOLLOWED} plus récents.</p>}
          {selected && events[selectedIndex]?.isPending && <Loading />}
          {selected && events[selectedIndex]?.isError && <ApiNotice error={events[selectedIndex].error} what="le journal de ce dossier" />}
          {selected && events[selectedIndex]?.data && (
            <AgentTimeline events={events[selectedIndex].data} results={results[selectedIndex]?.data} />
          )}
        </Panel>
      </div>

      <Card title="Journal d'orchestration en direct" icon={ScrollText} aside={`${journal.length} derniers événements`} bodyClassName="p-0">
        {journal.length === 0 ? (
          <p className="px-5 py-4 text-sm text-ink-faint">Aucun événement reçu pour l&apos;instant.</p>
        ) : (
          <ol className="max-h-[22rem] divide-y divide-line overflow-y-auto font-mono text-[0.78rem]">
            {journal.map((e, i) => (
              <li key={e.event_id} className="row-in flex flex-wrap items-center gap-x-3 gap-y-1 px-5 py-2" style={{ animationDelay: `${Math.min(i, 10) * 25}ms` }}>
                <span className="tabular-nums text-ink-faint">{e.timestamp ? clock.format(new Date(e.timestamp)) : "—"}</span>
                <span className="font-medium text-axa">{e.agent_name}</span>
                <Tone tone={EVENT_TONE[e.event_type]}>{EVENT_LABEL[e.event_type]}</Tone>
                <span className="text-ink-soft">{e.claim_id}</span>
                {e.latency_ms != null && <span className="ml-auto tabular-nums text-ink-faint">{ms(e.latency_ms)}</span>}
              </li>
            ))}
          </ol>
        )}
      </Card>
    </div>
  );
}

export default function CommandPage() {
  return (
    <>
      <PageHeader
        eyebrow="Orchestrateur multi-agents · LangGraph"
        title="Centre de contrôle des agents"
        intro="Ce que chaque agent a réellement fait sur les derniers dossiers : événements, résultats, latence, modèle et coût. Un agent qui n'a encore rien envoyé est affiché comme tel."
      />
      <Suspense fallback={<Loading label="Ouverture du centre de contrôle" />}>
        <ControlRoom />
      </Suspense>
    </>
  );
}
