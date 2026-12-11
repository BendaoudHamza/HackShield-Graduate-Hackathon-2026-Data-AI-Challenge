"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { Notice } from "@/portal/ui";

import { listClaims, type ClaimRow } from "./api";
import { ROLES, useRole, type Queue } from "./role";
import {
  Badge, DECISION_LABEL, Flags, INCIDENT_LABEL, LoadState, PageTitle, ROUTE,
  buttonClass, day, moment, money, queueOf, useLoad,
} from "./ui";

/** The queues of the list: every claim, then the route of the latest decision. */
const FILTERS: { value: Queue; label: string }[] = [
  { value: "", label: "All" },
  { value: "human_review", label: "Needs a handler" },
  { value: "fraud_review", label: "Fraud check" },
  { value: "automatic", label: "Settled automatically" },
  { value: "undecided", label: "Not decided" },
];

const EMPTY: Record<Queue, string> = {
  "": "No claim yet. Claims sent from the customer portal appear here.",
  human_review: "No claim is waiting for a person right now.",
  fraud_review: "No claim is flagged for fraud right now.",
  automatic: "No claim was decided automatically yet.",
  undecided: "Every claim has a decision.",
};

/** The colour of each fraud risk; the words say the same, the colour only helps to scan the list. */
const RISK: Record<string, string> = { high: "text-danger", medium: "text-warn", low: "text-ink-3" };

/** The latest decision of a claim: its route (the queue), what was decided, and the fraud risk. */
function Decision({ claim }: { claim: ClaimRow }) {
  const d = claim.decision;
  if (!d) return <Badge>{ROUTE.undecided.label}</Badge>;
  const route = ROUTE[d.route] ?? { label: d.route, tone: "slate" as const };
  return (
    <div className="space-y-1">
      <Badge tone={route.tone}>{route.label}</Badge>
      <div className="text-[13px] text-ink-2">{DECISION_LABEL[d.decision] ?? d.decision}</div>
      {d.fraud_risk !== "unknown" && (
        <div className={`flex items-center gap-1.5 whitespace-nowrap text-[13px] ${RISK[d.fraud_risk] ?? "text-ink-3"}`}>
          <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-current" />
          {d.fraud_risk.charAt(0).toUpperCase() + d.fraud_risk.slice(1)} fraud risk
        </div>
      )}
    </div>
  );
}

/**
 * Every claim, newest first, with its latest decision, its step 1 result and what the agents did. Each role starts
 * on its queue: a claims handler on the claims sent to a person, a fraud analyst on the claims flagged for fraud.
 */
export function ClaimsList() {
  const role = useRole();
  const router = useRouter();
  const [queue, setQueue] = useState<Queue>(role ? ROLES[role].queue : "");
  const { data: all, error, loading, reload } = useLoad("claims", () => listClaims());
  // Back from deleting a claim: say it is gone.
  const deleted = useSearchParams().get("deleted");
  const count = (value: Queue) => (all ?? []).filter((c) => value === "" || queueOf(c) === value).length;
  const data = all?.filter((c) => queue === "" || queueOf(c) === queue);
  const subtitle = role === "claims_handler" ? "Start with the claims the system sent to a person."
    : role === "fraud_analyst" ? "Start with the claims flagged for possible fraud." : "Every claim, newest first.";

  return (
    <div className="mx-auto max-w-[1280px]">
      <PageTitle
        title="Claims"
        sub={subtitle}
        actions={<button type="button" className={buttonClass} onClick={reload}>Refresh</button>}
      />
      {deleted && <div role="status" className="mb-4"><Notice tone="ok">Claim {deleted} was deleted. The record is on the Operations page.</Notice></div>}

      <div role="group" aria-label="Filter by queue" className="mb-4 inline-flex flex-wrap gap-1 rounded-[var(--radius-field)] border border-line-2 bg-surface p-1">
        {FILTERS.map((f) => {
          const active = queue === f.value;
          return (
            <button
              key={f.value || "all"}
              type="button"
              aria-pressed={active}
              onClick={() => setQueue(f.value)}
              className={`inline-flex items-center gap-2 rounded-md px-3.5 py-1.5 text-[14px] font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus ${
                active ? "bg-brand text-white" : "text-ink-2 hover:bg-paper-2"}`}
            >
              {f.label}
              {all && (
                <span className={`rounded-full px-1.5 text-[12px] tabular-nums ${active ? "bg-white/20 text-white" : "bg-paper-2 text-ink-2"}`}>
                  {count(f.value)}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {loading || error ? <LoadState error={error} /> : data && data.length === 0 ? (
        <div className="rounded-[var(--radius-card)] border border-dashed border-line-2 bg-surface px-6 py-12 text-center text-ink-3">
          {EMPTY[queue]}
        </div>
      ) : (
        <div className="overflow-x-auto rounded-[var(--radius-card)] border border-line bg-surface">
          <table className="w-full min-w-[820px] text-left text-[15px]">
            <thead className="whitespace-nowrap border-b border-line bg-paper-2/50 text-[12.5px] font-semibold uppercase tracking-[0.08em] text-ink-3">
              <tr>
                <th className="px-4 py-3">Claim</th>
                <th className="px-4 py-3">Incident</th>
                <th className="px-4 py-3 text-right">Amount</th>
                <th className="px-4 py-3">Decision</th>
                <th className="px-4 py-3">To look at</th>
                <th className="px-4 py-3">Received</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {data?.map((c) => (
                <tr
                  key={c.claim_id}
                  onClick={() => router.push(`/admin/claims/${encodeURIComponent(c.claim_id)}`)}
                  className="cursor-pointer align-top hover:bg-paper-2"
                >
                  <td className="px-4 py-3">
                    <Link href={`/admin/claims/${encodeURIComponent(c.claim_id)}`} className="whitespace-nowrap font-semibold text-brand hover:underline"
                          onClick={(e) => e.stopPropagation()}>
                      {c.claim_id}
                    </Link>
                    <div className="text-[13px] text-ink-3">{c.policy_id ?? "no policy"}</div>
                  </td>
                  <td className="px-4 py-3">
                    <div>{(c.incident_type && INCIDENT_LABEL[c.incident_type]) ?? c.incident_type ?? "—"}</div>
                    <div className="whitespace-nowrap text-[13px] text-ink-3">{day(c.incident_date) ?? "no date"}</div>
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 text-right tabular-nums">{money(c.estimated_amount_eur) ?? "—"}</td>
                  <td className="px-4 py-3"><Decision claim={c} /></td>
                  <td className="px-4 py-3"><Flags flags={c.attention} compact /></td>
                  <td className="whitespace-nowrap px-4 py-3 text-[14px] text-ink-2">{moment(c.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
