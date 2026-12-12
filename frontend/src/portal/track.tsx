"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { EMAIL_RE, trackClaim, type TrackOut } from "./api";
import { LocaleProvider, useI18n } from "./i18n";
import { FilesToFix, ReceivedFiles, Timeline } from "./later-files";
import { Reference } from "./step-sent";
import { Button, Field, inputClass, inputTone, LanguageSwitch, Notice, Wordmark } from "./ui";

/** The 'Track my claim' page, in the customer's language. */
export default function TrackPage() {
  return (
    <LocaleProvider page="track">
      <Track />
    </LocaleProvider>
  );
}

/**
 * Find a claim with its reference and the email given when it was sent (the link in the confirmation email fills
 * the reference in), then show where it is, its files, and let the customer replace a file or add a missing one.
 */
function Track() {
  const { t, dateTime } = useI18n();
  const [reference, setReference] = useState(() =>
    typeof window === "undefined" ? "" : new URLSearchParams(window.location.search).get("ref") ?? "");
  const [email, setEmail] = useState("");
  const [tried, setTried] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [claim, setClaim] = useState<TrackOut | null>(null);
  const [checkedAt, setCheckedAt] = useState<string | null>(null);
  const [moved, setMoved] = useState<string | null>(null);
  const first = useRef<HTMLInputElement>(null);
  const emailInput = useRef<HTMLInputElement>(null);

  useEffect(() => { (reference ? emailInput : first).current?.focus(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const errors = {
    reference: reference.trim() ? undefined : t.needReference,
    email: !email.trim() ? t.needEmail : EMAIL_RE.test(email.trim()) ? undefined : t.badEmail,
  };

  async function look(e: FormEvent) {
    e.preventDefault();
    setTried(true);
    if (errors.reference || errors.email) return (errors.reference ? first : emailInput).current?.focus();
    setBusy(true);
    setProblem(null);
    try {
      setClaim(await trackClaim(reference, email));
      setCheckedAt(new Date().toISOString());
    } catch (err) {
      setClaim(null);
      setProblem(err instanceof Error && /no claim/i.test(err.message) ? t.trackNotFound : t.sendFailed(t.networkError));
    } finally {
      setBusy(false);
    }
  }

  // Until the decision and its letter are there, look again by itself: every 5 s for the first 3 minutes (the
  // system usually decides within a minute), then every 30 s, never while the tab is hidden. A new stage is said
  // once to screen readers.
  const live = !!claim && !(claim.stage === "decided" && claim.letter);
  useEffect(() => {
    if (!claim || !live) return;
    const stages: Record<string, string> = { received: t.timelineReceived, reviewing: t.timelineChecking,
                                             expert: t.timelineExpert, decided: t.timelineDecision };
    const started = Date.now();
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = async () => {
      if (document.visibilityState === "visible") {
        try {
          const next = await trackClaim(claim.claim_id, email);
          if (stopped) return;
          setCheckedAt(new Date().toISOString());
          if (next.stage !== claim.stage) setMoved(t.trackMoved(stages[next.stage] ?? next.stage));
          if (JSON.stringify(next) !== JSON.stringify(claim)) {
            setClaim(next); // this effect starts again with the new claim
            return;
          }
        } catch {
          // a network blip: the next look tries again
        }
      }
      if (!stopped) timer = setTimeout(tick, Date.now() - started < 180_000 ? 5_000 : 30_000);
    };
    timer = setTimeout(tick, 5_000);
    return () => { stopped = true; clearTimeout(timer); };
  }, [claim, email, live, t]);

  return (
    <div className="flex min-h-screen flex-col bg-paper text-ink">
      <header className="border-b border-line bg-paper">
        <div className="mx-auto flex h-16 max-w-[880px] items-center justify-between gap-4 px-5 md:px-8">
          <Link href="/" aria-label="VeriClaim"><Wordmark sub={t.trackHeading} /></Link>
          <LanguageSwitch />
        </div>
      </header>
      <main className="mx-auto w-full max-w-[880px] flex-1 px-5 pb-16 pt-10 md:px-8">
        <h1 className="font-serif text-[36px] font-semibold leading-[1.1] tracking-[-0.02em] md:text-[46px]">{t.trackHeading}</h1>
        {!claim && (
          <form onSubmit={look} noValidate className="mt-6 max-w-[560px] space-y-5">
            <p className="text-[16px] leading-relaxed text-ink-2">{t.trackIntro}</p>
            <Field id="track-reference" label={t.trackReference} required error={tried ? errors.reference : undefined}>
              {(input) => (
                <input {...input} ref={first} className={`${inputClass} ${inputTone(tried && errors.reference)} font-medium uppercase tracking-wide`}
                       value={reference} placeholder={t.trackReferencePlaceholder} spellCheck={false} autoComplete="off"
                       onChange={(e) => setReference(e.target.value.toUpperCase())} />
              )}
            </Field>
            <Field id="track-email" label={t.email} required error={tried ? errors.email : undefined}>
              {(input) => (
                <input {...input} ref={emailInput} type="email" className={`${inputClass} ${inputTone(tried && errors.email)}`} value={email}
                       autoComplete="email" inputMode="email" spellCheck={false} onChange={(e) => setEmail(e.target.value)} />
              )}
            </Field>
            {problem && <Notice tone="warn" live>{problem}</Notice>}
            <Button type="submit" disabled={busy} className="min-w-[200px]">{busy ? t.trackLooking : t.trackButton}</Button>
          </form>
        )}
        {claim && (
          <div className="mt-6 space-y-5">
            <p className="text-[15px] text-ink-3">{t.sentAt(dateTime(claim.created_at))}</p>
            <Reference id={claim.claim_id} />
            <h2 className="pt-2 text-[18px] font-semibold">{t.trackStatus}</h2>
            {live && checkedAt && <p className="-mt-3 text-[13.5px] text-ink-3">{t.trackLive(dateTime(checkedAt))}</p>}
            <p className="sr-only" aria-live="polite">{moved ?? ""}</p>
            <Timeline track={claim} files={claim.files} />
            {claim.letter && (
              <section aria-labelledby="letter-title" className="rounded-[var(--radius-card)] border border-line bg-surface px-5 py-5 sm:px-6">
                <h2 id="letter-title" className="text-[18px] font-semibold">{t.letterTitle}</h2>
                <p className="mt-0.5 text-[14px] text-ink-3">{t.letterSent(dateTime(claim.letter.signed_at))}</p>
                <p className="mt-3 text-[15px] font-semibold text-ink">{claim.letter.subject}</p>
                <div className="mt-2 whitespace-pre-wrap break-words text-[15px] leading-relaxed text-ink-2">{claim.letter.body}</div>
              </section>
            )}
            <FilesToFix reference={claim.claim_id} email={email} files={claim.files} missing={claim.missing_documents} onUpdate={setClaim} />
            <h2 className="pt-2 text-[18px] font-semibold">{t.trackFiles}</h2>
            {claim.files.length === 0 ? <p className="text-ink-2">{t.filesNone}</p> : <ReceivedFiles files={claim.files} />}
            <Link href="/claim" className="inline-block pt-2 text-[15px] font-semibold text-brand underline decoration-brand/30 underline-offset-4 hover:decoration-brand">
              {t.trackNewClaim}
            </Link>
          </div>
        )}
      </main>
    </div>
  );
}
