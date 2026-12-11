"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { useState } from "react";
import { AgentErrors, AgentMetrics } from "@/components/agent-meta";
import { FileDrop } from "@/components/file-drop";
import { ApiNotice, Empty, EvidenceChip, KeyValue, Loading, PageHeader, Panel, Tone, pct } from "@/components/ui";
import { multimodal, type AnalyzeResponse, type Evidence } from "@/lib/api/client";

const ZONE_FR: Record<string, string> = {
  front_bumper: "Pare-chocs avant",
  rear_bumper: "Pare-chocs arrière",
  left_front_door: "Portière avant gauche",
  left_rear_door: "Portière arrière gauche",
  right_front_door: "Portière avant droite",
  right_rear_door: "Portière arrière droite",
  hood: "Capot",
  roof: "Toit",
  trunk: "Coffre",
  windshield: "Pare-brise",
  other: "Autre pièce",
  unknown: "Pièce non identifiée",
};
const SEVERITY: Record<string, { label: string; tone: "covered" | "alert" | "excluded" | "neutral" }> = {
  none: { label: "Aucun dommage", tone: "covered" },
  minor: { label: "Léger", tone: "alert" },
  moderate: { label: "Modéré", tone: "alert" },
  severe: { label: "Important", tone: "excluded" },
  unknown: { label: "Indéterminée", tone: "neutral" },
};
const METHOD: Record<string, string> = {
  opencv: "Heuristique OpenCV seule",
  "openai-vision": "Modèle de vision OpenAI",
  "openai-vision+opencv": "OpenAI et OpenCV concordants",
};

type ImageArtifact = {
  quality?: { sharpness: number; brightness: number; contrast: number; issues: string[]; is_illustration: boolean };
  svg_sanitized?: { removed_elements: Record<string, number>; removed_text_chars: number; removed_attributes: number };
  opencv?: { applicable: boolean; reason: string };
  vlm_note?: string;
};

function Overlay({ evidence }: { evidence: Evidence[] }) {
  const boxes = evidence.flatMap((e) => {
    const a = e.attributes ?? {};
    const bbox = a.bbox_normalized as number[] | undefined;
    const mask = a.mask_polygon_normalized as number[][] | undefined;
    return bbox ? [{ id: e.evidence_id, bbox, mask }] : [];
  });
  if (!boxes.length) return null;
  return (
    <svg viewBox="0 0 1 1" preserveAspectRatio="none" className="pointer-events-none absolute inset-0 size-full" aria-hidden>
      {boxes.map(({ id, bbox, mask }) => (
        <g key={id}>
          {mask && <polygon className="overlay-mask" points={mask.map((p) => p.join(",")).join(" ")} />}
          <rect className="overlay-box" x={bbox[0]} y={bbox[1]} width={bbox[2] - bbox[0]} height={bbox[3] - bbox[1]} />
        </g>
      ))}
    </svg>
  );
}

function Finding({ e }: { e: Evidence }) {
  const a = (e.attributes ?? {}) as Record<string, unknown>;
  const sev = SEVERITY[String(a.severity ?? "unknown")] ?? SEVERITY.unknown;
  const zone = String(a.zone ?? "");
  return (
    <li className="space-y-3 border-b border-line pb-4 last:border-0 last:pb-0">
      <div className="flex flex-wrap items-center gap-2">
        <EvidenceChip id={e.evidence_id} title={e.source_ref ?? undefined} />
        <Tone tone={sev.tone}>{sev.label}</Tone>
        <span className="text-sm text-ink-faint">confiance {pct(e.confidence)}</span>
      </div>
      <p className="text-ink">{e.claim}</p>
      <KeyValue
        items={[
          ...(zone ? ([["Pièce", `${ZONE_FR[zone] ?? zone}${a.zone_raw ? ` (${a.zone_raw})` : ""}`]] as [string, string][]) : []),
          ...(a.damage_type ? ([["Type de dommage", String(a.damage_type)]] as [string, string][]) : []),
          ["Méthode", METHOD[String(a.analysis_method)] ?? String(a.analysis_method ?? "—")],
          ...(a.damage_area_ratio != null
            ? ([["Surface endommagée", `${pct(Number(a.damage_area_ratio))} du véhicule`]] as [string, string][])
            : []),
          ...(a.uncertainty ? ([["Incertitude", String(a.uncertainty)]] as [string, string][]) : []),
          ["Référence", <span key="r" className="font-mono text-xs">{e.source_ref}</span>],
        ]}
      />
    </li>
  );
}

export default function VisionLabPage() {
  const caps = useQuery({ queryKey: ["mm-caps"], queryFn: multimodal.capabilities });
  const [file, setFile] = useState<File | null>(null);
  const run = useMutation({ mutationFn: (f: File) => multimodal.analyze("vision", f) });
  const data: AnalyzeResponse | undefined = run.data;
  const image = (data?.artifacts.images as ImageArtifact[] | undefined)?.[0];
  const evidences = data?.result.evidences ?? [];

  return (
    <>
      <PageHeader
        eyebrow="Laboratoire Vision IA · analyse des dommages"
        title="Analyse visuelle des dommages"
        intro="Déposez une photo ou une illustration du véhicule. L'agent contrôle la qualité, localise les dommages et produit des preuves citables. Le texte contenu dans un SVG est retiré avant l'analyse."
        metrics={
          caps.data
            ? [
                { label: "Localisation", value: <span className="text-[1rem]">OpenCV</span>, hint: "masque mesuré" },
                { label: "Modèle", value: <span className="text-[1rem]">{caps.data.vision_model ?? "désactivé"}</span>, hint: "nomme la pièce" },
                { label: "Votes", value: caps.data.openai_vision ? caps.data.vlm_votes : "—", hint: "côté retenu si unanimes" },
                { label: "Résultat", value: data ? evidences.length : "—", hint: data ? "preuves produites" : "en attente d'une image" },
              ]
            : undefined
        }
      />

      {caps.isError && <div className="mb-6"><ApiNotice error={caps.error} what="l'analyse multimodale" /></div>}
      {caps.data && !caps.data.openai_vision && (
        <p className="mb-6 rounded-md border border-alert/30 bg-alert-tint px-4 py-3 text-sm text-ink-soft">
          Le modèle de vision OpenAI n&apos;est pas configuré sur ce serveur. Seule l&apos;heuristique OpenCV s&apos;exécute : elle
          localise les dommages sur les illustrations, mais ne nomme pas la pièce et ne traite pas les photographies.
        </p>
      )}

      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-12">
        <div className="min-w-0 space-y-6 lg:col-span-7">
          <FileDrop
            accept=".svg,.png,.jpg,.jpeg,.webp,image/*"
            hint="SVG, PNG, JPEG ou WebP. 20 Mo maximum."
            disabled={run.isPending}
            onFiles={([f]) => {
              if (!f) return;
              setFile(f);
              run.mutate(f);
            }}
          />
          {run.isPending && (
            <div className="relative overflow-hidden rounded-[18px] border border-axa/30 bg-axa-deep px-5 py-10 text-center text-white">
              <span aria-hidden className="scan-line pointer-events-none absolute inset-x-0 h-0.5 bg-[linear-gradient(90deg,transparent,#00b4d8,transparent)]" />
              <p className="font-mono text-[0.68rem] uppercase tracking-[0.14em] text-white/70">capteur optique · analyse en cours</p>
              <div className="mt-3 flex justify-center text-white"><Loading label={`Analyse de ${file?.name}`} /></div>
            </div>
          )}
          {run.isError && <ApiNotice error={run.error} what="l'analyse de cette image" />}
          {data && (
            <figure className="reveal overflow-hidden rounded-[18px] border border-axa/30 bg-axa-deep shadow-[0_22px_48px_-26px_rgb(0_0_143/55%)]">
              <p className="flex items-center justify-between px-4 py-2 font-mono text-[0.62rem] uppercase tracking-[0.14em] text-white/70">
                <span>Capteur optique · {data.detected_kind}</span>
                <span className="flex items-center gap-1.5"><span className="size-1.5 rounded-full bg-cyan-neon" />analysé</span>
              </p>
              {data.preview_png_base64 ? (
                <div className="relative">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={`data:image/png;base64,${data.preview_png_base64}`}
                    alt={`Image analysée : ${data.filename}`}
                    className="block h-auto w-full"
                  />
                  <Overlay evidence={evidences} />
                </div>
              ) : (
                <p className="p-5 text-sm text-ink-faint">Aperçu indisponible pour ce fichier.</p>
              )}
              <figcaption className="flex flex-wrap gap-x-5 gap-y-1 border-t border-white/10 bg-panel px-4 py-2.5 text-xs text-ink-soft">
                <span>{data.filename}</span>
                <span className="flex items-center gap-1.5">
                  <span className="inline-block size-2.5 border-2 border-alert" aria-hidden /> zone de dommage
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="inline-block size-2.5 border border-dashed border-evidence bg-evidence-tint" aria-hidden />{" "}
                  masque mesuré
                </span>
              </figcaption>
            </figure>
          )}
        </div>

        <div className="min-w-0 space-y-6 lg:col-span-5">
          {!data && !run.isPending && (
            <Empty title="Aucune image analysée">Les constats et leurs preuves apparaîtront ici.</Empty>
          )}
          {data && (
            <>
              <Panel title="Constats" aside={`${evidences.length} preuve${evidences.length > 1 ? "s" : ""}`}>
                {evidences.length ? (
                  <ul className="space-y-4">
                    {evidences.map((e) => (
                      <Finding key={e.evidence_id} e={e} />
                    ))}
                  </ul>
                ) : (
                  <p className="text-sm text-ink-soft">L&apos;agent n&apos;a produit aucune preuve pour cette image.</p>
                )}
                <div className="mt-4">
                  <AgentErrors result={data.result} />
                </div>
              </Panel>

              {image?.quality && (
                <Panel title="Qualité de l'image">
                  <KeyValue
                    items={[
                      ["Netteté", image.quality.sharpness.toFixed(0)],
                      ["Luminosité", image.quality.brightness.toFixed(0)],
                      ["Contraste", image.quality.contrast.toFixed(0)],
                      ["Nature", image.quality.is_illustration ? "Illustration (aplats de couleur)" : "Photographie"],
                      [
                        "Problèmes",
                        image.quality.issues.length ? (
                          <span className={clsx("text-alert")}>{image.quality.issues.join(", ")}</span>
                        ) : (
                          "aucun"
                        ),
                      ],
                    ]}
                  />
                </Panel>
              )}

              {image?.svg_sanitized && (
                <Panel title="Nettoyage du SVG">
                  <p className="mb-3 text-sm text-ink-soft">
                    Le texte et le contenu actif sont retirés avant l&apos;analyse, pour que le résultat ne dépende que du
                    dessin.
                  </p>
                  <KeyValue
                    items={[
                      [
                        "Éléments retirés",
                        Object.entries(image.svg_sanitized.removed_elements)
                          .map(([k, v]) => `${k} × ${v}`)
                          .join(", ") || "aucun",
                      ],
                      ["Caractères de texte retirés", String(image.svg_sanitized.removed_text_chars)],
                      ["Attributs retirés", String(image.svg_sanitized.removed_attributes)],
                    ]}
                  />
                </Panel>
              )}

              <Panel title="Exécution de l'agent">
                <AgentMetrics result={data.result} engines={data.artifacts.engines_tried as string[] | undefined} />
              </Panel>
            </>
          )}
        </div>
      </div>
    </>
  );
}
