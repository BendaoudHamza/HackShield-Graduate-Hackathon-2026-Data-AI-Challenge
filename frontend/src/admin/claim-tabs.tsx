"use client";

import { useRef, type KeyboardEvent, type ReactNode } from "react";

import { getMessages, type AdminFile, type Claim, type DecisionOut } from "./api";
import type { Allowance } from "./decision-panel";
import type { Staff } from "./role";
import { Card, DECISION_LABEL, INCIDENT_LABEL, LoadState, moment, money, useLoad } from "./ui";
import { Alerts, AssignControl, Tags } from "./worklist";

export type TabKey = "summary" | "policy" | "files" | "messages" | "payments" | "history";
export const TABS: { key: TabKey; label: string }[] = [
  { key: "summary", label: "Summary" },
  { key: "policy", label: "Policy" },
  { key: "files", label: "Photos and documents" },
  { key: "messages", label: "Messages" },
  { key: "payments", label: "Payments" },
  { key: "history", label: "History" },
];

/** The tab list on the left (a row on small screens). Arrow keys move between tabs, as a tab list should. */
export function TabList({ tab, onTab, counts }: { tab: TabKey; onTab: (t: TabKey) => void; counts: Partial<Record<TabKey, number>> }) {
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  function key(e: KeyboardEvent) {
    const at = TABS.findIndex((t) => t.key === tab);
    const step = e.key === "ArrowDown" || e.key === "ArrowRight" ? 1 : e.key === "ArrowUp" || e.key === "ArrowLeft" ? -1 : 0;
    const to = e.key === "Home" ? 0 : e.key === "End" ? TABS.length - 1 : step ? (at + step + TABS.length) % TABS.length : -1;
    if (to < 0) return;
    e.preventDefault();
    onTab(TABS[to].key);
    refs.current[TABS[to].key]?.focus();
  }
  return (
    <div role="tablist" aria-label="Claim" aria-orientation="vertical" onKeyDown={key}
         className="relative flex min-w-0 gap-1 overflow-x-auto pb-1 lg:sticky lg:top-24 lg:flex-col lg:overflow-visible lg:pb-0">
      {TABS.map((t) => {
        const on = t.key === tab;
        return (
          <button key={t.key} ref={(el) => { refs.current[t.key] = el; }} type="button" role="tab" id={`tab-${t.key}`}
                  aria-selected={on} aria-controls={`panel-${t.key}`} tabIndex={on ? 0 : -1} onClick={() => onTab(t.key)}
                  className={`relative flex items-center justify-between gap-3 whitespace-nowrap rounded-[var(--radius-field)] px-3 py-2 text-left text-[15px] font-medium transition ${
                    on ? "bg-surface text-ink shadow-[0_0_0_1px_var(--color-line)]" : "text-ink-2 hover:bg-paper-2 hover:text-ink"}`}>
            {on && <span aria-hidden className="absolute inset-y-2 left-0 hidden w-[3px] rounded-full bg-brand lg:block" />}
            {t.label}
            {counts[t.key] !== undefined && <span className="rounded-full bg-paper-2 px-1.5 text-[12px] tabular-nums text-ink-2">{counts[t.key]}</span>}
          </button>
        );
      })}
    </div>
  );
}

export function TabPanel({ tab, current, children }: { tab: TabKey; current: TabKey; children: ReactNode }) {
  if (tab !== current) return null;
  return <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} tabIndex={-1} className="min-w-0 space-y-6">{children}</div>;
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-[13px] font-semibold uppercase tracking-[0.06em] text-ink-3">{label}</dt>
      <dd className="mt-1 text-[15px] text-ink">{children}</dd>
    </div>
  );
}

/** The photos' state: how many of the 3 guided photos came, and how many the customer must replace. */
export function photoStatus(files: AdminFile[]): { text: string; bad: number } {
  const photos = files.filter((f) => f.group === "photo");
  const bad = photos.filter((f) => !f.stored || f.quality === "low").length;
  const text = photos.length === 0 ? "No photo" : `${photos.length} photo${photos.length === 1 ? "" : "s"}${bad ? `, ${bad} to replace` : ", all usable"}`;
  return { text, bad };
}

/**
 * The card at the top of a claim: the car, the kind of claim, the deductible, who has it, the photos' state (with a
 * button to look at them), its tags and the tasks that wait on it.
 */
export function SummaryCard({ claim, staff, onReviewPhotos, onSaved }: {
  claim: Claim;
  staff: Staff | null;
  onReviewPhotos: () => void;
  onSaved: () => void;
}) {
  const photos = photoStatus(claim.files);
  return (
    <section aria-label="Claim summary" className="rounded-[var(--radius-card)] border border-line bg-surface px-6 py-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <Tags tags={claim.tags} />
        <button type="button" onClick={onReviewPhotos}
                className="h-9 rounded-[var(--radius-field)] bg-brand px-3.5 text-[14px] font-semibold text-white transition hover:bg-brand-hover">
          Review photos
        </button>
      </div>
      <dl className="mt-4 grid gap-x-6 gap-y-4 sm:grid-cols-2 xl:grid-cols-5">
        <Field label="Car">
          {claim.vehicle_model ?? <span className="text-ink-3">Not in the files</span>}
          {claim.vehicle_model && <span className="block text-[13px] text-ink-3">read from a document</span>}
        </Field>
        <Field label="Claim type">{(claim.incident_type && INCIDENT_LABEL[claim.incident_type]) ?? claim.incident_type ?? "—"}</Field>
        <Field label="Deductible">{claim.policy ? money(claim.policy.deductible_eur) : <span className="text-ink-3">No policy</span>}</Field>
        <Field label="Assigned to">
          <span className="block">{claim.assigned?.name ?? <span className="text-ink-3">Nobody</span>}</span>
          {staff && <div className="mt-1.5"><AssignControl key={claim.assigned?.username ?? "none"} claimId={claim.claim_id} assigned={claim.assigned} staff={staff} onSaved={onSaved} /></div>}
        </Field>
        <Field label="Photos">
          <span className={photos.bad ? "font-semibold text-warn" : ""}>{photos.text}</span>
        </Field>
      </dl>
      {claim.alerts.length > 0 && (
        <div className="mt-4 border-t border-line pt-4">
          <h2 className="mb-1.5 text-[13px] font-semibold uppercase tracking-[0.06em] text-ink-3">Tasks</h2>
          <Alerts alerts={claim.alerts} />
        </div>
      )}
    </section>
  );
}

/** The emails sent (or queued) to the customer about this claim. */
export function MessagesTab({ claimId }: { claimId: string }) {
  const { data, error, loading } = useLoad(`messages:${claimId}`, () => getMessages(claimId));
  return (
    <Card title="Messages" sub="Emails to the customer about this claim, newest first">
      {loading || error ? <LoadState error={error} /> : !data?.length ? (
        <p className="text-[15px] text-ink-3">No message yet. The confirmation email is sent when a claim comes from the portal.</p>
      ) : (
        <ul className="divide-y divide-line">
          {data.map((m, i) => (
            <li key={i} className="py-4 first:pt-0 last:pb-0">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <span className="font-semibold text-ink">{m.subject}</span>
                <span className="text-[13px] text-ink-3">{moment(m.created_at)} · {m.sent ? "sent" : "queued (no mail server set up)"}</span>
              </div>
              <div className="text-[13.5px] text-ink-3">To {m.to_address}</div>
              <details className="mt-1.5">
                <summary className="cursor-pointer text-[14px] font-semibold text-brand">Read the email</summary>
                <pre className="mt-2 whitespace-pre-wrap rounded-[var(--radius-field)] bg-paper-2 px-4 py-3 font-sans text-[14px] text-ink-2">{m.body}</pre>
              </details>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

/**
 * What will be paid: the settled decision (a person's review, or an automatic decision) and how the contract
 * amount is worked out. VeriClaim does not send money: this is what the payment system is told to pay.
 */
export function PaymentsTab({ decision, allowance }: { decision: DecisionOut | null; allowance: Allowance }) {
  const settled = [...(decision?.reviews ?? [])].reverse().find((r) => r.action === "confirm" || r.action === "override");
  const automatic = decision && decision.waiting_for === null && !settled && decision.record.route === "automatic";
  const outcome = settled?.decision ?? (automatic ? decision.record.decision : null);
  const amount = settled ? settled.eligible_amount_eur : automatic ? decision.record.eligible_amount_eur : null;
  return (
    <Card title="Payments" sub="What the decision says to pay">
      {!outcome ? (
        <p className="text-[15px] text-ink-2">No payment yet: the decision is not settled.</p>
      ) : outcome === "not_covered" ? (
        <p className="text-[15px] text-ink-2">Nothing to pay: <strong className="text-ink">{DECISION_LABEL.not_covered}</strong>.</p>
      ) : (
        <div>
          <div className="text-[13px] font-semibold uppercase tracking-[0.06em] text-ink-3">To pay</div>
          <div className="mt-1 font-serif text-[30px] font-semibold text-ink tabular">{money(amount) ?? "—"}</div>
          <p className="mt-1 text-[14.5px] text-ink-2">
            {settled ? `Decided by ${settled.reviewer} ${moment(settled.reviewed_at)}.` : "Decided automatically."}
          </p>
        </div>
      )}
      <dl className="mt-5 grid gap-x-6 gap-y-2 border-t border-line pt-4 text-[14.5px] sm:grid-cols-[200px_1fr]">
        <dt className="text-ink-3">Amount claimed</dt><dd className="tabular">{money(allowance.claimed) ?? "—"}</dd>
        <dt className="text-ink-3">Repair estimate read</dt><dd className="tabular">{money(allowance.estimate) ?? "—"}</dd>
        <dt className="text-ink-3">Deductible</dt><dd className="tabular">{money(allowance.deductible) ?? "—"}</dd>
        <dt className="text-ink-3">The contract allows</dt><dd className="font-semibold tabular">{money(allowance.amount) ?? "—"}</dd>
      </dl>
      <p className="mt-4 text-[13.5px] text-ink-3">VeriClaim records the amount; the payment itself is made by the insurer&apos;s payment system.</p>
    </Card>
  );
}
