"use client";

import { useState } from "react";

import { Notice } from "@/portal/ui";

import { getOperations, resetDemo } from "./api";
import { DeletionsCard } from "./delete-claim";
import { useRole } from "./role";
import {
  AGENT_LABEL, Badge, Card, LoadState, PageTitle, STATUS, buttonClass, dangerClass, moment, useLoad,
} from "./ui";

/** One number with its label. */
function Figure({ label, value, tone }: { label: string; value: string | number; tone?: string }) {
  return (
    <div>
      <div className={`text-[26px] font-bold tabular-nums ${tone ?? "text-ink"}`}>{value}</div>
      <div className="text-[13px] text-ink-3">{label}</div>
    </div>
  );
}

/**
 * How the agents are running (runs, failures, mean time, last errors) and the claims per status. The Admin
 * can reset the demo data here; re-running one agent on one claim is on the claim's page.
 */
export function OperationsPage() {
  const role = useRole();
  const ops = useLoad("operations", getOperations);

  return (
    <div className="mx-auto max-w-[1280px]">
      <PageTitle
        title="Operations"
        sub="Every agent run is logged with its result and its time. The models run on this computer: there is no API cost."
        actions={<button type="button" className={buttonClass} onClick={ops.reload}>Refresh</button>}
      />
      {ops.loading || ops.error ? <LoadState error={ops.error} /> : ops.data && (
        <div className="space-y-6">
          <div className="grid gap-6 md:grid-cols-2">
            {ops.data.agents.map((a) => (
              <Card key={a.agent} title={AGENT_LABEL[a.agent] ?? a.agent} sub={a.last_run ? `Last run ${moment(a.last_run)}` : "Never run"}>
                <div className="grid grid-cols-4 gap-4">
                  <Figure label="runs" value={a.runs} />
                  <Figure label="ok" value={a.ok} tone="text-ok" />
                  <Figure label="failed" value={a.error} tone={a.error ? "text-danger" : undefined} />
                  <Figure label="mean time" value={a.mean_seconds === null ? "—" : `${a.mean_seconds.toFixed(1)} s`} />
                </div>
                {a.last_errors.length > 0 && (
                  <div className="mt-4">
                    <div className="text-[13px] font-semibold text-ink-3">Last errors</div>
                    <ul className="mt-1 space-y-1">
                      {a.last_errors.map((e) => <li key={e} className="rounded bg-danger-soft px-2 py-1 text-[13px] text-danger">{e}</li>)}
                    </ul>
                  </div>
                )}
              </Card>
            ))}
          </div>
          <Card title="Claims by status">
            <div className="flex flex-wrap gap-3">
              {Object.entries(ops.data.claims_by_status).map(([status, count]) => (
                <span key={status} className="flex items-center gap-2 text-[15px]">
                  <Badge tone={STATUS[status]?.tone ?? "slate"}>{STATUS[status]?.label ?? status}</Badge>
                  <span className="tabular-nums">{count}</span>
                </span>
              ))}
            </div>
          </Card>
          {role === "admin" && <ResetCard onDone={ops.reload} />}
          {role === "admin" && <DeletionsCard />}
        </div>
      )}
    </div>
  );
}

/** Reset the demo data, after a second click that says what will be lost. */
function ResetCard({ onDone }: { onDone: () => void }) {
  const [confirming, setConfirming] = useState(false);
  const [working, setWorking] = useState(false);
  const [message, setMessage] = useState<{ tone: "ok" | "error"; text: string } | null>(null);

  function reset() {
    setWorking(true);
    setMessage(null);
    resetDemo()
      .then((r) => {
        setMessage({ tone: "ok", text: `Reset done: ${r.claims.length} claims loaded. The agents are reading them in the background.` });
        onDone();
      })
      .catch((e: Error) => setMessage({ tone: "error", text: e.message }))
      .finally(() => { setWorking(false); setConfirming(false); });
  }

  return (
    <Card title="Reset the demo data" sub="Start a demo from a known state">
      <p className="text-[15px] text-ink-2">
        Deletes every claim (including the ones sent from the portal), every evidence record and run, every added
        policy and every uploaded contract version. Then loads the 4 synthetic claims, their 4 policies and the
        general conditions version 1 again, and runs the agents on them. The record of deleted claims is kept.
      </p>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        {!confirming ? (
          <button type="button" className={buttonClass} onClick={() => setConfirming(true)}>Reset the demo data…</button>
        ) : (
          <>
            <button type="button" className={dangerClass} onClick={reset} disabled={working}>{working ? "Resetting…" : "Yes, delete and reload"}</button>
            <button type="button" className={buttonClass} onClick={() => setConfirming(false)} disabled={working}>Cancel</button>
          </>
        )}
      </div>
      {message && <div className="mt-4"><Notice tone={message.tone}>{message.text}</Notice></div>}
    </Card>
  );
}
