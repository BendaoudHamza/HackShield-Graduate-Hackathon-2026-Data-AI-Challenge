"use client";

import Link from "next/link";
import { useState } from "react";

import type { ClaimOut, TrackOut } from "./api";
import { useI18n } from "./i18n";
import { FilesToFix, filesOf, ReceivedFiles, Timeline, type TrackFile } from "./later-files";

/** The reference, large, with a copy button. */
export function Reference({ id }: { id: string }) {
  const { t } = useI18n();
  const [copied, setCopied] = useState(false);
  return (
    <div className="flex flex-wrap items-center justify-between gap-4 rounded-[var(--radius-card)] border border-line bg-surface px-5 py-4">
      <div>
        <div className="text-[13px] font-semibold uppercase tracking-[0.1em] text-ink-3">{t.reference}</div>
        <div className="mt-1 text-[22px] font-semibold tracking-[0.04em] text-ink tabular">{id}</div>
      </div>
      <button type="button"
              onClick={() => void navigator.clipboard?.writeText(id).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1800); })}
              className="h-10 rounded-[var(--radius-field)] border border-line-2 px-4 text-[14px] font-semibold text-ink transition hover:bg-paper-2">
        <span aria-live="polite">{copied ? t.copied : t.copy}</span>
      </button>
    </div>
  );
}

/**
 * The last screen, 'Claim sent': the reference, where the claim is, the files that could not be read (with a
 * button to send a better one) and the link to follow the claim later. It is kept on the device, so a reload
 * shows it again.
 */
export function SentStep({ claim, email }: { claim: ClaimOut; email: string }) {
  const { t, dateTime } = useI18n();
  const [later, setLater] = useState<TrackOut | null>(null);
  const files: TrackFile[] = later?.files ?? filesOf(claim);
  const missing = later?.missing_documents ?? claim.missing_documents;
  // Until the claim is read again from the server, what is known when it was sent.
  const track = later ?? {
    stage: claim.status === "human_review" ? "reviewing" as const : "received" as const,
    by_person: claim.status === "human_review", expert: null, expert_assigned: false, outcome: null, amount_eur: null,
  };
  const trackHref = `/track?ref=${encodeURIComponent(claim.claim_id)}`;

  return (
    <div className="space-y-5">
      <p className="-mt-3 text-[15px] text-ink-3">{t.sentAt(dateTime(claim.created_at))}</p>
      <Reference id={claim.claim_id} />
      {email && <p className="text-[15px] text-ink-2">{t.confirmationSent(email)}</p>}
      <Timeline track={track} files={files} />
      {track.by_person && claim.validation_errors.length > 0 && (
        <div className="rounded-[var(--radius-field)] border border-line bg-info-soft px-5 py-4 text-[15px] text-ink">
          <div className="font-semibold">{t.advisorLooksAt}</div>
          <ul className="mt-1.5 list-disc space-y-0.5 pl-5 text-ink-2">
            {claim.validation_errors.map((e, i) => <li key={i}>{e.message}</li>)}
          </ul>
        </div>
      )}
      <FilesToFix reference={claim.claim_id} email={email} files={files} missing={missing} onUpdate={setLater} />
      {files.length > 0 && (
        <section aria-labelledby="sent-files" className="space-y-3">
          <h2 id="sent-files" className="text-[18px] font-semibold">{t.trackFiles}</h2>
          <ReceivedFiles files={files} />
        </section>
      )}
      <p className="text-[15px] text-ink-2">
        {t.emailNote}{" "}
        <Link href={trackHref} className="font-semibold text-brand underline decoration-brand/30 underline-offset-4 hover:decoration-brand">{t.trackLink}</Link>
      </p>
    </div>
  );
}
