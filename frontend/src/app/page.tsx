"use client";

import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { ArrowRight, CheckCircle2, CloudOff, Coins, FileStack, ScanText, ShieldAlert, Timer, UserRoundCheck, XCircle } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { CarScan } from "@/components/car-scan";
import { EvidenceChain, type ChainNode, type NodeState } from "@/components/evidence-chain";
import { KpiTile } from "@/components/kpi-tile";
import { Status, StatusRow, type StatusVariant } from "@/components/status";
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

  return (
    <div className="space-y-8">
      {/* Brand hero: what VeriClaim does, told by an animated car */}
      <section className="glass-axa hud-corners relative overflow-hidden rounded-[22px] text-white">
        <div className="grid items-center gap-4 px-6 py-7 md:px-9 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
          <div className="relative">
            <p className="flex flex-wrap items-center gap-2 text-xs font-medium uppercase tracking-[0.14em] text-white/70">
              <Image src="/axa-logo.png" alt="" width={20} height={20} className="rounded-[3px]" priority />
              AXA HackShield 2026 · DeepVision
              <Status variant={d.caps.isSuccess ? "live" : d.caps.isPending ? "checking" : "down"} className="ml-1 normal-case tracking-normal">
                {d.caps.isSuccess ? "salle de contrôle en direct" : d.caps.isPending ? "connexion" : "analyse hors ligne"}
              </Status>
            </p>
            <h1 className="mt-3 text-[clamp(1.9rem,3.4vw,2.9rem)] font-semibold leading-[1.05] tracking-[-0.025em]">
              Chaque sinistre devient une chaîne de preuves.
            </h1>
            <p className="mt-3 max-w-xl text-white/75">
              Photos, devis et déclaration sont analysés, chaque constat est cité, et la décision ne s&apos;appuie que sur ces
              preuves.
            </p>
            <div className="mt-6 flex flex-wrap gap-2">
              <Link href="/claims/new" className="inline-flex items-center gap-2 rounded-full bg-white px-5 py-2.5 text-sm font-semibold text-axa-deep hover:bg-white/90">
                Déclarer un sinistre <ArrowRight className="size-4" aria-hidden />
              </Link>
              <Link href="/lab/vision" className="inline-flex items-center gap-2 rounded-full border border-white/35 px-5 py-2.5 text-sm font-medium text-white hover:bg-white/10">
                Tester l&apos;analyse visuelle
              </Link>
            </div>
            <dl className="mt-6 grid max-w-xl grid-cols-3 gap-2 font-mono text-[0.72rem]">
              {[
                ["vision", caps?.vision_model ?? (d.caps.isSuccess ? "OpenCV" : "—")],
                ["ocr", caps ? (caps.rapidocr ? "RapidOCR local" : "absent") : "—"],
                ["décision", d.health.isSuccess ? "en ligne" : d.health.isPending ? "…" : "hors ligne"],
              ].map(([k, v]) => (
                <div key={k} className="rounded-md border border-white/12 bg-night/40 px-2.5 py-1.5">
                  <dt className="uppercase tracking-[0.12em] text-white/45">{k}</dt>
                  <dd className="mt-0.5 truncate text-[#3ad6ee]">{v}</dd>
                </div>
              ))}
            </dl>
          </div>
          <CarScan className="relative w-full max-w-[560px] justify-self-center" />
        </div>
      </section>

      {/* Hero: the live evidence chain */}
      <section aria-labelledby="chain-title" className="glass-axa overflow-hidden rounded-[22px] text-white">
        <div className="flex flex-wrap items-center justify-between gap-3 px-6 pt-5">
          <h2 id="chain-title" className="text-[1.05rem] font-semibold">
            Chaîne de preuves, en direct
          </h2>
          <ul className="flex flex-wrap gap-4 text-xs text-white/60" aria-label="Légende">
            <li className="flex items-center gap-1.5"><span className="size-1.5 rounded-full bg-[#67e0f0]" />opérationnel</li>
            <li className="flex items-center gap-1.5"><span className="size-1.5 rounded-full bg-[#ff8a7a]" />non connecté</li>
            <li className="flex items-center gap-1.5"><span className="size-1.5 rounded-full border border-white/40" />prévu</li>
          </ul>
        </div>
        <div className="px-4 pb-4 pt-3 md:px-6">
          <EvidenceChain nodes={nodes} edges={edges} />
        </div>
        <div className="flex items-center gap-3 border-t border-white/10 bg-black/15 px-6 py-3">
          <p className="text-xs text-white/65">
            Équipe DeepVision, AXA HackShield Graduate Hackathon 2026, track Data &amp; AI. Prototype de recherche sur données
            synthétiques : aucune décision d&apos;assurance réelle.
          </p>
        </div>
      </section>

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
      <section aria-label="Dossiers par issue" className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        <KpiTile label="Dossiers" value={k?.total} icon={FileStack} tone="brand" hint={k ? `${k.processing} en cours` : waitingHint} />
        <KpiTile label="Traités" value={k?.completed} icon={CheckCircle2} tone="covered" hint={k ? "décision citée" : waitingHint} />
        <KpiTile label="Revue humaine" value={k?.human} icon={UserRoundCheck} tone="alert" hint={k ? "gestionnaire requis" : waitingHint} />
        <KpiTile label="Revue fraude" value={k?.fraud} icon={ShieldAlert} tone="alert" hint={k ? "jamais une accusation" : waitingHint} />
        <KpiTile label="En échec" value={k?.failed} icon={XCircle} tone="excluded" hint={k ? "erreur tracée" : waitingHint} />
      </section>

      <div className="grid gap-8 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)] [&>*]:min-w-0">
        <section>
          <SectionTitle aside={<Link href="/claims" className="text-evidence hover:underline">Tous les dossiers</Link>}>
            Derniers dossiers
          </SectionTitle>
          {coreDown || d.claims.isError ? (
            <Waiting>Les dossiers apparaîtront ici dès que l&apos;API de décision sera connectée.</Waiting>
          ) : recent.length === 0 ? (
            <Waiting>
              Aucun dossier.{" "}
              <Link href="/claims/new" className="text-evidence underline">
                Déclarez un premier sinistre
              </Link>
              .
            </Waiting>
          ) : (
            <ul className="divide-y divide-line glass rounded-[16px]">
              {recent.map((c) => (
                <li key={c.claim_id}>
                  <Link href={`/claims/${encodeURIComponent(c.claim_id)}`} className="flex items-center justify-between gap-3 px-4 py-3 hover:bg-paper">
                    <span className="font-mono text-sm text-ink">{c.claim_id}</span>
                    <span className="flex items-center gap-3">
                      <span className="text-xs tabular-nums text-ink-faint">{fmt.format(new Date(c.updated_at))}</span>
                      <StateBadge state={c.state} />
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>

        <div className="space-y-8">
        <section>
          <SectionTitle>État des services</SectionTitle>
          <ul className="divide-y divide-line glass rounded-[16px]">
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
        </section>

        <section>
          <SectionTitle aside={<Link href="/review" className="text-evidence hover:underline">Ouvrir la file</Link>}>
            En attente d&apos;un gestionnaire
          </SectionTitle>
          {coreDown || d.queue.isError ? (
            <Waiting>La file de revue s&apos;affichera avec l&apos;API de décision.</Waiting>
          ) : queue.length === 0 ? (
            <Waiting>Aucun dossier n&apos;attend de revue.</Waiting>
          ) : (
            <ul className="space-y-2">
              {queue.slice(0, 5).map((q) => (
                <li key={q.claim_id} className="glass rounded-[14px] px-4 py-3">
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
        </section>
        </div>
      </div>

      {/* What the multimodal agents really measured */}
      <section>
        <SectionTitle aside={official.length ? "mesures réelles, exécutions locales" : undefined}>
          Agents multimodaux sur les dossiers officiels
        </SectionTitle>
        {d.measures.isError ? (
          <Waiting>Le serveur d&apos;analyse multimodale ne répond pas.</Waiting>
        ) : official.length === 0 ? (
          <Waiting>Aucune exécution mesurée. Lancez le pipeline multimodal pour produire des résultats.</Waiting>
        ) : (
          <div className="overflow-x-auto glass rounded-[16px]">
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
      </section>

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
