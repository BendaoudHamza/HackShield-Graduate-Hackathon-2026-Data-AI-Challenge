"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Notice } from "@/portal/ui";

import { listClaims, type ClaimRow, type LastRun } from "./api";
import { useRole } from "./role";
import {
  AGENT_LABEL, Badge, INCIDENT_LABEL, LoadState, MISSING_LABEL, PageTitle, STATUS, buttonClass, day, moment, money,
  useLoad,
} from "./ui";

const FILTERS = [
  { value: "", label: "All" },
  { value: "human_review", label: "Human review" },
  { value: "received", label: "Received" },
];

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
 * Every claim, newest first, with its step 1 result and what the agents did. A claims handler starts on the
 * claims sent to a person.
 */
export function ClaimsList() {
  const role = useRole();
  const router = useRouter();
  const [status, setStatus] = useState(role === "claims_handler" ? "human_review" : "");
  const { data, error, loading, reload } = useLoad(`claims:${status}`, () => listClaims(status || undefined));

  return (
    <div className="mx-auto max-w-[1280px]">
      <PageTitle
        title="Claims"
        sub={role === "claims_handler" ? "Start with the claims sent to a person." : "Every claim, newest first."}
        actions={<button type="button" className={buttonClass} onClick={reload}>Refresh</button>}
      />

      {role === "fraud_analyst" && (
        <div className="mb-5">
          <Notice tone="info">
            No claim is routed to fraud review yet: the fraud score and the arbiter come in the next phase. Until
            then you can read every claim and what the agents found.
          </Notice>
        </div>
      )}

      <div role="group" aria-label="Filter by status" className="mb-4 inline-flex rounded-lg border border-slate-300 bg-white p-1">
        {FILTERS.map((f) => (
          <button
            key={f.value}
            type="button"
            aria-pressed={status === f.value}
            onClick={() => setStatus(f.value)}
            className={`rounded-md px-3.5 py-1.5 text-[14px] font-medium ${
              status === f.value ? "bg-slate-900 text-white" : "text-slate-700 hover:bg-slate-50"}`}
          >
            {f.label}
          </button>
        ))}
      </div>

      {loading || error ? <LoadState error={error} /> : data && data.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white px-6 py-12 text-center text-slate-500">
          {status === "human_review" ? "No claim is waiting for a person right now." : "No claim here."}
        </div>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <table className="w-full min-w-[960px] text-left text-[15px]">
            <thead className="border-b border-slate-200 bg-slate-50 text-[13px] font-semibold tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3">Claim</th>
                <th className="px-4 py-3">Incident</th>
                <th className="px-4 py-3 text-right">Amount</th>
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
