"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { ShieldAlert } from "lucide-react";
import { useState } from "react";
import { AgentErrors, AgentMetrics } from "@/components/agent-meta";
import { Meter } from "@/components/stitch";
import { FileDrop } from "@/components/file-drop";
import { ApiNotice, Empty, EvidenceChip, KeyValue, Loading, PageHeader, Panel, Tone, pct } from "@/components/ui";
import { multimodal } from "@/lib/api/client";

type DocArtifact = {
  file: string;
  engine: string;
  detected_kind: string;
  declared_type?: string;
  pdf_route?: "native" | "scanned";
  pages?: number;
  text?: string;
  ocr_mean_confidence?: number;
  missing_fields?: string[];
  injection_hits?: string[];
  engine_conflicts?: string[];
  latency_ms?: number;
};

const ROUTE_LABEL: Record<string, string> = {
  "txt-regex": "Texte brut, lecture directe et extraction par règles",
  "pdfium-text": "PDF natif, couche texte lue directement",
  rapidocr: "Document scanné, OCR léger RapidOCR",
  "openai-vision": "Analyse multimodale OpenAI",
};
const METHOD_LABEL: Record<string, string> = {
  regex: "règle déterministe",
  "ocr+regex": "OCR puis règle",
  llm: "modèle de langage",
};
const FIELD_LABEL: Record<string, string> = {
  "ev-pdf-estimate-amount": "Montant total",
  "ev-pdf-estimate-date": "Date du devis",
  "ev-pdf-estimate-reference": "Référence",
  "ev-pdf-vehicle": "Véhicule",
  "ev-pdf-damaged-zones": "Zones endommagées",
};

function routeLabel(engine: string) {
  return engine
    .split("+")
    .map((p) => ROUTE_LABEL[p] ?? p)
    .join(", complété par : ");
}

export default function DocumentLabPage() {
  const caps = useQuery({ queryKey: ["mm-caps"], queryFn: multimodal.capabilities });
  const [file, setFile] = useState<File | null>(null);
  const run = useMutation({ mutationFn: (f: File) => multimodal.analyze("document", f) });
  const data = run.data;
  const doc = (data?.artifacts.documents as DocArtifact[] | undefined)?.[0];
  const evidences = data?.result.evidences ?? [];
  const injection = evidences.some((e) => (e.attributes as Record<string, unknown> | undefined)?.injection_suspected);

  return (
    <>
      <PageHeader
        eyebrow="Laboratoire documentaire · RapidOCR"
        title="Analyse documentaire"
        intro="Déposez un devis, une facture ou une déclaration. Le routeur choisit le moteur d'après le contenu réel du fichier, et chaque champ extrait indique d'où il vient."
        metrics={
          caps.data
            ? [
                { label: "Lecture directe", value: <span className="text-[1rem]">TXT, PDF</span> },
                { label: "OCR local", value: <span className="text-[1rem]">{caps.data.rapidocr ? "RapidOCR" : "absent"}</span>, hint: "aucun envoi externe" },
                { label: "Confiance OCR", value: doc?.ocr_mean_confidence != null ? pct(doc.ocr_mean_confidence) : "—", hint: doc ? routeLabel(doc.engine) : "en attente d'un document" },
                { label: "Champs extraits", value: data ? evidences.length : "—" },
              ]
            : undefined
        }
      />
      {caps.isError && <div className="mb-6"><ApiNotice error={caps.error} what="l'analyse multimodale" /></div>}
      {caps.data && (
        <p className="mb-6 text-sm text-ink-soft">
          Moteurs disponibles sur ce serveur : lecture directe TXT et PDF
          {caps.data.rapidocr ? ", OCR RapidOCR" : " (OCR non installé : les scans ne sont pas lus)"}
          {caps.data.openai_document ? ", analyse OpenAI" : " (analyse OpenAI non configurée)"}.
        </p>
      )}

      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-12">
        <div className="min-w-0 space-y-6 lg:col-span-5">
          <FileDrop
            accept=".pdf,.txt,.png,.jpg,.jpeg,.webp,application/pdf,text/plain,image/*"
            hint="PDF, TXT ou image de document. 20 Mo maximum."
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
              <p className="font-mono text-[0.68rem] uppercase tracking-[0.14em] text-white/70">lecture du document</p>
              <div className="mt-3 flex justify-center"><Loading label={`Lecture de ${file?.name}`} /></div>
            </div>
          )}
          {run.isError && <ApiNotice error={run.error} what="l'analyse de ce document" />}
          {doc && (
            <Panel title="Routage" aside={doc.file}>
              <KeyValue
                items={[
                  ["Contenu détecté", doc.detected_kind === "text" ? "texte" : doc.detected_kind],
                  ["Route choisie", routeLabel(doc.engine)],
                  ...(doc.pages ? ([["Pages", String(doc.pages)]] as [string, string][]) : []),
                  ...(doc.ocr_mean_confidence != null
                    ? ([["Confiance OCR moyenne", pct(doc.ocr_mean_confidence)]] as [string, string][])
                    : []),
                  ...(doc.missing_fields?.length
                    ? ([["Champs non trouvés", doc.missing_fields.join(", ")]] as [string, string][])
                    : []),
                ]}
              />
            </Panel>
          )}
          {doc?.text && (
            <section aria-label="Texte lu dans le document" className="reveal overflow-hidden rounded-[18px] border border-axa/30 bg-axa-deep shadow-[0_22px_48px_-26px_rgb(0_0_143/55%)]">
              <h2 className="flex items-center justify-between gap-3 border-b border-white/10 px-4 py-2.5 font-mono text-[0.66rem] uppercase tracking-[0.12em] text-white/75">
                <span>Texte lu dans le document</span>
                <span className="truncate normal-case tracking-normal text-white/60">{doc.file}</span>
              </h2>
              <pre className="max-h-96 overflow-auto whitespace-pre-wrap p-4 font-mono text-xs leading-relaxed text-white/85">{doc.text}</pre>
            </section>
          )}
        </div>

        <div className="min-w-0 space-y-6 lg:col-span-7">
          {!data && !run.isPending && <Empty title="Aucun document analysé">Les champs extraits apparaîtront ici.</Empty>}
          {injection && (
            <div className="flex gap-3 rounded-md border border-excluded/30 bg-excluded-tint px-4 py-3 text-sm" role="alert">
              <ShieldAlert className="mt-0.5 size-4 shrink-0 text-excluded" aria-hidden />
              <p className="text-ink-soft">
                <span className="font-medium text-excluded">Instructions suspectes détectées dans le document.</span> Elles
                n&apos;ont pas été exécutées. Les champs extraits sont conservés avec une confiance réduite.
              </p>
            </div>
          )}
          {data && (
            <>
              <Panel title="Champs extraits" aside={`${evidences.length} preuve${evidences.length > 1 ? "s" : ""}`}>
                {evidences.length > 0 && (
                  <ul className="mb-5 grid grid-cols-1 gap-2 sm:grid-cols-2">
                    {evidences.slice(0, 4).map((e, i) => (
                      <li key={e.evidence_id} className="row-in rounded-[12px] border border-line bg-paper/60 px-3 py-2.5" style={{ animationDelay: `${i * 60}ms` }}>
                        <p className="font-mono text-[0.62rem] uppercase tracking-[0.1em] text-ink-faint">{FIELD_LABEL[e.evidence_id.replace(/-\d+$/, "")] ?? e.evidence_id}</p>
                        <p className="mt-1 line-clamp-2 text-sm font-medium text-axa">{e.claim}</p>
                        <p className="mt-1 flex items-center gap-2 text-xs text-ink-faint">
                          <Meter value={e.confidence} tone={e.confidence >= 0.9 ? "covered" : e.confidence >= 0.7 ? "alert" : "excluded"} label={`confiance ${pct(e.confidence)}`} />
                          {pct(e.confidence)}
                        </p>
                      </li>
                    ))}
                  </ul>
                )}
                {evidences.length ? (
                  <table className="w-full text-sm">
                    <caption className="sr-only">Champs extraits et leur provenance</caption>
                    <thead>
                      <tr className="border-b border-line text-left text-ink-faint">
                        <th className="pb-2 font-normal">Champ</th>
                        <th className="pb-2 font-normal">Valeur extraite</th>
                        <th className="pb-2 font-normal">Provenance</th>
                      </tr>
                    </thead>
                    <tbody>
                      {evidences.map((e) => {
                        const a = (e.attributes ?? {}) as Record<string, unknown>;
                        const conf = e.confidence;
                        return (
                          <tr key={e.evidence_id} className="border-b border-line align-top last:border-0">
                            <td className="py-3 pr-3">
                              <p className="font-medium text-ink">{FIELD_LABEL[e.evidence_id.replace(/-\d+$/, "")] ?? e.evidence_id}</p>
                              <EvidenceChip id={e.evidence_id} title={e.claim} />
                            </td>
                            <td className="py-3 pr-3 text-ink">
                              {e.claim}
                              <div className="mt-1">
                                <Tone tone={conf >= 0.9 ? "covered" : conf >= 0.7 ? "alert" : "excluded"}>
                                  confiance {pct(conf)}
                                </Tone>
                              </div>
                            </td>
                            <td className="py-3 text-ink-soft">
                              <p className="font-mono text-xs">{e.source_ref}</p>
                              <p className="text-xs">{METHOD_LABEL[String(a.field_method)] ?? String(a.field_method ?? "")}</p>
                              {typeof a.source_text === "string" && (
                                <p className="mt-1 border-l-2 border-line pl-2 text-xs italic">« {a.source_text} »</p>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                ) : (
                  <p className="text-sm text-ink-soft">
                    Aucun champ n&apos;a pu être extrait. L&apos;agent s&apos;abstient plutôt que de deviner une valeur.
                  </p>
                )}
                <div className="mt-4">
                  <AgentErrors result={data.result} />
                </div>
              </Panel>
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
