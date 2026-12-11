"use client";

import { useRef, useState } from "react";

import { sendLaterFile, type ClaimOut, type TrackOut } from "./api";
import { useI18n } from "./i18n";
import { CheckIcon, Notice, Spinner, UploadBar } from "./ui";

export type TrackFile = TrackOut["files"][number];

/** The portal slot of a stored file: 'data/uploads/CLM-1/whole_car.jpg' -> 'whole_car'. */
export function slotOf(path: string): string | null {
  const name = path.split("/").pop() ?? path;
  const stem = name.replace(/\.[^.]+$/, "");
  return stem || null;
}

/** The files of a claim just sent, in the shape the tracking page uses. */
export function filesOf(claim: ClaimOut): TrackFile[] {
  return claim.attachments.map((a) => ({
    slot: slotOf(a.path),
    name: a.path.split("/").pop() ?? a.path,
    readable: a.quality === "ok",
    note: a.note,
  }));
}

/** The name of a slot in the customer's language ('whole_car' -> 'The whole car'). */
export function useSlotName() {
  const { t } = useI18n();
  return (slot: string | null, fallback: string) =>
    (slot && (t.photoSlots[slot]?.title ?? t.docRows[slot]?.title ?? (slot === "voice_statement" ? t.notes.voice : null))) || fallback;
}

/** The slot each missing document is sent to. */
const MISSING_SLOT: Record<string, string> = { damage_photo: "damage_closeup", repair_estimate: "repair_estimate" };
/** Documents that can always come later (step 4 says so): offered until one is sent. */
const LATER_DOCS = ["constat", "garage_invoice"];

type ItemState = "done" | "active" | "todo" | "skipped";

function CheckDot({ state }: { state: ItemState }) {
  return (
    <span className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full ${
      state === "done" ? "bg-ok text-white" : state === "active" ? "border-2 border-brand bg-surface" : "border-2 border-line-2 bg-surface"}`}>
      {state === "done" && <CheckIcon className="h-3.5 w-3.5" />}
      {state === "active" && <span className="h-2.5 w-2.5 rounded-full bg-brand motion-safe:animate-pulse" />}
      {state === "skipped" && <span className="h-[2px] w-2.5 rounded-full bg-ink-3" />}
    </span>
  );
}

/** One line of the timeline: done (check), now (filled dot), later (empty circle) or not needed (dash). */
function TimelineItem({ state, title, text, last }: { state: ItemState; title: string; text: string; last?: boolean }) {
  const { t } = useI18n();
  return (
    <li className="relative flex gap-4 pb-7 last:pb-0" aria-current={state === "active" ? "step" : undefined}>
      {!last && <span aria-hidden className={`absolute left-[13px] top-8 h-[calc(100%-34px)] w-[2px] ${state === "done" || state === "skipped" ? "bg-ok/40" : "bg-line"}`} />}
      <CheckDot state={state} />
      <div className="pt-0.5">
        <div className={`text-[16px] font-semibold ${state === "todo" || state === "skipped" ? "text-ink-3" : "text-ink"}`}>
          {title}<span className="sr-only"> ({t.stepState[state === "active" ? "current" : state]})</span>
        </div>
        <div className="mt-0.5 text-[14.5px] leading-snug text-ink-2">{text}</div>
      </div>
    </li>
  );
}

const ORDER: TrackOut["stage"][] = ["received", "reviewing", "expert", "decided"];

/**
 * Where the claim is: Received -> Being reviewed -> Expert assigned -> Decision, the current stage highlighted.
 * The expert stage shows as not needed when the claim was decided without one.
 */
export function Timeline({ track, files }: {
  track: Pick<TrackOut, "stage" | "by_person" | "expert" | "expert_assigned" | "outcome" | "amount_eur">;
  files: TrackFile[];
}) {
  const { t, money } = useI18n();
  const at = ORDER.indexOf(track.stage);
  const state = (n: number): ItemState => (at === n ? "active" : at > n ? "done" : "todo");
  const unreadable = files.filter((f) => !f.readable).length;
  const filesText = files.length === 0 ? t.filesNone : unreadable === 0 ? t.filesOk(files.length) : t.filesSome(files.length, unreadable);
  const decided = track.stage === "decided";
  const expertState: ItemState = decided ? (track.expert_assigned ? "done" : "skipped") : state(2);
  const expertText = expertState === "active" ? t.timelineExpertNow(track.expert)
    : expertState === "done" ? t.timelineExpertDone : expertState === "skipped" ? t.timelineExpertSkipped : t.timelineExpertTodo;
  const decision = track.stage === "expert" ? t.timelineDecisionAfterExpert : !decided ? t.timelineDecisionText
    : track.outcome === "not_covered" ? t.decisionNotCovered : t.decisionCovered(track.amount_eur != null ? money(track.amount_eur) : null);
  return (
    <ol className="rounded-[var(--radius-card)] border border-line bg-surface px-5 py-6 sm:px-6">
      <TimelineItem state={state(0)} title={t.timelineReceived} text={filesText} />
      <TimelineItem state={state(1)} title={t.timelineChecking}
                    text={track.by_person ? t.timelineAdvisorText : t.timelineCheckingText} />
      <TimelineItem state={expertState} title={t.timelineExpert} text={expertText} />
      <TimelineItem state={decided ? "done" : "todo"} title={t.timelineDecision} text={decision} last />
    </ol>
  );
}

/** The files the claim holds, each with a full bar: received and readable, or received but to replace. */
export function ReceivedFiles({ files }: { files: TrackFile[] }) {
  const { t } = useI18n();
  const slotName = useSlotName();
  return (
    <ul className="divide-y divide-line overflow-hidden rounded-[var(--radius-card)] border border-line bg-surface">
      {files.map((f) => (
        <li key={f.name} className="flex items-center gap-3 px-5 py-3.5">
          <span aria-hidden className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full ${f.readable ? "bg-ok-soft text-ok" : "bg-attention text-white"}`}>
            {f.readable ? <CheckIcon className="h-3.5 w-3.5" /> : <span className="text-[12px] font-bold">!</span>}
          </span>
          <span className="min-w-0 flex-1">
            <span className="block text-[15.5px] font-semibold">{slotName(f.slot, f.name)}</span>
            <span className="block break-all text-[13.5px] text-ink-3">{f.name}</span>
            <UploadBar className="mt-1.5 max-w-sm" state={{ phase: f.readable ? "done" : "fix" }}
                       label={f.readable ? t.received : t.receivedFix} />
          </span>
        </li>
      ))}
    </ul>
  );
}

/**
 * The files that could not be read well and the documents still missing, each with a button to send a new
 * one. The claim is updated on the server, and `onUpdate` gets its new state.
 */
export function FilesToFix({ reference, email, files, missing, onUpdate }: {
  reference: string;
  email: string;
  files: TrackFile[];
  missing: string[];
  onUpdate: (claim: TrackOut) => void;
}) {
  const { t } = useI18n();
  const slotName = useSlotName();
  const input = useRef<HTMLInputElement>(null);
  const [target, setTarget] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [fraction, setFraction] = useState(0); // the share of the file sent
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const unreadable = files.filter((f) => !f.readable && f.slot && f.slot !== "voice_statement");
  const toAdd = missing.filter((m) => MISSING_SLOT[m]);
  const sent = new Set(files.map((f) => f.slot));
  const later = LATER_DOCS.filter((d) => !sent.has(d));
  if (!unreadable.length && !toAdd.length && !later.length && !done) return null;

  async function send(file: File) {
    if (!target) return;
    setBusy(target);
    setFraction(0);
    setError(null);
    try {
      onUpdate(await sendLaterFile(reference, email, target, file, setFraction));
      setDone(target);
    } catch (e) {
      setError(e instanceof Error ? e.message : t.uploadFailed);
    } finally {
      setBusy(null);
    }
  }
  const pick = (slot: string) => { setTarget(slot); setDone(null); input.current?.click(); };

  return (
    <div className="space-y-3">
      <input ref={input} type="file" accept="image/*,.pdf,.txt" className="hidden" tabIndex={-1} aria-hidden
             onChange={(e) => { const f = e.target.files?.[0]; if (f) void send(f); e.target.value = ""; }} />
      {unreadable.length > 0 && (
        <div className="rounded-[var(--radius-card)] border border-attention/30 bg-warn-soft px-5 py-4">
          <div className="text-[15.5px] font-semibold text-ink">{t.unreadableTitle}</div>
          <p className="mt-0.5 text-[14.5px] text-ink-2">{t.unreadableText}</p>
          <ul className="mt-3 space-y-2">
            {unreadable.map((f) => (
              <li key={f.name} className="flex flex-wrap items-center justify-between gap-3 rounded-[var(--radius-field)] bg-surface px-4 py-3">
                <span className="min-w-0 text-[15px]">
                  <span className="font-semibold text-ink">{slotName(f.slot, f.name)}</span>
                  <span className="block break-all text-[13.5px] text-ink-3">{f.name} · {t.fileUnreadable}</span>
                </span>
                <button type="button" disabled={!!busy} onClick={() => pick(f.slot!)}
                        className="inline-flex h-10 items-center gap-2 rounded-[var(--radius-field)] border border-brand px-4 text-[14.5px] font-semibold text-brand transition hover:bg-brand-soft disabled:opacity-60">
                  {busy === f.slot ? <><Spinner /> {t.replacing}</> : t.replaceFile}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      {toAdd.length > 0 && (
        <div className="rounded-[var(--radius-field)] border border-line bg-info-soft px-5 py-4 text-[15px] text-ink-2">
          <p>{t.stillMissing(toAdd.map((d) => t.missing[d] ?? d).join(` ${t.and} `))}</p>
          <div className="mt-3 flex flex-wrap gap-2">
            {toAdd.map((d) => (
              <button key={d} type="button" disabled={!!busy} onClick={() => pick(MISSING_SLOT[d])}
                      className="inline-flex h-10 items-center gap-2 rounded-[var(--radius-field)] border border-line-2 bg-surface px-4 text-[14.5px] font-semibold text-ink transition hover:bg-paper-2 disabled:opacity-60">
                {busy === MISSING_SLOT[d] ? <><Spinner /> {t.replacing}</> : `${t.addMissing}: ${t.missing[d] ?? d}`}
              </button>
            ))}
          </div>
        </div>
      )}
      {later.length > 0 && (
        <div className="rounded-[var(--radius-field)] border border-line bg-surface px-5 py-4">
          <div className="text-[15.5px] font-semibold text-ink">{t.laterDocsTitle}</div>
          <p className="mt-0.5 text-[14.5px] text-ink-2">{t.laterDocsText}</p>
          <div className="mt-3 flex flex-wrap gap-2">
            {later.map((d) => (
              <button key={d} type="button" disabled={!!busy} onClick={() => pick(d)}
                      className="inline-flex h-10 items-center gap-2 rounded-[var(--radius-field)] border border-line-2 bg-surface px-4 text-[14.5px] font-semibold text-ink transition hover:bg-paper-2 disabled:opacity-60">
                {busy === d ? <><Spinner /> {t.replacing}</> : `+ ${slotName(d, d)}`}
              </button>
            ))}
          </div>
        </div>
      )}
      {busy && (
        <UploadBar state={fraction < 1 ? { phase: "sending", fraction } : { phase: "checking" }}
                   label={`${slotName(busy, busy)} · ${fraction < 1 ? t.upSending : t.upChecking}`} />
      )}
      {done && <Notice tone="ok" live>{t.replaced}</Notice>}
      {error && <p role="alert" className="text-[14px] text-danger">{error}</p>}
    </div>
  );
}
