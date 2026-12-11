"use client";

import { useState } from "react";

import { reviewDecision, type DecisionRecord, type HistoryEvent, type ReviewIn } from "./api";
import { ROLES, type Role } from "./role";
import { DECISION_LABEL, money, moment } from "./ui";

const MIN_REASON = 10; // the same rule as the API

const KIND_LABEL: Record<string, string> = {
  decision_confirmed: "Confirmed the decision",
  decision_overridden: "Overrode the decision",
  file_added: "Sent a missing file",
  file_replaced: "Sent a new file",
  download: "Downloaded",
};

/**
 * The person's review of the system's decision: confirm it, or override it with their own, always with a reason.
 * The system's decision is kept; the review is added to the history and is what the customer is told. Only a
 * claims handler or the admin can review (the API checks it); the other roles see the history.
 */
export function ReviewPanel({ claimId, record, allowed, history, role, onSaved }: {
  claimId: string;
  record: DecisionRecord;
  allowed: number | null; // the amount the contract allows, to prefill a covered decision
  history: HistoryEvent[];
  role: Role | null;
  onSaved: (history: HistoryEvent[]) => void;
}) {
  const canReview = role === "claims_handler" || role === "admin";
  const undetermined = record.decision === "undetermined";
  const [action, setAction] = useState<ReviewIn["action"]>(undetermined ? "override" : "confirm");
  const [decision, setDecision] = useState<"covered" | "not_covered">("covered");
  const [amount, setAmount] = useState(allowed != null ? String(allowed) : "");
  const [reason, setReason] = useState("");
  const [tried, setTried] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const reviews = history.filter((e) => e.kind.startsWith("decision_"));
  const last = reviews[0];
  const final = action === "confirm" ? record.decision : decision;
  const reasonError = reason.trim().length < MIN_REASON
    ? `Give a reason of at least ${MIN_REASON} characters (${reason.trim().length} so far).` : null;
  const amountValue = Number(amount.replace(",", "."));
  const amountError = action === "override" && decision === "covered" && amount.trim() && !(amountValue >= 0)
    ? "Enter an amount of 0 or more, or leave it empty to keep the one the contract allows." : null;

  function ask() {
    setTried(true);
    if (reasonError || amountError) return document.getElementById("review-reason")?.focus();
    setConfirming(true);
  }

  async function save() {
    setBusy(true);
    setError(null);
    try {
      const body: ReviewIn = { action, reason: reason.trim() };
      if (action === "override") {
        body.decision = decision;
        if (decision === "covered" && amount.trim()) body.amount_eur = amountValue;
      }
      onSaved(await reviewDecision(claimId, body));
      setReason("");
      setTried(false);
      setConfirming(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : "The review was not saved.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="review-title" className="rounded-[var(--radius-card)] border border-line bg-surface px-6 py-5">
      <h2 id="review-title" className="font-serif text-[20px] font-semibold text-ink">Your review</h2>
      {last ? (
        <p className="mt-1 text-[15px] text-ink-2">
          <strong className="font-semibold text-ink">{KIND_LABEL[last.kind]}: {DECISION_LABEL[String(last.detail.decision)] ?? String(last.detail.decision)}</strong>
          {typeof last.detail.amount_eur === "number" && ` · ${money(last.detail.amount_eur)}`} · by {last.actor} {moment(last.at)}.
          {" "}This is what the customer is told.
        </p>
      ) : (
        <p className="mt-1 text-[15px] text-ink-2">Nobody has reviewed the system&apos;s decision yet.</p>
      )}

      {!canReview ? (
        <p className="mt-3 text-[14.5px] text-ink-3">
          Confirming or overriding a decision is done by a claims handler or the admin
          {role ? ` (you are ${ROLES[role].label.toLowerCase()})` : ""}.
        </p>
      ) : (
        <div className="mt-4 space-y-4">
          <fieldset>
            <legend className="text-[14px] font-semibold text-ink">What do you do?</legend>
            <div className="mt-2 flex flex-wrap gap-2">
              {(["confirm", "override"] as const).map((a) => (
                <label key={a} className={`flex cursor-pointer items-center gap-2 rounded-[var(--radius-field)] border px-3.5 py-2 text-[14.5px] ${
                  action === a ? "border-brand bg-brand-soft font-semibold text-ink" : "border-line-2 text-ink-2"} ${a === "confirm" && undetermined ? "cursor-not-allowed opacity-50" : ""}`}>
                  <input type="radio" name="review-action" value={a} checked={action === a} disabled={a === "confirm" && undetermined}
                         onChange={() => { setAction(a); setConfirming(false); }} className="accent-[var(--color-brand)]" />
                  {a === "confirm" ? `Confirm: ${DECISION_LABEL[record.decision] ?? record.decision}` : "Override with my decision"}
                </label>
              ))}
            </div>
            {undetermined && <p className="mt-1.5 text-[13.5px] text-ink-3">The system could not decide, so there is nothing to confirm: give your decision.</p>}
          </fieldset>

          {action === "override" && (
            <div className="flex flex-wrap items-end gap-4">
              <fieldset>
                <legend className="text-[14px] font-semibold text-ink">Your decision</legend>
                <div className="mt-2 flex gap-2">
                  {(["covered", "not_covered"] as const).map((d) => (
                    <label key={d} className={`flex cursor-pointer items-center gap-2 rounded-[var(--radius-field)] border px-3.5 py-2 text-[14.5px] ${
                      decision === d ? "border-brand bg-brand-soft font-semibold text-ink" : "border-line-2 text-ink-2"}`}>
                      <input type="radio" name="review-decision" value={d} checked={decision === d}
                             onChange={() => { setDecision(d); setConfirming(false); }} className="accent-[var(--color-brand)]" />
                      {DECISION_LABEL[d]}
                    </label>
                  ))}
                </div>
              </fieldset>
              {decision === "covered" && (
                <label className="block">
                  <span className="text-[14px] font-semibold text-ink">Amount paid (€)</span>
                  <input value={amount} inputMode="decimal" onChange={(e) => { setAmount(e.target.value); setConfirming(false); }}
                         aria-invalid={tried && amountError ? true : undefined} aria-describedby={amountError ? "review-amount-error" : undefined}
                         className="mt-1.5 block h-10 w-36 rounded-[var(--radius-field)] border border-line-2 bg-surface px-3 text-right text-[15px] tabular" />
                </label>
              )}
            </div>
          )}
          {tried && amountError && <p id="review-amount-error" className="text-[14px] text-danger">{amountError}</p>}

          <label className="block">
            <span className="text-[14px] font-semibold text-ink">Reason <span aria-hidden className="text-danger">*</span></span>
            <span className="mt-0.5 block text-[13.5px] text-ink-3">Saved in the claim&apos;s history with your name. Say what you checked.</span>
            <textarea id="review-reason" value={reason} rows={3} required aria-required="true"
                      aria-invalid={tried && reasonError ? true : undefined} aria-describedby={tried && reasonError ? "review-reason-error" : undefined}
                      onChange={(e) => { setReason(e.target.value); setConfirming(false); }}
                      className={`mt-1.5 block w-full rounded-[var(--radius-field)] border bg-surface px-3 py-2 text-[15px] ${
                        tried && reasonError ? "border-danger" : "border-line-2"}`} />
          </label>
          {tried && reasonError && <p id="review-reason-error" className="text-[14px] text-danger">{reasonError}</p>}

          {confirming ? (
            <div role="alertdialog" aria-labelledby="review-confirm" className="rounded-[var(--radius-field)] border border-warn/30 bg-warn-soft px-4 py-3">
              <p id="review-confirm" className="text-[15px] text-ink">
                {action === "confirm" ? "Confirm" : "Override the system with"} <strong>{DECISION_LABEL[final] ?? final}</strong>
                {final === "covered" && action === "override" && amount.trim() ? ` (${money(amountValue)})` : ""}? The customer will be told.
              </p>
              <div className="mt-3 flex gap-2">
                <button type="button" disabled={busy} onClick={() => void save()}
                        className="h-10 rounded-[var(--radius-field)] bg-brand px-4 text-[14.5px] font-semibold text-white hover:bg-brand-hover disabled:opacity-60">
                  {busy ? "Saving…" : "Yes, save my review"}
                </button>
                <button type="button" onClick={() => setConfirming(false)}
                        className="h-10 rounded-[var(--radius-field)] px-4 text-[14.5px] font-semibold text-ink-2 hover:bg-paper-2">Cancel</button>
              </div>
            </div>
          ) : (
            <button type="button" onClick={ask}
                    className="h-10 rounded-[var(--radius-field)] bg-brand px-4 text-[14.5px] font-semibold text-white hover:bg-brand-hover">
              Save my review
            </button>
          )}
          {error && <p role="alert" className="text-[14px] text-danger">{error}</p>}
        </div>
      )}
    </section>
  );
}

/** Everything people did on the claim, newest first. */
export function HistoryList({ history }: { history: HistoryEvent[] }) {
  if (!history.length) return <p className="text-[15px] text-ink-3">Nothing yet.</p>;
  return (
    <ol className="space-y-3">
      {history.map((e, i) => (
        <li key={`${e.at}${i}`} className="text-[14.5px] leading-snug">
          <div className="text-ink">
            <strong className="font-semibold">{KIND_LABEL[e.kind] ?? e.kind.replaceAll("_", " ")}</strong>
            {typeof e.detail.decision === "string" && `: ${DECISION_LABEL[e.detail.decision] ?? e.detail.decision}`}
            {typeof e.detail.amount_eur === "number" && ` · ${money(e.detail.amount_eur)}`}
            {typeof e.detail.what === "string" && `: ${e.detail.what}`}
          </div>
          {typeof e.detail.reason === "string" && <p className="mt-0.5 text-ink-2">“{e.detail.reason}”</p>}
          <div className="mt-0.5 text-[13px] text-ink-3">{e.actor}{e.role ? ` (${e.role.replaceAll("_", " ")})` : ""} · {moment(e.at)}</div>
        </li>
      ))}
    </ol>
  );
}
