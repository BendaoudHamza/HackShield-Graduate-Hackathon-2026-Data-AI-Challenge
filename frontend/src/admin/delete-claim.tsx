"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { deleteClaim, getDeletions, type Deletion } from "./api";
import { buttonClass, Card, dangerClass, LoadState, moment, useLoad } from "./ui";

const MIN_REASON = 10; // the same rule as the API

/**
 * Delete this claim for good (Admin only, the API checks it too). The Admin types the claim's reference again and
 * gives a reason; the deletion is kept in the record of deleted claims on the Operations page.
 */
export function DeleteClaim({ claimId }: { claimId: string }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const [reason, setReason] = useState("");
  const [tried, setTried] = useState(false);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const typedError = typed.trim() !== claimId ? `Type ${claimId} exactly.` : null;
  const reasonError = reason.trim().length < MIN_REASON
    ? `Give a reason of at least ${MIN_REASON} characters (${reason.trim().length} so far).` : null;

  async function remove() {
    setTried(true);
    if (typedError) return document.getElementById("delete-confirm")?.focus();
    if (reasonError) return document.getElementById("delete-reason")?.focus();
    setWorking(true);
    setError(null);
    try {
      await deleteClaim(claimId, { confirm: typed.trim(), reason: reason.trim() });
      router.replace(`/admin/claims?deleted=${encodeURIComponent(claimId)}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "The claim was not deleted.");
      setWorking(false);
    }
  }

  return (
    <section aria-labelledby="delete-title" className="rounded-[var(--radius-card)] border border-danger/30 bg-surface px-6 py-5">
      <h2 id="delete-title" className="text-[16px] font-semibold text-ink">Delete this claim</h2>
      <p className="mt-1 text-[14.5px] text-ink-2">
        Removes the claim, its photos and documents, every fact found, the decision, its history and its emails. This
        cannot be undone. Who deleted it, when and why is kept on the Operations page.
      </p>
      {!open ? (
        <button type="button" onClick={() => setOpen(true)} className={`${buttonClass} mt-4`}>Delete this claim…</button>
      ) : (
        <div className="mt-4 space-y-4">
          <label className="block">
            <span className="text-[14px] font-semibold text-ink">Type the reference <span className="font-mono">{claimId}</span> to confirm</span>
            <input id="delete-confirm" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" spellCheck={false}
                   aria-invalid={tried && typedError ? true : undefined} aria-describedby={tried && typedError ? "delete-confirm-error" : undefined}
                   className={`mt-1.5 block h-10 w-full max-w-sm rounded-[var(--radius-field)] border bg-surface px-3 font-mono text-[15px] ${
                     tried && typedError ? "border-danger" : "border-line-2"}`} />
          </label>
          {tried && typedError && <p id="delete-confirm-error" className="text-[14px] text-danger">{typedError}</p>}
          <label className="block">
            <span className="text-[14px] font-semibold text-ink">Reason <span aria-hidden className="text-danger">*</span></span>
            <textarea id="delete-reason" value={reason} rows={2} required aria-required="true" onChange={(e) => setReason(e.target.value)}
                      aria-invalid={tried && reasonError ? true : undefined} aria-describedby={tried && reasonError ? "delete-reason-error" : undefined}
                      className={`mt-1.5 block w-full rounded-[var(--radius-field)] border bg-surface px-3 py-2 text-[15px] ${
                        tried && reasonError ? "border-danger" : "border-line-2"}`} />
          </label>
          {tried && reasonError && <p id="delete-reason-error" className="text-[14px] text-danger">{reasonError}</p>}
          <div className="flex flex-wrap gap-3">
            <button type="button" onClick={() => void remove()} disabled={working} className={dangerClass}>
              {working ? "Deleting…" : "Delete forever"}
            </button>
            <button type="button" onClick={() => { setOpen(false); setTried(false); setError(null); }} disabled={working} className={buttonClass}>
              Cancel
            </button>
          </div>
          {error && <p role="alert" className="text-[14px] text-danger">{error}</p>}
        </div>
      )}
    </section>
  );
}

/** The record of deleted claims, newest first (Operations page, Admin only). */
export function DeletionsCard() {
  const { data, error, loading } = useLoad("deletions", getDeletions);
  return (
    <Card title="Deleted claims" sub="Who deleted which claim, when and why. Kept when the demo data is reset.">
      {loading || error || !data ? <LoadState error={error} /> : data.length === 0 ? (
        <p className="text-[15px] text-ink-3">No claim has been deleted.</p>
      ) : (
        <ul className="divide-y divide-line">
          {data.map((d: Deletion, i) => (
            <li key={`${d.claim_id}${d.at}${i}`} className="py-3 text-[14.5px]">
              <div className="font-semibold text-ink">
                {d.claim_id}
                <span className="font-normal text-ink-3"> · {[d.detail.incident_type, d.detail.policy_id].filter(Boolean).join(" · ")}</span>
              </div>
              <p className="mt-0.5 text-ink-2">“{d.reason}”</p>
              <div className="mt-0.5 text-[13px] text-ink-3">{d.actor} · {moment(d.at)}</div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
