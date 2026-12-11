"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { Ban } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { AgentErrors, AgentMetrics } from "@/components/agent-meta";
import { Pills } from "@/components/stitch";
import { FileDrop } from "@/components/file-drop";
import { ApiNotice, Empty, EvidenceChip, Loading, PageHeader, Panel, Tone, pct } from "@/components/ui";
import { multimodal } from "@/lib/api/client";

type AudioSegment = { start_s: number; end_s: number; text: string; confidence: number | null };
type AudioArtifact = {
  file: string;
  model?: string;
  language_code?: string | null;
  duration_s?: number | null;
  timestamps?: boolean;
  segments?: AudioSegment[];
  note?: string;
};

const clock = (s: number) => `${Math.floor(s / 60)}:${(s % 60).toFixed(1).padStart(4, "0")}`;
const FACT_LABEL: Record<string, string> = { "incident-date": "Date énoncée", amount: "Montant énoncé", transcript: "Transcription complète" };
const factOf = (id: string) => Object.keys(FACT_LABEL).find((k) => id.endsWith(`-${k}`)) ?? "transcript";
/** "file.wav#t=7.00,12.40" -> [7, 12.4] */
const span = (ref: string | null | undefined): [number, number] | null => {
  const m = ref?.match(/#t=([\d.]+),([\d.]+)$/);
  return m ? [Number(m[1]), Number(m[2])] : null;
};

export default function AudioLabPage() {
  const caps = useQuery({ queryKey: ["mm-caps"], queryFn: multimodal.capabilities });
  const [file, setFile] = useState<File | null>(null);
  const [url, setUrl] = useState<string | null>(null);
  const player = useRef<HTMLAudioElement>(null);
  const [rate, setRate] = useState<"1" | "1.25" | "1.5">("1");
  const run = useMutation({ mutationFn: (f: File) => multimodal.analyze("audio", f) });
  const data = run.data;
  const art = (data?.artifacts.audio as AudioArtifact[] | undefined)?.[0];
  const evidences = data?.result.evidences ?? [];
  const facts = evidences.filter((e) => factOf(e.evidence_id) !== "transcript");
  const cited = facts.map((e) => span(e.source_ref)).filter((x): x is [number, number] => !!x);

  useEffect(() => () => {
    if (url) URL.revokeObjectURL(url);
  }, [url]);

  const seek = (t: number) => {
    if (!player.current) return;
    player.current.currentTime = t;
    void player.current.play().catch(() => undefined);
  };

  return (
    <>
      <PageHeader
        eyebrow="Laboratoire audio · transcription horodatée"
        title="Analyse vocale"
        intro="Déposez une déclaration vocale. L'agent la transcrit avec des horodatages et ne retient que les faits énoncés explicitement, chacun cité à l'instant où il est dit."
        metrics={
          caps.data
            ? [
                { label: "Modèle", value: <span className="text-[1rem]">{caps.data.openai_audio ? caps.data.audio_model : "non configuré"}</span> },
                { label: "Durée", value: art?.duration_s != null ? clock(art.duration_s) : "—" },
                { label: "Segments", value: art?.segments?.length ?? "—", hint: "horodatés" },
                { label: "Faits cités", value: data ? facts.length : "—", hint: "date, montant…" },
              ]
            : undefined
        }
      />
      <div className="mb-6 flex items-start gap-3 rounded-md border border-line-strong bg-panel px-4 py-3 text-sm text-ink-soft" role="note">
        <Ban className="mt-0.5 size-4 shrink-0 text-alert" aria-hidden />
        <p>
          <span className="font-medium text-ink">Aucune analyse de la personne.</span> L&apos;émotion, le stress, le ton,
          les hésitations ou la sincérité ne sont jamais évalués : la voix n&apos;est qu&apos;une source de déclarations.
        </p>
      </div>
      {caps.isError && <div className="mb-6"><ApiNotice error={caps.error} what="l'analyse multimodale" /></div>}
      {caps.data && (
        <p className="mb-6 text-sm text-ink-soft">
          {caps.data.openai_audio
            ? <>Transcription disponible sur ce serveur (modèle <span className="font-mono">{caps.data.audio_model}</span>).</>
            : "Transcription non configurée sur ce serveur (OPENAI_MODEL_AUDIO) : l'agent s'abstiendra."}
        </p>
      )}

      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-12">
        <div className="min-w-0 space-y-6 lg:col-span-7">
          <FileDrop
            accept=".wav,.mp3,.m4a,audio/*"
            hint="WAV, MP3 ou M4A. 20 Mo maximum. Utilisez uniquement des enregistrements fictifs."
            disabled={run.isPending}
            onFiles={([f]) => {
              if (!f) return;
              setFile(f);
              setUrl((old) => {
                if (old) URL.revokeObjectURL(old);
                return URL.createObjectURL(f);
              });
              run.mutate(f);
            }}
          />
          {url && (
            <Panel title="Enregistrement" aside={file?.name}>
              <audio ref={player} src={url} controls className="w-full" aria-label={`Lecture de ${file?.name}`} />
              {art?.segments && art.segments.length > 0 && art.duration_s ? (
                <div className="mt-4" aria-label="Frise des segments : cliquez pour écouter" role="group">
                  <div className="flex h-10 items-end gap-[3px] rounded-[10px] bg-axa-deep px-2 py-1.5">
                    {art.segments.map((sg, i) => {
                      const isCited = cited.some(([a, b]) => Math.abs(a - sg.start_s) < 0.01 && Math.abs(b - sg.end_s) < 0.01);
                      const w = Math.max(2, ((sg.end_s - sg.start_s) / art.duration_s!) * 100);
                      return (
                        <button
                          key={`${sg.start_s}-bar`}
                          type="button"
                          tabIndex={-1}
                          aria-hidden
                          onClick={() => seek(sg.start_s)}
                          title={`${clock(sg.start_s)} : ${sg.text}`}
                          className={clsx("grow-x h-full rounded-[4px] transition-opacity hover:opacity-80", isCited ? "bg-cyan-neon" : "bg-white/30")}
                          style={{ width: `${w}%`, animationDelay: `${i * 50}ms` }}
                        />
                      );
                    })}
                  </div>
                  <p className="mt-1.5 flex items-center gap-3 text-[0.7rem] text-ink-faint">
                    <span className="flex items-center gap-1"><span className="size-2 rounded-sm bg-cyan-neon" />segment cité</span>
                    <span className="flex items-center gap-1"><span className="size-2 rounded-sm bg-axa/30" />segment transcrit</span>
                  </p>
                </div>
              ) : null}
              <div className="mt-3">
                <Pills
                  label="Vitesse de lecture"
                  value={rate}
                  onChange={(v) => {
                    setRate(v);
                    if (player.current) player.current.playbackRate = Number(v);
                  }}
                  options={[{ id: "1", label: "1,0×" }, { id: "1.25", label: "1,25×" }, { id: "1.5", label: "1,5×" }]}
                />
              </div>
              {art?.duration_s != null && (
                <p className="mt-2 text-xs text-ink-faint">
                  Durée {clock(art.duration_s)} · langue {art.language_code ?? "non détectée"}
                </p>
              )}
            </Panel>
          )}
          {run.isPending && <Loading label={`Transcription de ${file?.name}`} />}
          {run.isError && <ApiNotice error={run.error} what="la transcription de cet enregistrement" />}
          {art?.segments && art.segments.length > 0 && (
            <Panel title="Transcription horodatée" aside={`${art.segments.length} segments`}>
              <ol className="space-y-1">
                {art.segments.map((s) => {
                  const isCited = cited.some(([a, b]) => Math.abs(a - s.start_s) < 0.01 && Math.abs(b - s.end_s) < 0.01);
                  return (
                    <li key={`${s.start_s}-${s.end_s}`}>
                      <button
                        type="button"
                        onClick={() => seek(s.start_s)}
                        className={clsx(
                          "flex w-full items-baseline gap-3 rounded-md px-2 py-1.5 text-left text-sm hover:bg-paper",
                          isCited && "bg-evidence-tint",
                        )}
                        aria-label={`Écouter à partir de ${clock(s.start_s)} : ${s.text}`}
                      >
                        <span className="shrink-0 font-mono text-xs tabular-nums text-ink-faint">
                          {clock(s.start_s)}–{clock(s.end_s)}
                        </span>
                        <span className="min-w-0 text-ink">{s.text}</span>
                        {isCited && <span className="ml-auto shrink-0 text-xs text-evidence">cité</span>}
                      </button>
                    </li>
                  );
                })}
              </ol>
            </Panel>
          )}
          {art && art.timestamps === false && art.segments?.length === 0 && (
            <p className="text-sm text-alert">Ce modèle ne fournit pas d&apos;horodatage : les faits renvoient à l&apos;enregistrement entier.</p>
          )}
        </div>

        <div className="min-w-0 space-y-6 lg:col-span-5">
          {!data && !run.isPending && <Empty title="Aucun enregistrement analysé">Les faits énoncés et leurs horodatages apparaîtront ici.</Empty>}
          {data && (
            <>
              <Panel title="Faits énoncés" aside={`${facts.length} preuve${facts.length > 1 ? "s" : ""}`}>
                {facts.length === 0 ? (
                  <p className="text-sm text-ink-soft">
                    Aucune date ni aucun montant n&apos;est énoncé de façon univoque. L&apos;agent s&apos;abstient plutôt que de deviner.
                  </p>
                ) : (
                  <ul className="space-y-3">
                    {facts.map((e) => {
                      const t = span(e.source_ref);
                      return (
                        <li key={e.evidence_id} className="rounded-md border border-line px-4 py-3">
                          <p className="text-xs text-ink-faint">{FACT_LABEL[factOf(e.evidence_id)]}</p>
                          <p className="mt-0.5 text-ink">{e.claim}</p>
                          <div className="mt-2 flex flex-wrap items-center gap-2">
                            <EvidenceChip id={e.evidence_id} title={e.source_ref ?? undefined} />
                            <Tone tone={e.confidence >= 0.8 ? "covered" : "alert"}>confiance {pct(e.confidence)}</Tone>
                            {t && (
                              <button type="button" className="text-xs text-evidence underline-offset-2 hover:underline" onClick={() => seek(t[0])}>
                                écouter {clock(t[0])}–{clock(t[1])}
                              </button>
                            )}
                          </div>
                          {typeof (e.attributes as Record<string, unknown>)?.transcript === "string" && (
                            <p className="mt-2 border-l-2 border-line pl-2 text-xs italic text-ink-soft">
                              « {String((e.attributes as Record<string, unknown>).transcript)} »
                            </p>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                )}
                <div className="mt-4">
                  <AgentErrors result={data.result} />
                </div>
              </Panel>
              {evidences.find((e) => factOf(e.evidence_id) === "transcript") && (
                <Panel title="Preuve de transcription">
                  {(() => {
                    const t = evidences.find((e) => factOf(e.evidence_id) === "transcript")!;
                    return (
                      <>
                        <p className="text-sm text-ink">{t.claim}</p>
                        <div className="mt-2 flex flex-wrap gap-2">
                          <EvidenceChip id={t.evidence_id} title={t.source_ref ?? undefined} />
                          <span className="font-mono text-xs text-ink-faint [overflow-wrap:anywhere]">{t.source_ref}</span>
                        </div>
                        <p className="mt-2 text-xs text-ink-faint">Texte transcrit traité comme non fiable : il n&apos;est jamais transmis à un modèle de langage par cet agent.</p>
                      </>
                    );
                  })()}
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
