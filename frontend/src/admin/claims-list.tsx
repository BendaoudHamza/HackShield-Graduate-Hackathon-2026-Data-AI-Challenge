"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { listClaims, type ClaimRow, type LastRun } from "./api";
import { ROLES, useRole, type Queue } from "./role";
import {
  AGENT_LABEL, Badge, DECISION_LABEL, INCIDENT_LABEL, LoadState, MISSING_LABEL, PageTitle, ROUTE, STATUS,
  buttonClass, day, moment, money, queueOf, useLoad,
} from "./ui";

/** The queues of the list: every claim, then the route of the latest decision. */
const FILTERS: { value: Queue; label: string }[] = [
  { value: "", label: "All" },
  { value: "human_review", label: "Human review" },
  { value: "fraud_review", label: "Fraud review" },
  { value: "automatic", label: "Automatic" },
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
const RISK: Record<string, string> = { high: "text-rose-700", medium: "text-amber-700", low: "text-slate-500" };

/** The latest decision of a claim: its route (the queue), what was decided, and the fraud risk. */
function Decision({ claim }: { claim: ClaimRow }) {
  const d = claim.decision;
  if (!d) return <Badge>{ROUTE.undecided.label}</Badge>;
  const route = ROUTE[d.route] ?? { label: d.route, tone: "slate" as const };
  return (
    <div className="space-y-1">
      <Badge tone={route.tone}>{route.label}</Badge>
      <div className="text-[13px] text-slate-600">{DECISION_LABEL[d.decision] ?? d.decision}</div>
      {d.fraud_risk !== "unknown" && (
        <div className={`flex items-center gap-1.5 whitespace-nowrap text-[13px] ${RISK[d.fraud_risk] ?? "text-slate-500"}`}>
          <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-current" />
          {d.fraud_risk.charAt(0).toUpperCase() + d.fraud_risk.slice(1)} fraud risk
        </div>
      )}
    </div>
  );
}

/** One agent's last run on a claim: ok, failed, or not run yet. */
function RunBadge({ agent, run }: { agent: string; run?: LastRun }) {
  const name = AGENT_LABEL[agent]?.replace(" agent", "") ?? agent;
  if (!run) return <Badge>{name}: not run</Badge>;
  return <Badge tone={run.status === "ok" ? "green" : "red"}>{name}: {run.status === "ok" ? `${run.evidence_count} rec.` : "error"}</Badge>;
}

/** The step 1 result of a claim: its status, its error state and what is missing. */
function StepOne({ claim }: { claim: ClaimRow }) {
  const status = STATUS[claim.status] ?? { label: claim.status, tone: "slate" as const };
  return (
    <div className="space-y-1">
      <Badge tone={status.tone}>{status.label}</Badge>
      {claim.error_state && <div className="text-[13px] text-rose-700">{claim.error_state.replace("_", " ")}</div>}
      {claim.missing_documents.length > 0 && (
        <div className="text-[13px] text-slate-600">
          Missing: {claim.missing_documents.map((m) => MISSING_LABEL[m] ?? m).join(", ")}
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

      <div role="group" aria-label="Filter by queue" className="mb-4 inline-flex flex-wrap gap-1 rounded-lg border border-slate-300 bg-white p-1">
        {FILTERS.map((f) => {
          const active = queue === f.value;
          return (
            <button
              key={f.value || "all"}
              type="button"
              aria-pressed={active}
              onClick={() => setQueue(f.value)}
              className={`inline-flex items-center gap-2 rounded-md px-3.5 py-1.5 text-[14px] font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 ${
                active ? "bg-slate-900 text-white" : "text-slate-700 hover:bg-slate-50"}`}
            >
              {f.label}
              {all && (
                <span className={`rounded-full px-1.5 text-[12px] tabular-nums ${active ? "bg-white/20 text-white" : "bg-slate-100 text-slate-600"}`}>
                  {count(f.value)}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {loading || error ? <LoadState error={error} /> : data && data.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white px-6 py-12 text-center text-slate-500">
          {EMPTY[queue]}
        </div>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <table className="w-full min-w-[960px] text-left text-[15px]">
            <thead className="whitespace-nowrap border-b border-slate-200 bg-slate-50 text-[13px] font-semibold tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3">Claim</th>
                <th className="px-4 py-3">Incident</th>
                <th className="px-4 py-3 text-right">Amount</th>
                <th className="px-4 py-3">Decision</th>
                <th className="px-4 py-3">Step 1 check</th>
                <th className="px-4 py-3">Agents</th>
                <th className="px-4 py-3 text-right">Records</th>
                <th className="px-4 py-3">Sent</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data?.map((c) => (
                <tr
                  key={c.claim_id}
                  onClick={() => router.push(`/admin/claims/${encodeURIComponent(c.claim_id)}`)}
                  className="cursor-pointer align-top hover:bg-slate-50"
                >
                  <td className="px-4 py-3">
                    <Link href={`/admin/claims/${encodeURIComponent(c.claim_id)}`} className="whitespace-nowrap font-semibold text-blue-700 hover:underline"
                          onClick={(e) => e.stopPropagation()}>
                      {c.claim_id}
                    </Link>
                    <div className="text-[13px] text-slate-500">{c.policy_id ?? "no policy"}</div>
                  </td>
                  <td className="px-4 py-3">
                    <div>{(c.incident_type && INCIDENT_LABEL[c.incident_type]) ?? c.incident_type ?? "—"}</div>
                    <div className="whitespace-nowrap text-[13px] text-slate-500">{day(c.incident_date) ?? "no date"}</div>
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 text-right tabular-nums">{money(c.estimated_amount_eur) ?? "—"}</td>
                  <td className="px-4 py-3"><Decision claim={c} /></td>
                  <td className="px-4 py-3"><StepOne claim={c} /></td>
                  <td className="px-4 py-3">
                    <div className="flex flex-col items-start gap-1">
                      <RunBadge agent="image_agent" run={c.last_runs.image_agent} />
                      <RunBadge agent="document_agent" run={c.last_runs.document_agent} />
                    </div>
                  </td>
                  <td className="px-4 py-3 text-right tabular-nums">{c.evidence_count}</td>
                  <td className="whitespace-nowrap px-4 py-3 text-[14px] text-slate-600">{moment(c.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
