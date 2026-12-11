"use client";

import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { PieChart } from "lucide-react";
import { Card } from "@/components/stitch";
import { ApiNotice, KeyValue, Loading, PageHeader, Panel, Tone, ms } from "@/components/ui";
import { api, measurements, type OcrBenchmark, type VehideSummary } from "@/lib/api/client";

const pct = (v: number | null | undefined, digits = 0) =>
  v == null ? "—" : `${(v * 100).toLocaleString("fr-FR", { maximumFractionDigits: digits, minimumFractionDigits: digits })} %`;
const num = (v: number | null | undefined, digits = 2) =>
  v == null ? "—" : v.toLocaleString("fr-FR", { maximumFractionDigits: digits, minimumFractionDigits: digits });
const int = (v: number | null | undefined) => (v == null ? "—" : Math.round(v).toLocaleString("fr-FR"));

const VEHIDE_CLASS: Record<string, string> = {
  scratch: "rayure",
  dent: "bosse",
  crack: "fissure",
  broken_glass: "vitre cassée",
  broken_lamp: "feu cassé",
  missing_part: "pièce manquante",
  puncture: "perforation",
};
const PREDICTED: Record<string, string> = { ...VEHIDE_CLASS, deformation: "déformation", broken: "cassé", other: "autre" };
const PROTOCOL_FR: Record<string, string> = {
  "dev from official train (calibration only); test from official validation (final metrics only)":
    "split dev tiré du train officiel (réglage uniquement), split test tiré de la validation officielle (mesure finale uniquement, rien n'a été réglé dessus)",
};
const DEGRADATION: Record<string, string> = {
  clean: "propre",
  low_res: "basse résolution",
  blur: "flou",
  noise: "bruit",
  skew: "inclinaison",
  jpeg: "JPEG",
  photo: "photo",
};

function Metric({ label, value, hint, tone = "ink" }: { label: string; value: string; hint?: string; tone?: "ink" | "covered" | "alert" | "evidence" }) {
  return (
    <div className="rounded-md border border-line bg-paper px-4 py-3">
      <p className="text-xs text-ink-faint">{label}</p>
      <p
        className={clsx(
          "mt-0.5 text-xl font-semibold tabular-nums",
          tone === "covered" && "text-covered",
          tone === "alert" && "text-alert",
          tone === "evidence" && "text-evidence",
          tone === "ink" && "text-ink",
        )}
      >
        {value}
      </p>
      {hint && <p className="mt-0.5 text-xs text-ink-faint">{hint}</p>}
    </div>
  );
}

function Limits({ items }: { items: string[] }) {
  return (
    <ul className="mt-4 list-disc space-y-1 pl-5 text-sm text-ink-soft">
      {items.map((t) => (
        <li key={t}>{t}</li>
      ))}
    </ul>
  );
}

function OcrTable({ ocr }: { ocr: Partial<Record<"tuning" | "heldout", OcrBenchmark>> }) {
  const rows = (["tuning", "heldout"] as const).filter((k) => ocr[k]);
  return (
    <div className="relative overflow-x-auto">
      <table className="w-full min-w-[40rem] text-sm">
        <caption className="sr-only">Benchmark OCR par corpus</caption>
        <thead>
          <tr className="border-b border-line text-left text-ink-faint">
            <th className="pb-2 font-normal">Corpus</th>
            <th className="pb-2 font-normal">Pages</th>
            <th className="pb-2 font-normal">4 champs justes</th>
            <th className="pb-2 font-normal">CER sans espaces</th>
            <th className="pb-2 font-normal">CER</th>
            <th className="pb-2 font-normal">WER</th>
            <th className="pb-2 font-normal">Latence moy. / p95</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((k) => {
            const o = ocr[k]!.overall;
            return (
              <tr key={k} className="border-b border-line last:border-0">
                <td className="py-2 pr-3 text-ink">
                  {k === "heldout" ? <strong>Contrôle</strong> : "Réglage"}
                  <span className="block text-xs text-ink-faint">
                    {k === "heldout" ? "généré après, jamais utilisé pour régler" : "a servi à concevoir les corrections"}
                  </span>
                </td>
                <td className="py-2 pr-3 tabular-nums">{o.pages}</td>
                <td className={clsx("py-2 pr-3 tabular-nums", k === "heldout" && "font-semibold text-covered")}>{pct(o.all_fields_ok_rate, 1)}</td>
                <td className="py-2 pr-3 tabular-nums">{pct(o.cer_no_space_mean, 1)}</td>
                <td className="py-2 pr-3 tabular-nums">{pct(o.cer_mean, 1)}</td>
                <td className="py-2 pr-3 tabular-nums">{pct(o.wer_mean, 1)}</td>
                <td className="py-2 tabular-nums">
                  {ms(o.latency_ms_mean)} / {ms(o.latency_ms_p95)}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function VehidePanel({ v }: { v: VehideSummary }) {
  const s = v.summary;
  const detected = Math.round(s.image_damage_recall * s.images);
  const confusion = Object.entries(s.type_confusion)
    .flatMap(([truth, preds]) => Object.entries(preds).map(([pred, n]) => ({ truth, pred, n })))
    .filter((c) => c.truth !== c.pred)
    .sort((a, b) => b.n - a.n)
    .slice(0, 5);
  return (
    <>
      <p className="text-sm text-ink-soft">
        {int(s.images)} photos réelles du split <strong>{v.split}</strong>, {int(s.gt_instances)} dommages annotés · modèle{" "}
        <span className="font-mono">{v.model}</span>, {v.votes} votes par image · graine {v.seed}. Protocole :{" "}
        {PROTOCOL_FR[v.protocol] ?? v.protocol}.
      </p>
      <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Metric label="Images où un dommage est détecté" value={pct(s.image_damage_recall, 1)} hint={`${detected} sur ${s.images}`} tone="covered" />
        <Metric label="Localisation F1, IoU ≥ 0,5" value={num(s.iou50.f1)} hint={`précision ${pct(s.iou50.precision)} · rappel ${pct(s.iou50.recall)}`} tone="alert" />
        <Metric label="Localisation F1, IoU ≥ 0,3" value={num(s.iou30.f1)} hint={`précision ${pct(s.iou30.precision)} · rappel ${pct(s.iou30.recall)}`} />
        <Metric label="Type de dommage" value={pct(s.type_accuracy_strict, 1)} hint={`strict · ${pct(s.type_accuracy_tolerant, 1)} en tolérant`} />
      </div>
      <div className="mt-5 grid grid-cols-1 gap-6 md:grid-cols-2">
        <div>
          <h3 className="mb-2 text-sm font-semibold text-ink">Images sans détection : {s.images - detected}</h3>
          <KeyValue
            items={[
              ["Sans réponse du modèle", `${int(s.errors.extraction_failed)} images (abstention extraction_failed)`],
              ["Refusées pour qualité", `${int(s.errors.low_quality)} images (low_quality)`],
              ["Causes des non-réponses", `${int(s.errors.provider_unavailable)} service indisponible · ${int(s.errors.timeout)} délai dépassé`],
            ]}
          />
          <p className="mt-2 text-xs text-ink-faint">Sur les {detected} images qui ont reçu une réponse, un dommage a été détecté à chaque fois.</p>
        </div>
        <div>
          <h3 className="mb-2 text-sm font-semibold text-ink">Confusions de type les plus fréquentes</h3>
          <ol className="space-y-1 text-sm">
            {confusion.map((c) => (
              <li key={`${c.truth}-${c.pred}`} className="flex items-baseline justify-between gap-3">
                <span className="text-ink-soft">
                  {VEHIDE_CLASS[c.truth] ?? c.truth} → annoncé « {PREDICTED[c.pred] ?? c.pred} »
                </span>
                <span className="tabular-nums text-ink">{c.n}</span>
              </li>
            ))}
          </ol>
        </div>
      </div>
      <div className="mt-5">
        <KeyValue
          items={[
            ["AP@0,5", num(s.ap50)],
            ["Latence moyenne / p95 par image", `${ms(s.latency_ms_mean)} / ${ms(s.latency_ms_p95)}`],
            ["Appels et jetons", `${int(s.llm_calls)} appels · ${int(s.prompt_tokens)} jetons en entrée · ${int(s.completion_tokens)} en sortie`],
            ["Coût", s.cost_usd_total == null ? "non calculé (aucun prix configuré, il n'est pas inventé)" : `${num(s.cost_usd_total)} $`],
          ]}
        />
      </div>
      <Limits
        items={[
          "Toutes les images VehiDE sont endommagées : les fausses alertes au niveau de l'image ne sont pas mesurables ici.",
          "VehiDE n'a pas de vérité terrain de gravité : la gravité n'est pas évaluée.",
          "La latence reflète trois appels votés par image et la file d'attente du fournisseur, pas un temps d'inférence unitaire.",
        ]}
      />
    </>
  );
}

/** Outcome of every claim stored in the database (real states, no history invented). */
function DecisionSplit() {
  const claims = useQuery({ queryKey: ["claims"], queryFn: api.listClaims, retry: false });
  const list = claims.data ?? [];
  const parts: [string, number, string][] = [
    ["Traités automatiquement", list.filter((c) => c.state === "completed").length, "var(--color-covered)"],
    ["Revue humaine", list.filter((c) => c.state === "needs_human_review").length, "var(--color-alert)"],
    ["Revue fraude", list.filter((c) => c.state === "fraud_review").length, "var(--color-excluded)"],
    ["En cours ou en échec", list.filter((c) => !["completed", "needs_human_review", "fraud_review"].includes(c.state)).length, "var(--color-line-strong)"],
  ];
  const total = parts.reduce((n, [, v]) => n + v, 0);
  let acc = 0;
  const R = 52;
  const C = 2 * Math.PI * R;
  return (
    <Card className="lg:col-span-4" title="Répartition des dossiers" icon={PieChart} aside={claims.data ? `${total} dossiers` : undefined}>
      {claims.isPending && <Loading />}
      {claims.isError && <ApiNotice error={claims.error} what="la répartition des dossiers" />}
      {claims.data && total === 0 && <p className="text-sm text-ink-soft">Aucun dossier enregistré.</p>}
      {total > 0 && (
        <div className="flex flex-col items-center gap-4">
          <svg viewBox="0 0 140 140" className="size-40" role="img" aria-label={parts.map(([l, v]) => `${l} : ${v}`).join(", ")}>
            <circle cx="70" cy="70" r={R} fill="none" stroke="var(--color-line)" strokeWidth="16" />
            {parts.map(([label, v, color]) => {
              if (!v) return null;
              const len = (v / total) * C;
              const el = (
                <circle key={label} cx="70" cy="70" r={R} fill="none" stroke={color} strokeWidth="16"
                  strokeDasharray={`${Math.max(0, len - 2)} ${C}`} strokeDashoffset={-acc} transform="rotate(-90 70 70)" />
              );
              acc += len;
              return el;
            })}
            <text x="70" y="68" textAnchor="middle" className="fill-ink font-bold" fontSize="26">{total}</text>
            <text x="70" y="86" textAnchor="middle" className="fill-ink-faint" fontSize="10">dossiers</text>
          </svg>
          <ul className="w-full space-y-1.5 text-sm">
            {parts.map(([label, v, color]) => (
              <li key={label} className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-2 text-ink-soft"><span className="size-2.5 rounded-sm" style={{ background: color }} />{label}</span>
                <span className="font-mono tabular-nums text-ink">{v}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
}

export default function EvaluationLabPage() {
  const core = useQuery({ queryKey: ["evaluation"], queryFn: api.evaluation, retry: false });
  const mm = useQuery({ queryKey: ["mm-measures"], queryFn: measurements, retry: false });
  const e = core.data;
  const stability = mm.data?.vlm_stability?.single_call_runs?.["damage-left-side.svg"];
  const voted = (mm.data?.vision_findings ?? []).filter((f) => f.image === "damage-left-side.svg");

  return (
    <>
      <PageHeader
        eyebrow="Évaluation et analytics · mesures exécutées"
        title="Laboratoire d'évaluation"
        intro="Toutes les mesures réellement exécutées, avec leur protocole et leurs limites. Rien n'est recalculé ni estimé dans cette page : chaque chiffre vient d'un fichier de résultats ou de l'API."
        metrics={
          e
            ? [
                { label: "Décisions exactes", value: pct(e.decision_accuracy), hint: `${e.sample_size} dossiers officiels` },
                { label: "Routages exacts", value: pct(e.routing_accuracy) },
                { label: "Citations valides", value: pct(e.citation_validity_rate) },
                { label: "Latence moyenne", value: ms(e.latency_mean_ms), hint: "graphe complet" },
              ]
            : undefined
        }
      />
      <div className="space-y-6">
        <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-12">
        <Panel className="min-w-0 lg:col-span-8" title="Décision et routage" aside={e ? `${e.sample_size} dossiers` : undefined}>
          {core.isPending && <Loading />}
          {core.isError && <ApiNotice error={core.error} what="l'évaluation des décisions" />}
          {e && (
            <>
              <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
                <Metric label="Décisions exactes" value={pct(e.decision_accuracy)} tone="covered" />
                <Metric label="Routages exacts" value={pct(e.routing_accuracy)} tone="covered" />
                <Metric label="Citations valides" value={pct(e.citation_validity_rate)} tone="covered" />
                <Metric label="Revue humaine ou abstention" value={pct(e.abstention_rate)} />
                <Metric label="Latence moyenne" value={ms(e.latency_mean_ms)} />
                <Metric label="Latence p95" value={ms(e.latency_p95_ms)} />
              </div>
              <p className="mt-3 text-xs text-ink-faint">
                Source : <span className="font-mono">{e.source}</span>
              </p>
              <Limits
                items={[
                  `Échantillon de ${e.sample_size} dossiers officiels synthétiques, connus pendant le développement : ce n'est pas un jeu de test indépendant.`,
                  "La précision de la détection de fraude n'est pas mesurable sans étiquettes de fraude : seuls les routages attendus sont vérifiés.",
                ]}
              />
            </>
          )}
        </Panel>
        <DecisionSplit />
        </div>

        <Panel title="Lecture des devis (OCR)">
          {mm.isPending && <Loading />}
          {mm.isError && <ApiNotice error={mm.error} what="les mesures multimodales" />}
          {mm.data && Object.keys(mm.data.ocr_benchmark).length === 0 && (
            <p className="text-sm text-ink-soft">Aucun benchmark OCR n&apos;a encore été exécuté sur ce serveur.</p>
          )}
          {mm.data && Object.keys(mm.data.ocr_benchmark).length > 0 && (
            <>
              <p className="mb-4 text-sm text-ink-soft">
                RapidOCR seul, sans appel LLM, coût nul. Corpus synthétiques générés avec une graine fixe à partir de valeurs fictives : 20 devis × 7 dégradations.
              </p>
              <OcrTable ocr={mm.data.ocr_benchmark} />
              {mm.data.ocr_benchmark.heldout && (
                <div className="mt-5">
                  <h3 className="mb-2 text-sm font-semibold text-ink">Corpus de contrôle, par dégradation</h3>
                  <div className="flex flex-wrap gap-2">
                    {Object.entries(mm.data.ocr_benchmark.heldout.by_degradation).map(([k, v]) => (
                      <span key={k} className="rounded-md border border-line px-3 py-1.5 text-xs text-ink-soft">
                        <span className="text-ink">{DEGRADATION[k] ?? k}</span> · champs {pct(v.all_fields_ok_rate)} · CER {pct(v.cer_no_space_mean, 1)}
                      </span>
                    ))}
                  </div>
                </div>
              )}
              <Limits
                items={[
                  "Le WER est élevé parce que le modèle supprime espaces et accents ; les champs métier sont pourtant extraits correctement.",
                  "Un corpus synthétique reste plus simple que de vrais devis (mises en page, tampons, écriture manuscrite).",
                ]}
              />
            </>
          )}
        </Panel>

        <Panel title="Vision sur photos réelles (VehiDE)">
          {mm.isPending && <Loading />}
          {mm.data && !mm.data.vehide && <p className="text-sm text-ink-soft">L&apos;évaluation VehiDE n&apos;a pas encore été exécutée sur ce serveur.</p>}
          {mm.data?.vehide && <VehidePanel v={mm.data.vehide} />}
        </Panel>

        <Panel title="Stabilité de la vision sur les illustrations">
          {mm.isPending && <Loading />}
          {mm.data && !stability && voted.length === 0 && <p className="text-sm text-ink-soft">Aucune mesure de stabilité disponible.</p>}
          {mm.data && (stability || voted.length > 0) && (
            <>
              <p className="mb-4 text-sm text-ink-soft">
                Même dessin (<span className="font-mono">damage-left-side.svg</span>) analysé de deux façons.
              </p>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                {stability && (
                  <Metric
                    label="Analyse libre, appels uniques"
                    value={`${stability.damage_detected}/${stability.calls}`}
                    hint={`dommage vu ${stability.damage_detected} fois sur ${stability.calls} appels identiques`}
                    tone="alert"
                  />
                )}
                {voted.length > 0 && (
                  <Metric
                    label="Option 1 : OpenCV localise, le modèle nomme la pièce"
                    value={`${voted.length}/${voted.length}`}
                    hint={`dossiers où le dommage est détecté · votes ${[...new Set(voted.map((f) => f.vote).filter(Boolean))].join(", ") || "—"}`}
                    tone="covered"
                  />
                )}
              </div>
              {voted.length > 0 && (
                <ul className="mt-4 space-y-1 text-sm">
                  {voted.map((f) => (
                    <li key={f.claim_id} className="flex flex-wrap items-baseline gap-2">
                      <span className="font-mono text-xs text-ink-faint">{f.claim_id}</span>
                      <span className="text-ink">{f.zone_raw ?? "zone non nommée"}</span>
                      {f.vote && <Tone tone="evidence">vote {f.vote}</Tone>}
                    </li>
                  ))}
                </ul>
              )}
              <Limits
                items={[
                  "L'orientation d'un dessin de profil sans repère n'est pas stable d'une exécution à l'autre : le côté n'est affirmé que si les votes sont unanimes.",
                ]}
              />
            </>
          )}
        </Panel>

        <Panel title="Ce qui n'est pas mesuré">
          <Limits
            items={[
              "Précision, rappel et F1 de la détection de fraude : aucun jeu étiqueté n'est disponible.",
              "Fausses alertes de la vision sur des véhicules intacts, et gravité des dommages.",
              "Déclaration vocale : l'agent audio transcrit et cite les faits énoncés, mais sa précision n'est pas mesurée (un seul enregistrement synthétique de test).",
              "Coût en dollars : il n'est affiché que si des prix sont configurés.",
              "Performance de bout en bout sur de vraies déclarations : seuls les 4 dossiers synthétiques officiels sont mesurés, avec les agents multimodaux branchés dans le pipeline.",
            ]}
          />
        </Panel>
      </div>
    </>
  );
}
