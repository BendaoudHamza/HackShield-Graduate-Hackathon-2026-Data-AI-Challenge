"use client";

import { useState } from "react";

import { reviewDecision, type DecisionOut, type HistoryEvent, type Review, type ReviewAction, type ReviewIn } from "./api";
import { ROLES, type Role } from "./role";
import { DECISION_LABEL, money, moment } from "./ui";

const MIN_REASON = 10; // characters: "ok" is not a reason

const KIND_LABEL: Record<string, string> = {
  decision_confirmed: "Confirmed the decision",
  decision_overridden: "Overrode the decision",
  suspicion_cleared: "Cleared the suspicion",
  suspicion_confirmed: "Confirmed the suspicion",
  stage_changed: "Moved the customer's timeline",
  assigned: "Changed who has the claim",
  file_added: "Sent a missing file",
  file_replaced: "Sent a new file",
  download: "Downloaded",
};

const ACTION_LABEL: Record<ReviewAction, string> = {
  confirm: "Confirmed the decision",
  override: "Overrode the decision",
  clear_suspicion: "Cleared the suspicion",
  confirm_suspicion: "Confirmed the suspicion",
};

/** One line about a review: what was done, the result, by whom and when. */
function reviewLine(r: Review) {
  return (
    <>
      <strong className="font-semibold text-ink">{ACTION_LABEL[r.action]}</strong>
      {r.decision && `: ${DECISION_LABEL[r.decision] ?? r.decision}`}
      {r.eligible_amount_eur != null && ` · ${money(r.eligible_amount_eur)}`} · by {r.reviewer} {moment(r.reviewed_at)}.
    </>
  );
}

/**
 * A person acts on the system's decision, always with a reason. On a fraud suspicion the fraud analyst acts first
 * (clear it, or confirm it, which settles the claim); then the claims handler confirms the decision or overrides it.
 * The system's decision is kept as it was made; the review is what the customer is told. The API checks every rule.
 */
export function ReviewPanel({ claimId, decision, allowed, role, onSaved }: {
  claimId: string;
  decision: DecisionOut;
  allowed: number | null; // the amount the contract allows, to prefill a covered decision
  role: Role | null;
  onSaved: () => void;
}) {
  const record = decision.record;
  const undetermined = record.decision === "undetermined";
  const settled = decision.reviews.find((r) => ["confirm", "override", "confirm_suspicion"].includes(r.action));
  const analystTurn = decision.waiting_for === "fraud_analyst";
  const choices: ReviewAction[] = settled ? []
    : role === "fraud_analyst" ? (analystTurn ? ["clear_suspicion", "confirm_suspicion"] : [])
    : role === "claims_handler" ? (analystTurn ? [] : undetermined ? ["override"] : ["confirm", "override"])
    : [];
  const [action, setAction] = useState<ReviewAction | null>(null);
  const chosen = action && choices.includes(action) ? action : choices[0] ?? null;
  const [verdict, setVerdict] = useState<"covered" | "not_covered">("covered");
  const [amount, setAmount] = useState(allowed != null ? String(allowed) : "");
  const [reason, setReason] = useState("");
  const [tried, setTried] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const reasonError = reason.trim().length < MIN_REASON
    ? `Give a reason of at least ${MIN_REASON} characters (${reason.trim().length} so far).` : null;
  const amountValue = Number(amount.replace(",", "."));
  const needsAmount = chosen === "override" && verdict === "covered";
  const amountError = needsAmount && !(amount.trim() && amountValue >= 0) ? "Enter the amount paid, 0 or more." : null;
  const change = (f: () => void) => { f(); setConfirming(false); setError(null); };

  function ask() {
    setTried(true);
    if (amountError) return document.getElementById("review-amount")?.focus();
    if (reasonError) return document.getElementById("review-reason")?.focus();
    setConfirming(true);
  }

  async function save() {
    if (!chosen) return;
    setBusy(true);
    setError(null);
    try {
      const body: ReviewIn = { decision_id: decision.decision_id, action: chosen, reason: reason.trim() };
      if (chosen === "override") {
        body.decision = verdict;
        if (verdict === "covered") body.eligible_amount_eur = amountValue;
      }
      await reviewDecision(claimId, body);
      setReason("");
      setTried(false);
      setConfirming(false);
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : "The review was not saved.");
    } finally {
      setBusy(false);
    }
  }

  const choiceLabel: Record<ReviewAction, string> = {
    confirm: `Confirm: ${DECISION_LABEL[record.decision] ?? record.decision}`,
    override: "Override with my decision",
    clear_suspicion: "Clear the suspicion",
    confirm_suspicion: "Confirm the suspicion",
  };
  const question = chosen === "confirm" ? <>Confirm <strong>{DECISION_LABEL[record.decision] ?? record.decision}</strong>? The customer will be told.</>
    : chosen === "override" ? <>Override the system with <strong>{DECISION_LABEL[verdict]}</strong>{needsAmount ? ` (${money(amountValue)})` : ""}? The customer will be told.</>
    : chosen === "clear_suspicion" ? <>Clear the suspicion? The claims handler then decides the claim.</>
    : <>Confirm the suspicion? This settles the claim: nobody else acts on this decision.</>;

  // Why this person has nothing to do here.
  const whyNot = settled || choices.length ? null
    : !role ? "Choose a role to act on this decision."
    : role === "admin" ? "Reviews are done by a claims handler, and by a fraud analyst on a suspicion. The admin does not review."
    : role === "fraud_analyst" ? "There is no suspicion to clear or confirm on this decision."
    : analystTurn ? "The fraud analyst has to clear the suspicion first. Then you decide."
    : null;

  return (
    <section aria-labelledby="review-title" className="rounded-[var(--radius-card)] border border-line bg-surface px-6 py-5">
      <h2 id="review-title" className="font-serif text-[20px] font-semibold text-ink">Review</h2>
      {decision.reviews.length ? (
        <ul className="mt-1 space-y-1 text-[15px] text-ink-2">
          {decision.reviews.map((r) => <li key={r.review_id}>{reviewLine(r)}</li>)}
        </ul>
      ) : (
        <p className="mt-1 text-[15px] text-ink-2">Nobody has reviewed the system&apos;s decision yet.</p>
      )}
      <p className="mt-1 text-[14.5px] text-ink-3">
        {settled ? "This decision is settled: this is what the customer is told."
          : decision.waiting_for ? `Waiting for the ${ROLES[decision.waiting_for].label.toLowerCase()}.`
          : "Decided automatically. A claims handler can still confirm or override it."}
      </p>

      {whyNot && <p className="mt-3 text-[14.5px] text-ink-3">{whyNot}</p>}
      {chosen && (
        <div className="mt-4 space-y-4">
          <fieldset>
            <legend className="text-[14px] font-semibold text-ink">What do you do?</legend>
            <div className="mt-2 flex flex-wrap gap-2">
              {choices.map((a) => (
                <label key={a} className={`flex cursor-pointer items-center gap-2 rounded-[var(--radius-field)] border px-3.5 py-2 text-[14.5px] ${
                  chosen === a ? "border-brand bg-brand-soft font-semibold text-ink" : "border-line-2 text-ink-2"}`}>
                  <input type="radio" name="review-action" value={a} checked={chosen === a}
                         onChange={() => change(() => setAction(a))} className="accent-[var(--color-brand)]" />
                  {choiceLabel[a]}
                </label>
              ))}
            </div>
            {undetermined && role === "claims_handler" && (
              <p className="mt-1.5 text-[13.5px] text-ink-3">The system could not decide, so there is nothing to confirm: give your decision.</p>
            )}
          </fieldset>

          {chosen === "override" && (
            <div className="flex flex-wrap items-end gap-4">
              <fieldset>
                <legend className="text-[14px] font-semibold text-ink">Your decision</legend>
                <div className="mt-2 flex gap-2">
                  {(["covered", "not_covered"] as const).map((d) => (
                    <label key={d} className={`flex cursor-pointer items-center gap-2 rounded-[var(--radius-field)] border px-3.5 py-2 text-[14.5px] ${
                      verdict === d ? "border-brand bg-brand-soft font-semibold text-ink" : "border-line-2 text-ink-2"}`}>
                      <input type="radio" name="review-decision" value={d} checked={verdict === d}
                             onChange={() => change(() => setVerdict(d))} className="accent-[var(--color-brand)]" />
                      {DECISION_LABEL[d]}
                    </label>
                  ))}
                </div>
              </fieldset>
              {verdict === "covered" && (
                <label className="block">
                  <span className="text-[14px] font-semibold text-ink">Amount paid (€)</span>
                  <input id="review-amount" value={amount} inputMode="decimal" onChange={(e) => change(() => setAmount(e.target.value))}
                         aria-invalid={tried && amountError ? true : undefined} aria-describedby={tried && amountError ? "review-amount-error" : undefined}
                         className={`mt-1.5 block h-10 w-36 rounded-[var(--radius-field)] border bg-surface px-3 text-right text-[15px] tabular ${
                           tried && amountError ? "border-danger" : "border-line-2"}`} />
                </label>
              )}
            </div>
          )}
          {tried && amountError && <p id="review-amount-error" className="text-[14px] text-danger">{amountError}</p>}

          <label className="block">
            <span className="text-[14px] font-semibold text-ink">Reason <span aria-hidden className="text-danger">*</span></span>
            <span className="mt-0.5 block text-[13.5px] text-ink-3">
              Saved in the claim&apos;s history with your name. Say what you checked.
              {role === "claims_handler" && " When you override, the customer's letter quotes this reason: write it for them."}
            </span>
            <textarea id="review-reason" value={reason} rows={3} required aria-required="true"
                      aria-invalid={tried && reasonError ? true : undefined} aria-describedby={tried && reasonError ? "review-reason-error" : undefined}
                      onChange={(e) => change(() => setReason(e.target.value))}
                      className={`mt-1.5 block w-full rounded-[var(--radius-field)] border bg-surface px-3 py-2 text-[15px] ${
                        tried && reasonError ? "border-danger" : "border-line-2"}`} />
          </label>
          {tried && reasonError && <p id="review-reason-error" className="text-[14px] text-danger">{reasonError}</p>}

          {confirming ? (
            <div role="alertdialog" aria-labelledby="review-confirm" className="rounded-[var(--radius-field)] border border-warn/30 bg-warn-soft px-4 py-3">
              <p id="review-confirm" className="text-[15px] text-ink">{question}</p>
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
        </div>
      )}
      {error && <p role="alert" className="mt-3 text-[14px] text-danger">{error}</p>}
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
