"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { checkPolicy, LIMITS, sendClaim, type ClaimOut, type FileCheck } from "./api";
import { forget, keep, recall } from "./device-store";
import { useCheckedFiles } from "./files";
import { LocaleProvider, useI18n } from "./i18n";
import { DocumentsStep, parseAmount, type DocSlot } from "./step-documents";
import { quickPhotoCheck } from "./photo-quality";
import { photoRejected, PHOTO_SLOTS, PhotosStep, type PhotoSlot } from "./step-photos";
import { EMPTY_POLICY, fieldId, POLICY_FIELDS, policyErrors, PolicyStep, toDayText, usePolicyLookup, type PolicyFields } from "./step-policy";
import { ReviewStep } from "./step-review";
import { SentStep } from "./step-sent";
import { MIN_STORY, StoryStep, type VoiceNote } from "./step-story";
import { Button, CheckIcon, LanguageSwitch, UploadBar, Wordmark } from "./ui";

const DRAFT_KEY = "vericlaim.claim-draft.v1";
const SENT_KEY = "vericlaim.sent-claim.v1";

/** The screens: 0 policy, 1 story, 2 photos, 3 documents, 4 check and send, 5 sent. */
const PHOTOS = 2;
const REVIEW = 4;
const LAST_PHOTO = PHOTO_SLOTS.length - 1;
const SENT = 5;

interface Draft {
  step: number; // the screen shown now
  photo: number; // on the photos screen, the photo shown (0 to 2)
  visited: number[]; // the screens the customer has opened, to show a check on the finished ones
  tried: number[]; // the screens where Continue was pressed: their errors are shown from then on
  policy: PolicyFields;
  description: string;
  amount: string;
  amountFromEstimate: boolean; // the amount was filled from the estimate (and the customer did not change it)
}

const EMPTY: Draft = { step: 0, photo: 0, visited: [0], tried: [], policy: EMPTY_POLICY, description: "", amount: "", amountFromEstimate: false };

/**
 * Read the draft saved in the browser. The files are kept apart, on the device (device-store.ts), and come back
 * on their own; a draft never reopens on the Sent screen.
 */
function readDraft(): Draft {
  try {
    const saved = JSON.parse(localStorage.getItem(DRAFT_KEY) ?? "null") as Partial<Draft> | null;
    if (!saved) return EMPTY;
    const step = Math.min(saved.step ?? 0, REVIEW);
    const visited = Array.isArray(saved.visited) ? saved.visited.filter((n) => n <= REVIEW) : [];
    const photo = Math.min(Math.max(Number(saved.photo) || 0, 0), LAST_PHOTO);
    const policy = { ...EMPTY_POLICY, ...saved.policy };
    if (!policy.dateText && policy.date) policy.dateText = toDayText(policy.date); // drafts saved before dd/mm/yyyy
    return { ...EMPTY, ...saved, policy, step, photo, visited: [...new Set([...visited, step])], tried: [] };
  } catch {
    return EMPTY;
  }
}

/** The claim sent from this device, kept so the confirmation is still there after a reload. */
function readSent(): { claim: ClaimOut; email: string } | null {
  try {
    const saved = JSON.parse(localStorage.getItem(SENT_KEY) ?? "null");
    return saved?.claim?.claim_id ? saved : null;
  } catch {
    return null;
  }
}

/** The portal, in the customer's language. */
export default function ClaimWizard() {
  return (
    <LocaleProvider>
      <Wizard />
    </LocaleProvider>
  );
}

/**
 * The whole customer portal: header, the list of steps, the current screen, and the Back / Continue bar. It
 * keeps every answer until the claim is sent.
 */
function Wizard() {
  const { t, locale } = useI18n();
  const [draft, setDraft] = useState<Draft>(readDraft);
  const [voice, setVoice] = useState<VoiceNote | null>(null);
  const [sent, setSent] = useState(readSent);
  const [sending, setSending] = useState(false);
  const [sendBytes, setSendBytes] = useState<{ fraction: number; total: number } | null>(null); // the send's progress
  const [problem, setProblem] = useState<string | null>(null);
  const [retake, setRetake] = useState<PhotoSlot[] | null>(null); // rejected photos, asking 'continue anyway?'
  const photos = useCheckedFiles<PhotoSlot>({ saveAs: "photo", quickCheck: quickPhotoCheck });
  const docs = useCheckedFiles<DocSlot>({ saveAs: "doc" });
  const policyCheck = usePolicyLookup(draft.policy.policyId, draft.policy.date);
  const heading = useRef<HTMLHeadingElement>(null);
  const firstRender = useRef(true);

  // Save the draft in the browser every time an answer changes.
  useEffect(() => {
    if (!sent) localStorage.setItem(DRAFT_KEY, JSON.stringify(draft));
  }, [draft, sent]);

  const step = sent ? SENT : draft.step;

  // The voice note is kept on the device with the files, and comes back after a reload.
  useEffect(() => {
    void recall<VoiceNote>("voice").then((kept) => kept?.blob instanceof Blob && setVoice((now) => now ?? kept));
  }, []);
  const changeVoice = (v: VoiceNote | null) => {
    setProblem(null);
    setVoice(v);
    void (v ? keep("voice", v) : forget("voice"));
  };

  // A new screen starts at the top, and its title takes the focus so a screen reader reads where we are.
  useEffect(() => {
    window.scrollTo({ top: 0 });
    if (firstRender.current) firstRender.current = false;
    else heading.current?.focus();
  }, [step]);

  /** Change some answers and keep the others. The bar's message is hidden: the customer is fixing it. */
  const update = (patch: Partial<Draft>) => {
    setProblem(null);
    setRetake(null);
    setDraft((d) => ({ ...d, ...patch }));
  };
  /** Go to another screen, remember it was opened, and hide the last message. */
  const goTo = (n: number, photo?: number) => {
    setProblem(null);
    setRetake(null);
    setDraft((d) => ({ ...d, step: n, photo: photo ?? d.photo, visited: d.visited.includes(n) ? d.visited : [...d.visited, n] }));
  };

  /** What is wrong on screen `n`, field by field (empty: nothing). */
  function errorsOf(n: number): Record<string, string> {
    if (n === 0) {
      const errors = policyErrors(draft.policy, t);
      // Only a policy we know can be claimed on.
      if (!errors.policyId && policyCheck.lookup?.result?.found === false) errors.policyId = t.policyNotFound;
      return errors;
    }
    if (n === 1) {
      const story = draft.description.trim().length;
      if (!voice && story < MIN_STORY) return { description: t.needStory };
      if (story > LIMITS.description) return { description: t.tooLong(LIMITS.description) };
    }
    if (n === 3) {
      const amount = parseAmount(draft.amount);
      if (!draft.amount.trim()) return { amount: t.needAmount };
      if (!(amount > 0)) return { amount: t.badAmount };
      if (amount > LIMITS.amountEur) return { amount: t.amountTooHigh(LIMITS.amountEur) };
    }
    return {};
  }
  /** Why screen `n` cannot be left yet, for a reason that is not one field (a check still running). */
  function waiting(n: number): string | null {
    if (n === 0 && policyCheck.checking) return t.policyStillChecking;
    if (n === PHOTOS || n === 3) {
      const files = Object.values(n === PHOTOS ? photos.files : docs.files);
      if (files.some((f) => f && !f.check && !f.error)) return n === PHOTOS ? t.waitPhotos : t.waitDocs;
      const refused = files.find((f) => f?.check?.detected_type === "unsupported");
      if (refused) return t.removeUnsupported(refused.file.name);
    }
    return null;
  }
  const shown = (n: number) => (draft.tried.includes(n) ? errorsOf(n) : {});

  /** A step gets its check once it is complete; the photos step once the 3 photos are there and none is rejected. */
  function complete(n: number): boolean {
    if (n === PHOTOS) return PHOTO_SLOTS.every((s) => photos.files[s] && !photoRejected(photos.files[s]));
    if (n >= REVIEW) return false;
    return Object.keys(errorsOf(n)).length === 0 && !waiting(n);
  }

  /** Show the errors of screen `n` and put the focus on the first wrong field. */
  function showErrors(n: number, errors: Record<string, string>) {
    const count = Object.keys(errors).length;
    setDraft((d) => ({ ...d, tried: d.tried.includes(n) ? d.tried : [...d.tried, n] }));
    setProblem(t.fixFields(count));
    const order: string[] = n === 0 ? [...POLICY_FIELDS] : Object.keys(errors);
    const first = order.find((f) => errors[f]);
    if (first) setTimeout(() => document.getElementById(fieldId(first))?.focus(), 0);
  }

  /** Before sending: open the first screen that misses something, with its errors. True when all is there. */
  function readyToSend(): boolean {
    for (let n = 0; n < REVIEW; n++) {
      const errors = errorsOf(n);
      const wait = waiting(n);
      if (Object.keys(errors).length || wait) {
        goTo(n);
        if (wait) setTimeout(() => setProblem(wait), 0);
        else setTimeout(() => showErrors(n, errors), 0);
        return false;
      }
    }
    return true;
  }

  /** Send every answer and file to the backend, then show the last screen. The confirmation is kept on the device. */
  async function send() {
    const p = draft.policy;
    setSending(true);
    // The policy is checked again just before sending (the screen 1 check may be from another draft): a claim
    // whose policy the backend does not know is not sent.
    try {
      const policy = await checkPolicy(p.policyId.trim(), p.date);
      if (!policy.found) {
        setSending(false);
        goTo(0);
        setTimeout(() => setProblem(t.policyUnknown(policy.policy_id)), 0);
        return;
      }
    } catch (e) {
      setSending(false);
      setProblem(t.sendFailed(e instanceof Error ? e.message : t.networkError));
      return;
    }
    const form = new FormData();
    form.set("policy_id", p.policyId.trim());
    form.set("incident_date", p.date);
    form.set("incident_type", p.type);
    form.set("incident_location", p.place.trim());
    form.set("description", draft.description.trim() || "Statement given by voice recording (see attachment).");
    form.set("estimated_amount_eur", String(parseAmount(draft.amount)));
    form.set("contact_email", p.email.trim());
    if (p.phone.trim()) form.set("contact_phone", p.phone.trim());
    form.set("locale", locale);
    for (const [slot, item] of Object.entries({ ...photos.files, ...docs.files })) {
      if (item) form.set(slot, item.file, item.file.name);
    }
    if (voice) form.set("voice_statement", voice.blob, `voice-statement.${voice.extension}`);
    const total = [...form.values()].reduce((n, v) => n + (v instanceof Blob ? v.size : 0), 0);
    setSendBytes({ fraction: 0, total });

    try {
      const claim = await sendClaim(form, (fraction) => setSendBytes({ fraction, total }));
      const done = { claim, email: p.email.trim() };
      localStorage.setItem(SENT_KEY, JSON.stringify(done));
      localStorage.removeItem(DRAFT_KEY);
      photos.clear();
      docs.clear();
      void forget("voice");
      setSent(done);
    } catch (e) {
      setProblem(t.sendFailed(e instanceof Error ? e.message : t.networkError));
    } finally {
      setSending(false);
      setSendBytes(null);
    }
  }

  /** Continue: stop with the errors if something is missing; on the last screen before sending, send. */
  function next() {
    if (step === REVIEW) return void (readyToSend() && send());
    const wait = waiting(step);
    if (wait) return setProblem(wait);
    const errors = errorsOf(step);
    if (Object.keys(errors).length) return showErrors(step, errors);
    if (step === PHOTOS) {
      // One photo per screen: a photo to take again is asked about before moving on (never forced).
      const slot = PHOTO_SLOTS[draft.photo];
      if (!retake && photoRejected(photos.files[slot])) return setRetake([slot]);
      return nextPhoto();
    }
    if (step === 1) return goTo(PHOTOS, 0);
    goTo(step + 1);
  }

  /** The next photo, or the documents after the last one. */
  function nextPhoto() {
    if (draft.photo < LAST_PHOTO) return showPhoto(draft.photo + 1);
    goTo(PHOTOS + 1);
  }
  function showPhoto(n: number) {
    setProblem(null);
    setRetake(null);
    setDraft((d) => ({ ...d, photo: n }));
    window.scrollTo({ top: 0 });
  }

  /** Back: the previous photo on the photos screen, else the previous screen (the documents go back to the last photo). */
  function back() {
    if (step === PHOTOS && draft.photo > 0) return showPhoto(draft.photo - 1);
    goTo(step - 1, step - 1 === PHOTOS ? LAST_PHOTO : undefined);
  }

  /** 'Take it again': close the question and put the focus on the photo's 'Take it again' button. */
  function retakeFirst() {
    const first = retake?.[0];
    setRetake(null);
    const button = first && document.getElementById(`retake-${first}`);
    button?.scrollIntoView({ block: "center", behavior: "smooth" });
    button?.focus();
  }

  /** Forget the claim, the files and the draft, and go back to screen 1. */
  function restart() {
    localStorage.removeItem(DRAFT_KEY);
    localStorage.removeItem(SENT_KEY);
    photos.clear();
    docs.clear();
    void forget("voice");
    setVoice(null);
    setSent(null);
    setProblem(null);
    setRetake(null);
    setDraft(EMPTY);
  }

  const current = t.steps[step];
  const total = t.steps.length;
  // "Still checking your policy" goes away by itself once the check has answered.
  const message = problem === t.policyStillChecking && !policyCheck.checking ? null : problem;
  return (
    <div className="flex min-h-screen flex-col bg-paper text-ink">
      <header className="sticky top-0 z-20 border-b border-line bg-paper/90 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-[1200px] items-center justify-between gap-4 px-5 md:px-8">
          <Link href="/" aria-label="VeriClaim"><Wordmark sub={t.tag} /></Link>
          <div className="flex items-center gap-4">
            {sent ? <span className="hidden text-[14px] text-ink-3 sm:inline">{t.claimRef(sent.claim.claim_id)}</span> : (
              <span className="hidden items-center gap-1.5 rounded-full bg-notice px-3 py-1 text-[13px] font-medium text-ink sm:flex">
                <CheckIcon className="h-3.5 w-3.5" /> {t.saved}
              </span>
            )}
            <LanguageSwitch />
          </div>
        </div>
      </header>

      <div className="mx-auto flex w-full max-w-[1200px] flex-1 gap-12 px-5 md:px-8">
        <aside className="hidden w-[272px] shrink-0 py-10 md:block">
          <nav className="sticky top-26" aria-label={t.railTitle}>
            <div className="text-[12.5px] font-semibold uppercase tracking-[0.14em] text-ink-3">{t.railTitle}</div>
            <ol className="relative mt-5">
              {t.steps.map((s, i) => {
                const done = sent !== null || (i < SENT && draft.visited.includes(i) && complete(i));
                const active = i === step && !sent;
                const reachable = !sent && i !== step && i < SENT;
                const state = active ? t.stepState.current : done ? t.stepState.done : t.stepState.todo;
                return (
                  <li key={i} className="relative pb-1">
                    {i < SENT && <span aria-hidden className={`absolute left-[19px] top-[42px] h-[calc(100%-38px)] w-px ${done ? "bg-ok/40" : "bg-line-2"}`} />}
                    <button
                      type="button"
                      disabled={!reachable}
                      onClick={() => goTo(i)}
                      aria-current={active ? "step" : undefined}
                      aria-label={`${t.stepOf(i + 1, total)}: ${s.label}, ${state}`}
                      className={`flex w-full items-start gap-3.5 rounded-[var(--radius-field)] px-1.5 py-2 text-left transition ${reachable ? "hover:bg-paper-2" : ""}`}
                    >
                      <span aria-hidden className={`relative flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-[13px] font-semibold tabular ${
                        active ? "bg-brand text-white" : done ? "bg-ok text-white" : "border border-line-2 bg-surface text-ink-3"}`}>
                        {done && !active ? <CheckIcon className="h-3.5 w-3.5" /> : i + 1}
                        {done && active && <CheckIcon className="absolute -right-1 -top-1 h-3.5 w-3.5 rounded-full bg-ok p-0.5 text-white" />}
                      </span>
                      <span className="pt-0.5" aria-hidden>
                        <span className={`block text-[15.5px] font-semibold leading-tight ${active || done ? "text-ink" : "text-ink-2"}`}>{s.label}</span>
                        <span className="mt-0.5 block text-[13.5px] text-ink-3">{s.sub}</span>
                      </span>
                    </button>
                  </li>
                );
              })}
            </ol>
            <div className="mt-8 space-y-3 border-t border-line pt-6 text-[14px] leading-relaxed text-ink-3">
              {sent ? <p>{t.railSent}</p> : <><p>{t.railTime}</p><p>{t.railFiles}</p></>}
            </div>
          </nav>
        </aside>

        <main className="flex min-w-0 flex-1 flex-col md:border-l md:border-line md:pl-12">
          <div className="flex-1 pb-10 pt-6 md:pt-12">
            <div className="md:hidden">
              <div className="flex items-center justify-between text-[13.5px] text-ink-3">
                <span className="font-semibold text-ink-2">{t.stepOf(step + 1, total)}</span>
                {!sent && <span className="flex items-center gap-1 rounded-full bg-notice px-2.5 py-0.5 font-medium text-ink"><CheckIcon className="h-3 w-3" /> {t.savedShort}</span>}
              </div>
              <div className="mt-2 grid grid-cols-6 gap-1" aria-hidden>
                {t.steps.map((_, i) => (
                  <span key={i} className={`h-1 rounded-full ${sent || (i !== step && complete(i) && draft.visited.includes(i)) ? "bg-ok" : i === step ? "bg-brand" : "bg-line-2"}`} />
                ))}
              </div>
            </div>

            <div className="mt-6 max-w-[760px] md:mt-0">
              <div className="hidden text-[13px] font-semibold uppercase tracking-[0.14em] text-ink-3 md:block">{t.stepOf(step + 1, total)}</div>
              <h1 ref={heading} tabIndex={-1} className="mt-2 font-serif text-[36px] font-semibold leading-[1.1] tracking-[-0.02em] text-ink outline-none md:text-[46px]">
                {current.title}
              </h1>
              {current.intro && <p className="mt-3 text-[16px] leading-normal text-ink-3">{current.intro}</p>}
              <div className="mt-12">
                {step === 0 && (
                  <PolicyStep value={draft.policy} onChange={(policy) => update({ policy })}
                              lookup={policyCheck.lookup} checking={policyCheck.checking} errors={shown(0)} />
                )}
                {step === 1 && (
                  <StoryStep description={draft.description} onDescription={(description) => update({ description })}
                             voice={voice} onVoice={changeVoice} error={shown(1).description} />
                )}
                {step === PHOTOS && (
                  <PhotosStep files={photos.files} index={draft.photo} onIndex={showPhoto}
                              onAdd={(slot, file) => { setRetake(null); void photos.add(slot, file); }}
                              onRemove={(slot) => { setRetake(null); photos.remove(slot); }}
                              onRetry={photos.retry} />
                )}
                {step === 3 && (
                  <DocumentsStep
                    files={docs.files}
                    onAdd={(slot: DocSlot, file: File, check: FileCheck) => void docs.add(slot, file, check)}
                    onRemove={docs.remove}
                    estimateRecommended={draft.policy.type === "collision" || draft.policy.type === "mechanical_failure"}
                    amount={draft.amount}
                    onAmount={(amount, fromEstimate) => {
                      if (!fromEstimate) return update({ amount, amountFromEstimate: false });
                      // The estimate fills the amount in, unless the customer typed their own.
                      setDraft((d) => (!d.amount.trim() || d.amountFromEstimate ? { ...d, amount, amountFromEstimate: true } : d));
                    }}
                    error={shown(3).amount}
                  />
                )}
                {step === REVIEW && (
                  <ReviewStep policy={draft.policy} description={draft.description} voice={voice} photos={photos.files}
                              docs={docs.files} amount={draft.amount} onEdit={goTo} />
                )}
                {step === SENT && sent && <SentStep claim={sent.claim} email={sent.email} />}
              </div>
            </div>
          </div>

          <footer className="sticky bottom-0 -mx-5 border-t border-line bg-paper/95 px-5 py-4 backdrop-blur md:mx-0 md:px-0">
            <div className="max-w-[760px]">
              {retake && (
                <div role="alertdialog" aria-labelledby="retake-text" className="mb-3 rounded-[var(--radius-field)] border border-attention/30 bg-warn-soft px-4 py-3">
                  <p id="retake-text" className="text-[15px] font-medium text-ink">
                    {t.photoNeedsRetake(retake.map((s) => t.photoN(PHOTO_SLOTS.indexOf(s) + 1)))}
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <Button kind="outline" className="h-10 px-4 text-[15px]" onClick={retakeFirst} autoFocus>{t.retakeFirst}</Button>
                    <Button kind="quiet" className="h-10 px-4 text-[15px]" onClick={nextPhoto}>{t.continueAnyway}</Button>
                  </div>
                </div>
              )}
              {sendBytes && (
                <UploadBar className="mb-3"
                           state={sendBytes.fraction < 1 ? { phase: "sending", fraction: sendBytes.fraction } : { phase: "checking" }}
                           label={sendBytes.fraction < 1
                             ? t.sendProgress(t.size(sendBytes.fraction * sendBytes.total / 1e6), t.size(sendBytes.total / 1e6))
                             : t.sendChecking} />
              )}
              {message && (
                <p role="alert" className="mb-3 flex items-start gap-2 text-[15px] font-medium text-danger">
                  <span aria-hidden className="mt-0.5 flex h-4.5 w-4.5 shrink-0 items-center justify-center rounded-full bg-danger text-[11px] font-bold text-white">!</span>
                  {message}
                </p>
              )}
              <div className="flex items-center justify-between gap-3">
                {sent || step === 0 ? <span /> : (
                  <Button kind="outline" onClick={back} disabled={sending} className="px-5">
                    <span aria-hidden>←</span> {t.back}
                  </Button>
                )}
                {sent ? (
                  <Button kind="outline" onClick={restart}>{t.startAgain}</Button>
                ) : (
                  <Button onClick={next} disabled={sending} className="min-w-[150px]">
                    {step === REVIEW ? (sending ? t.sending : t.send)
                      : <>{step === PHOTOS && draft.photo < LAST_PHOTO ? t.nextPhoto : t.continue} <span aria-hidden>→</span></>}
                  </Button>
                )}
              </div>
            </div>
          </footer>
        </main>
      </div>
    </div>
  );
}
