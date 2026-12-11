"use client";

import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { ArrowRight, CheckCircle2, CloudOff, Coins, FileStack, RadioTower, ScanText, ShieldAlert, Timer, UserRoundCheck, XCircle } from "lucide-react";
import Link from "next/link";
import { CarScan } from "@/components/car-scan";
import { EvidenceChain, type ChainNode, type NodeState } from "@/components/evidence-chain";
import { KpiTile } from "@/components/kpi-tile";
import { Status, StatusRow, type StatusVariant } from "@/components/status";
import { Card, Hero } from "@/components/stitch";
import { StateBadge, ms, pct } from "@/components/ui";
import { ApiError, api, measurements, multimodal, type ClaimSummary } from "@/lib/api/client";
import { FrText } from "@/components/fr-text";

const fmt = new Intl.DateTimeFormat("fr-FR", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
const AGENT_STATUS: Record<string, { label: string; cls: string }> = {
  success: { label: "réussi", cls: "text-covered" },
  partial: { label: "partiel", cls: "text-alert" },
  failure: { label: "échec", cls: "text-excluded" },
  skipped: { label: "sans pièce", cls: "text-ink-faint" },
};

function useDashboardData() {
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, retry: false, refetchInterval: 15_000 });
  const caps = useQuery({ queryKey: ["mm-caps"], queryFn: multimodal.capabilities, retry: false });
  const claims = useQuery({ queryKey: ["claims"], queryFn: api.listClaims, retry: false, refetchInterval: 10_000, enabled: health.isSuccess });
  const queue = useQuery({ queryKey: ["reviews"], queryFn: api.pendingReviews, retry: false, enabled: health.isSuccess });
  const measures = useQuery({ queryKey: ["mm-measures"], queryFn: measurements, retry: false });
  return { health, caps, claims, queue, measures };
}

function counts(list: ClaimSummary[] | undefined) {
  if (!list) return null;
  const by = (s: ClaimSummary["state"]) => list.filter((c) => c.state === s).length;
  return {
    total: list.length,
    completed: by("completed"),
    human: by("needs_human_review"),
    fraud: by("fraud_review"),
    failed: by("failed"),
    processing: by("processing") + by("created"),
  };
}

function buildChain(d: ReturnType<typeof useDashboardData>): { nodes: ChainNode[]; edges: [string, string][] } {
  const mm: NodeState = d.caps.isPending ? "checking" : d.caps.isSuccess ? "live" : "down";
  const core: NodeState = d.health.isPending ? "checking" : d.health.isSuccess ? "live" : "down";
  const c = d.caps.data;
  const k = counts(d.claims.data);
  const pieces: NodeState = mm === "live" || core === "live" ? "live" : mm;
  const nodes: ChainNode[] = [
    { id: "pieces", label: "Pièces", detail: "Photos, devis, audio", state: pieces, x: 10, y: 141, count: k?.total, href: "/claims/new" },
    { id: "form", label: "Formulaire", detail: "Deux formats normalisés", state: mm, x: 200, y: 12 },
    {
      id: "doc",
      label: "Documents",
      detail: c ? (c.rapidocr ? "TXT, PDF, scans par OCR" : "TXT, PDF natif ; scans sans OCR") : "Routeur OCR",
      state: mm,
      x: 200,
      y: 92,
      href: "/lab/document",
    },
    {
      id: "vision",
      label: "Vision",
      detail: c ? (c.vision_model ? `OpenCV + ${c.vision_model}` : "OpenCV seul") : "Dommages, qualité",
      state: mm,
      x: 200,
      y: 172,
      href: "/lab/vision",
    },
    {
      id: "audio",
      label: "Audio",
      detail: c?.openai_audio ? `Transcription horodatée · ${c.audio_model}` : "Transcription horodatée",
      state: c && !c.openai_audio ? "planned" : mm,
      x: 200,
      y: 252,
      href: "/lab/audio",
    },
    { id: "store", label: "EvidenceStore", detail: "Preuves validées et citables", state: core, x: 400, y: 110, w: 150, h: 120, emphasis: "store" },
    { id: "contract", label: "Contrat", detail: "Clauses retrouvées et citées", state: core, x: 600, y: 52 },
    { id: "fraud", label: "Fraude", detail: "Signaux expliqués", state: core, x: 600, y: 141 },
    { id: "coherence", label: "Cohérence", detail: "Contradictions entre pièces", state: core, x: 600, y: 230 },
    { id: "arbiter", label: "Arbitre aveugle", detail: "Ne lit que les preuves", state: core, x: 790, y: 141 },
    { id: "auto", label: "Automatique", detail: "Décision citée", state: core, x: 948, y: 52, w: 144, count: k?.completed, href: "/claims" },
    { id: "human", label: "Revue humaine", detail: "Gestionnaire", state: core, x: 948, y: 141, w: 144, count: k?.human, href: "/review" },
    { id: "fraudrev", label: "Revue fraude", detail: "Jamais une accusation", state: core, x: 948, y: 230, w: 144, count: k?.fraud, href: "/review" },
  ];
  const edges: [string, string][] = [
    ["pieces", "form"], ["pieces", "doc"], ["pieces", "vision"], ["pieces", "audio"],
    ["form", "store"], ["doc", "store"], ["vision", "store"], ["audio", "store"],
    ["store", "contract"], ["store", "fraud"], ["store", "coherence"],
    ["contract", "arbiter"], ["fraud", "arbiter"], ["coherence", "arbiter"],
    ["arbiter", "auto"], ["arbiter", "human"], ["arbiter", "fraudrev"],
  ];
  return { nodes, edges };
}

function serviceState(q: { isPending: boolean; isSuccess: boolean }): StatusVariant {
  return q.isPending ? "checking" : q.isSuccess ? "live" : "down";
}

function SectionTitle({ children, aside }: { children: React.ReactNode; aside?: React.ReactNode }) {
  return (
    <div className="mb-3 flex items-baseline justify-between gap-3">
      <h2 className="text-[1.05rem] font-semibold text-ink">{children}</h2>
      {aside && <div className="text-sm text-ink-faint">{aside}</div>}
    </div>
  );
}

function Waiting({ children }: { children: React.ReactNode }) {
  return <p className="rounded-[14px] border border-dashed border-line-strong bg-panel/40 px-4 py-6 text-center text-sm text-ink-faint">{children}</p>;
}

export default function DashboardPage() {
  const d = useDashboardData();
  const { nodes, edges } = buildChain(d);
  const k = counts(d.claims.data);
  const coreDown = d.health.isError;
  const coreReason =
    d.health.error instanceof ApiError && d.health.error.kind === "offline"
      ? "le serveur ne répond pas"
      : d.health.error instanceof ApiError && d.health.error.kind === "core_missing"
        ? "elle n'est pas encore démarrée sur cette machine (seul le serveur multimodal tourne)"
        : "ce serveur n'expose pas encore les routes de décision";
  const recent = [...(d.claims.data ?? [])].sort((a, b) => b.updated_at.localeCompare(a.updated_at)).slice(0, 6);
  const queue = d.queue.data ?? [];
  const official = (d.measures.data?.cases ?? []).filter((c) => c.run === "deterministic");
  const withLlm = new Map((d.measures.data?.cases ?? []).filter((c) => c.run === "openai").map((c) => [c.claim_id, c]));
  const stability = d.measures.data?.vlm_stability;
  const leftSide = stability?.single_call_runs?.["damage-left-side.svg"];
  const waitingHint = "en attente de l'API";
  const ocr = d.measures.data?.ocr_benchmark?.heldout;
  const findings = d.measures.data?.vision_findings ?? [];
  const caps = d.caps.data;

  const OFFICIAL = ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"];
  const byId = new Map((d.claims.data ?? []).map((c) => [c.claim_id, c]));
  const measuredById = new Map(official.map((c) => [c.claim_id, c]));
  const agents: { name: string; role: string; on: boolean | undefined; detail: string }[] = [
    { name: "Formulaire", role: "form", on: d.caps.isSuccess || undefined, detail: "Deux formats normalisés" },
    { name: "Documents", role: "document", on: caps ? true : undefined, detail: caps ? (caps.rapidocr ? "TXT, PDF, scans par RapidOCR" : "TXT et PDF natif") : "—" },
    { name: "Vision", role: "vision", on: caps ? true : undefined, detail: caps?.vision_model ? `OpenCV + ${caps.vision_model}` : caps ? "OpenCV seul" : "—" },
    { name: "Audio", role: "audio", on: caps ? caps.openai_audio : undefined, detail: caps?.openai_audio ? `Transcription · ${caps.audio_model}` : caps ? "transcription non configurée" : "—" },
  ];

  return (
    <div className="space-y-6">
      {/* Hero of the prototype: navy gradient, red stripe, vehicle scanner on the right */}
      <Hero
        eyebrow="AXA HackShield 2026 · DeepVision"
        live={
          <Status variant={d.caps.isSuccess ? "live" : d.caps.isPending ? "checking" : "down"} className="border-white/25 bg-white/10 text-white">
            {d.caps.isSuccess ? "salle de contrôle en direct" : d.caps.isPending ? "connexion" : "analyse hors ligne"}
          </Status>
        }
        title="Chaque sinistre devient une chaîne de preuves."
        intro="Photos, devis et déclaration sont analysés, chaque constat est cité, et la décision ne s'appuie que sur ces preuves."
        actions={
          <>
            <Link href="/claims/new" className="lift inline-flex items-center gap-2 rounded-full bg-white px-5 py-2.5 text-sm font-semibold text-[#00008f] shadow-[0_8px_24px_-10px_rgb(34_211_238/60%)] hover:bg-white/90">
              Déclarer un sinistre <ArrowRight className="size-4" aria-hidden />
            </Link>
            <Link href="/lab/vision" className="inline-flex items-center gap-2 rounded-full border border-white/35 px-5 py-2.5 text-sm font-medium text-white hover:bg-white/10">
              Tester l&apos;analyse visuelle
            </Link>
          </>
        }
        metrics={[
          { label: "Vision", value: <span className="text-[0.95rem]">{caps?.vision_model ?? (d.caps.isSuccess ? "OpenCV" : "—")}</span> },
          { label: "OCR", value: <span className="text-[0.95rem]">{caps ? (caps.rapidocr ? "RapidOCR local" : "absent") : "—"}</span> },
          { label: "Décision", value: <span className="text-[0.95rem]">{d.health.isSuccess ? "en ligne" : d.health.isPending ? "…" : "hors ligne"}</span> },
          { label: "Dossiers", value: k?.total ?? "—" },
        ]}
        aside={
          <div className="relative overflow-hidden rounded-[16px] border border-white/15 bg-axa-deep/60 p-4">
            <p className="flex items-center justify-between font-mono text-[0.62rem] uppercase tracking-[0.14em] text-white/70">
              <span>Scanner véhicule · vue latérale</span>
              <span className="flex items-center gap-1.5"><span className="size-1.5 animate-pulse rounded-full bg-cyan-neon" />analyse</span>
            </p>
            <CarScan className="relative mt-2 w-full" />
            <span aria-hidden className="scan-line pointer-events-none absolute inset-x-0 h-px bg-[linear-gradient(90deg,transparent,#00b4d8,transparent)]" />
          </div>
        }
      />

      {coreDown && (
        <p role="status" className="glass flex items-start gap-3 rounded-[14px] px-4 py-3 text-sm text-ink-soft">
          <CloudOff className="mt-0.5 size-4 shrink-0 text-ink-faint" aria-hidden />
          <span>
            <span className="font-medium text-ink">API de décision non connectée :</span> {coreReason}. Les compteurs de dossiers
            restent vides au lieu d&apos;afficher des valeurs fictives. L&apos;analyse des pièces fonctionne déjà.
          </span>
        </p>
      )}

      {/* Volume by outcome: real counts only, no invented trend */}
      <section aria-label="Dossiers par issue" className="reveal grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        <KpiTile label="Dossiers" value={k?.total} icon={FileStack} tone="brand" hint={k ? `${k.processing} en cours` : waitingHint} />
        <KpiTile label="Traités" value={k?.completed} icon={CheckCircle2} tone="covered" hint={k ? "décision citée" : waitingHint} />
        <KpiTile label="Revue humaine" value={k?.human} icon={UserRoundCheck} tone="alert" hint={k ? "gestionnaire requis" : waitingHint} />
        <KpiTile label="Revue fraude" value={k?.fraud} icon={ShieldAlert} tone="alert" hint={k ? "jamais une accusation" : waitingHint} />
        <KpiTile label="En échec" value={k?.failed} icon={XCircle} tone="excluded" hint={k ? "erreur tracée" : waitingHint} />
      </section>

      {/* The live evidence chain */}
      <section aria-labelledby="chain-title" className="glass-axa reveal overflow-hidden rounded-[20px] text-white">
        <div className="flex flex-wrap items-center justify-between gap-3 px-6 pt-5">
          <h2 id="chain-title" className="text-[1.05rem] font-semibold">
            Chaîne de preuves, en direct
          </h2>
          <ul className="flex flex-wrap gap-4 text-xs text-white/70" aria-label="Légende">
            <li className="flex items-center gap-1.5"><span className="size-1.5 rounded-full bg-[#67e0f0]" />opérationnel</li>
            <li className="flex items-center gap-1.5"><span className="size-1.5 rounded-full bg-[#ff8a7a]" />non connecté</li>
            <li className="flex items-center gap-1.5"><span className="size-1.5 rounded-full border border-white/40" />prévu</li>
          </ul>
        </div>
        <div className="px-4 pb-4 pt-3 md:px-6">
          <EvidenceChain nodes={nodes} edges={edges} />
        </div>
        <div className="flex items-center gap-3 border-t border-white/10 bg-black/15 px-6 py-3">
          <p className="text-xs text-white/70">
            Équipe DeepVision, AXA HackShield Graduate Hackathon 2026, track Data &amp; AI. Prototype de recherche sur données
            synthétiques : aucune décision d&apos;assurance réelle.
          </p>
        </div>
      </section>

      {/* The 4 official synthetic scenarios, with their real state */}
      <Card title="4 scénarios synthétiques officiels" icon={FileStack} aside="état réel dans la base" delay={1}>
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {OFFICIAL.map((id, i) => {
            const c = byId.get(id);
            const m = measuredById.get(id);
            return (
              <li key={id} className="row-in" style={{ animationDelay: `${i * 70}ms` }}>
                <Link
                  href={c ? `/claims/${encodeURIComponent(id)}` : "/claims"}
                  className="lift group flex h-full flex-col gap-2 rounded-[14px] border border-line bg-panel p-4 hover:border-evidence/40"
                >
                  <span className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[0.8rem] font-medium text-axa">{id.replace("CLM-", "")}</span>
                    {c ? <StateBadge state={c.state} /> : <span className="text-xs text-ink-faint">non chargé</span>}
                  </span>
                  <span className="text-xs text-ink-faint">
                    {m ? `${m.evidence_count} preuves · ${ms(m.latency_ms)}` : c ? `mis à jour ${fmt.format(new Date(c.updated_at))}` : "lancez le traitement"}
                  </span>
                  <span className="mt-auto inline-flex items-center gap-1 text-xs font-medium text-evidence">
                    Ouvrir le dossier <ArrowRight className="size-3.5 transition-transform group-hover:translate-x-0.5" aria-hidden />
                  </span>
                </Link>
              </li>
            );
          })}
        </ul>
      </Card>

      <div className="grid items-start gap-6 lg:grid-cols-12 [&>*]:min-w-0">
        <Card
          className="lg:col-span-8"
          title="Derniers dossiers"
          icon={ScanText}
          aside={<Link href="/claims" className="text-evidence hover:underline">Tous les dossiers</Link>}
          bodyClassName="p-0"
          delay={2}
        >
          {coreDown || d.claims.isError ? (
            <div className="p-5"><Waiting>Les dossiers apparaîtront ici dès que l&apos;API de décision sera connectée.</Waiting></div>
          ) : recent.length === 0 ? (
            <div className="p-5">
              <Waiting>
                Aucun dossier.{" "}
                <Link href="/claims/new" className="text-evidence underline">
                  Déclarez un premier sinistre
                </Link>
                .
              </Waiting>
            </div>
          ) : (
            <div className="relative overflow-x-auto">
              <table className="w-full min-w-[460px] text-sm">
                <caption className="sr-only">Derniers dossiers mis à jour</caption>
                <thead>
                  <tr className="border-b border-line text-left font-mono text-[0.66rem] uppercase tracking-[0.1em] text-ink-faint">
                    <th className="px-5 py-2.5 font-normal">Dossier</th>
                    <th className="px-5 py-2.5 font-normal">Mis à jour</th>
                    <th className="px-5 py-2.5 font-normal">État</th>
                  </tr>
                </thead>
                <tbody>
                  {recent.map((c, i) => (
                    <tr key={c.claim_id} className="row-in border-b border-line last:border-0 hover:bg-paper/70" style={{ animationDelay: `${i * 40}ms` }}>
                      <td className="px-5 py-3">
                        <Link href={`/claims/${encodeURIComponent(c.claim_id)}`} className="font-mono text-ink hover:text-evidence">
                          {c.claim_id}
                        </Link>
                      </td>
                      <td className="px-5 py-3 text-xs tabular-nums text-ink-faint">{fmt.format(new Date(c.updated_at))}</td>
                      <td className="px-5 py-3"><StateBadge state={c.state} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <div className="space-y-6 lg:col-span-4">
          <Card title="4 agents d'analyse en direct" icon={RadioTower} delay={3} bodyClassName="p-0">
            <ul className="divide-y divide-line">
              {agents.map((a) => (
                <li key={a.role} className="flex items-center justify-between gap-3 px-5 py-3">
                  <span className="min-w-0">
                    <span className="block text-sm font-medium text-ink">{a.name}</span>
                    <span className="block truncate text-xs text-ink-faint">{a.detail}</span>
                  </span>
                  <Status variant={a.on === undefined ? (d.caps.isPending ? "checking" : "idle") : a.on ? "live" : "warning"} className="px-2 py-0.5 text-[0.68rem]">
                    {a.on === undefined ? (d.caps.isPending ? "…" : "inconnu") : a.on ? "actif" : "désactivé"}
                  </Status>
                </li>
              ))}
            </ul>
          </Card>

          <Card title="État des services" delay={4} bodyClassName="p-0">
            <ul className="divide-y divide-line">
              <StatusRow
                name="API de décision"
                detail={coreDown ? coreReason : "Dossiers, arbitre, revue"}
                variant={serviceState(d.health)}
                label={d.health.isPending ? "vérification" : d.health.isSuccess ? "en ligne" : "hors ligne"}
              />
              <StatusRow
                name="Analyse multimodale"
                detail="Formulaire, documents, vision"
                variant={serviceState(d.caps)}
                label={d.caps.isPending ? "vérification" : d.caps.isSuccess ? "en ligne" : "hors ligne"}
              />
              <StatusRow
                name="OCR local"
                detail="RapidOCR, sans envoi de données"
                variant={!caps ? "idle" : caps.rapidocr ? "live" : "warning"}
                label={!caps ? "inconnu" : caps.rapidocr ? "installé" : "absent"}
              />
              <StatusRow
                name="Modèle de vision"
                detail={caps?.vision_model ? `${caps.vision_model}, ${caps.vlm_votes} votes` : "OpenCV seul"}
                variant={!caps ? "idle" : caps.openai_vision ? "live" : "warning"}
                label={!caps ? "inconnu" : caps.openai_vision ? "configuré" : "désactivé"}
              />
            </ul>
          </Card>

          <Card title="En attente d'un gestionnaire" aside={<Link href="/review" className="text-evidence hover:underline">Ouvrir la file</Link>} delay={5}>
            {coreDown || d.queue.isError ? (
              <Waiting>La file de revue s&apos;affichera avec l&apos;API de décision.</Waiting>
            ) : queue.length === 0 ? (
              <Waiting>Aucun dossier n&apos;attend de revue.</Waiting>
            ) : (
              <ul className="space-y-2">
                {queue.slice(0, 5).map((q) => (
                  <li key={q.claim_id} className="rounded-[12px] border border-line bg-paper/60 px-4 py-3">
                    <p className="flex items-center justify-between">
                      <span className="font-mono text-sm text-ink">{q.claim_id}</span>
                      <span className={clsx("text-xs font-medium", q.route === "fraud_review" ? "text-alert" : "text-ink-soft")}>
                        {q.route === "fraud_review" ? "revue fraude" : "revue humaine"}
                      </span>
                    </p>
                    <p className="mt-1 line-clamp-2 text-sm text-ink-soft"><FrText text={q.reasons[0]} /></p>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>

      {/* What the multimodal agents really measured */}
      <Card title="Agents multimodaux sur les dossiers officiels" aside={official.length ? "mesures réelles, exécutions locales" : undefined} delay={6}>
        {d.measures.isError ? (
          <Waiting>Le serveur d&apos;analyse multimodale ne répond pas.</Waiting>
        ) : official.length === 0 ? (
          <Waiting>Aucune exécution mesurée. Lancez le pipeline multimodal pour produire des résultats.</Waiting>
        ) : (
          <div className="relative -m-5 overflow-x-auto">
            <table className="w-full min-w-[640px] text-sm">
              <caption className="sr-only">Résultats mesurés des agents multimodaux</caption>
              <thead>
                <tr className="border-b border-line text-left text-ink-faint">
                  <th className="px-4 py-2.5 font-normal">Dossier</th>
                  <th className="px-4 py-2.5 font-normal">Preuves</th>
                  <th className="px-4 py-2.5 font-normal">Formulaire</th>
                  <th className="px-4 py-2.5 font-normal">Documents</th>
                  <th className="px-4 py-2.5 font-normal">Vision</th>
                  <th className="px-4 py-2.5 text-right font-normal">Sans LLM</th>
                  <th className="px-4 py-2.5 text-right font-normal">Avec LLM</th>
                </tr>
              </thead>
              <tbody>
                {official.map((c) => {
                  const llm = withLlm.get(c.claim_id);
                  return (
                    <tr key={c.claim_id} className="border-b border-line last:border-0">
                      <td className="whitespace-nowrap px-4 py-2.5 font-mono text-ink">{c.claim_id}</td>
                      <td className="px-4 py-2.5 tabular-nums text-ink">{c.evidence_count}</td>
                      {(["form", "document", "vision"] as const).map((a) => {
                        const s = AGENT_STATUS[(llm ?? c).agents[a]] ?? { label: "—", cls: "text-ink-faint" };
                        return (
                          <td key={a} className={clsx("px-4 py-2.5", s.cls)}>
                            {s.label}
                          </td>
                        );
                      })}
                      <td className="px-4 py-2.5 text-right tabular-nums text-ink-soft">{ms(c.latency_ms)}</td>
                      <td className="px-4 py-2.5 text-right tabular-nums text-ink-soft">{llm ? ms(llm.latency_ms) : "—"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            {findings.length > 0 ? (
              <p className="border-t border-line px-4 py-3 text-sm text-ink-soft">
                <span className="font-medium text-ink">Vision sur illustration :</span> OpenCV localise la zone marquée, le
                modèle nomme seulement la pièce. Résultat : « {findings[0].zone_raw} », vote {findings[0].vote} sur{" "}
                {new Set(findings.map((f) => f.claim_id)).size} dossiers. Le côté n&apos;est pas inventé quand le dessin ne le
                permet pas.
              </p>
            ) : leftSide ? (
              <p className="border-t border-line px-4 py-3 text-sm text-ink-soft">
                <span className="font-medium text-ink">Limite mesurée :</span> le modèle {stability?.model} ne reconnaît le dommage
                symbolique que {leftSide.damage_detected} fois sur {leftSide.calls} appels.
              </p>
            ) : null}
          </div>
        )}
      </Card>

      {ocr && (
        <section aria-labelledby="ocr-title">
          <SectionTitle aside={`${ocr.corpus.pages} pages synthétiques, corpus de contrôle`}>
            <span id="ocr-title">Lecture des devis scannés (OCR)</span>
          </SectionTitle>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <KpiTile label="Champs justes" value={ocr.overall.all_fields_ok_rate} format={pct} icon={CheckCircle2} tone="covered"
              hint="référence, date, total TTC, véhicule" />
            <KpiTile label="Erreur caractères" value={ocr.overall.cer_no_space_mean} format={(v) => `${(v * 100).toLocaleString("fr-FR", { maximumFractionDigits: 1 })} %`}
              icon={ScanText} tone="evidence" hint="CER, espaces exclus" />
            <KpiTile label="Latence par page" value={ocr.overall.latency_ms_mean} format={ms} icon={Timer}
              hint={`p95 ${ms(ocr.overall.latency_ms_p95)}, CPU`} />
            <KpiTile label="Coût" value={ocr.overall.cost_usd_total ?? null} format={(v) => `${v.toLocaleString("fr-FR")} $`} icon={Coins}
              hint={ocr.overall.llm_calls === 0 ? "aucun appel LLM, OCR local" : `${ocr.overall.llm_calls} appels LLM`} />
          </div>
          <p className="mt-3 text-sm text-ink-soft">
            Sept dégradations mesurées (scan propre, basse résolution, flou, bruit, inclinaison, JPEG, photo). Le corpus de
            contrôle a été généré après le réglage des corrections OCR : il n&apos;a servi qu&apos;à mesurer.
          </p>
        </section>
      )}
    </div>
  );
}
