import {
  CheckCircle2,
  CircleDashed,
  FastForward,
  Loader2,
  XCircle,
} from "lucide-react";

import type { ClaimRunRecord } from "../../api/types";

type StepVisualState =
  | "completed"
  | "preliminary"
  | "skipped"
  | "active"
  | "failed"
  | "unavailable";

interface StageItem {
  code: string;
  label: string;
  state: StepVisualState;
  detail: string;
}

function deriveStages(run: ClaimRunRecord): StageItem[] {
  const result = run.result;

  if (run.status === "pending" || run.status === "running") {
    const isRunning = run.status === "running";
    return [
      { code: "S0", label: "Intake", state: "completed", detail: "Claim accepted" },
      { code: "S1", label: "Basic Facts", state: isRunning ? "active" : "unavailable", detail: isRunning ? "In progress" : "Queued" },
      { code: "S2A/B", label: "Policy & Fraud L1", state: "unavailable", detail: "Waiting" },
      { code: "S3", label: "Prelim & Gate", state: "unavailable", detail: "Waiting" },
      { code: "S4", label: "Full Analysis", state: "unavailable", detail: "Waiting" },
      { code: "S5A/B", label: "Coverage & L2", state: "unavailable", detail: "Waiting" },
      { code: "S6", label: "DecisionRouter", state: "unavailable", detail: "Waiting" },
    ];
  }

  if (run.status === "failed" || !result) {
    return [
      { code: "S0", label: "Intake", state: "completed", detail: "Claim accepted" },
      { code: "S1", label: "Basic Facts", state: "unavailable", detail: "Not available" },
      { code: "S2A/B", label: "Policy & Fraud L1", state: "unavailable", detail: "Not available" },
      { code: "S3", label: "Prelim & Gate", state: "unavailable", detail: "Not available" },
      { code: "S4", label: "Full Analysis", state: "failed", detail: "Run failed" },
      { code: "S5A/B", label: "Coverage & L2", state: "unavailable", detail: "Not executed" },
      { code: "S6", label: "DecisionRouter", state: "unavailable", detail: "Not executed" },
    ];
  }

  const gateRan = result.early_exit_mode !== "disabled";
  const earlyExit = result.early_exit_used;

  return [
    {
      code: "S0",
      label: "Intake",
      state: "completed",
      detail: `${run.claim_summary.attachment_count} attachment(s)`,
    },
    {
      code: "S1",
      label: "Basic Facts",
      state: result.basic_facts ? "completed" : "skipped",
      detail: result.basic_facts ? "Projected" : "Disabled mode",
    },
    {
      code: "S2A/B",
      label: "Policy & Fraud L1",
      state: "completed",
      detail: `${result.policy_package.resolution_status} · L1 ${result.fraud_l1.risk}`,
    },
    {
      code: "S3",
      label: "Prelim & Gate",
      state: gateRan ? "completed" : "skipped",
      detail: gateRan
        ? earlyExit
          ? "7/7 guards passed"
          : `${result.early_exit_mode} (${result.early_exit_evaluation?.failed_guard_ids.length ?? 0} failed)`
        : "Disabled mode",
    },
    {
      code: "S4",
      label: "Full Analysis",
      state: earlyExit ? "skipped" : result.final_analysis ? "completed" : "unavailable",
      detail: earlyExit
        ? "Skipped — Early Exit"
        : result.final_analysis
          ? result.final_analysis.validation_passed
            ? "Validated"
            : "Rejected / Review"
          : "Not available",
    },
    {
      code: "S5A/B",
      label: "Coverage & L2",
      state: earlyExit ? "preliminary" : "completed",
      detail: earlyExit
        ? "Prelim cov · L1 only"
        : `${result.coverage_assessment.decision} · L2 ${result.fraud_assessment.risk}`,
    },
    {
      code: "S6",
      label: "DecisionRouter",
      state: "completed",
      detail: result.final_decision.final_route.replace("_", " "),
    },
  ];
}

const STATE_STYLES: Record<StepVisualState, string> = {
  completed: "border-emerald-200 bg-emerald-50/70 text-emerald-950",
  preliminary: "border-blue-200 bg-blue-50/70 text-blue-950",
  skipped: "border-slate-200 bg-slate-50 text-slate-600",
  active: "border-blue-300 bg-blue-50 text-blue-900",
  failed: "border-rose-200 bg-rose-50 text-rose-900",
  unavailable: "border-slate-200 bg-white text-slate-500",
};

function StepIcon({ state }: { state: StepVisualState }) {
  switch (state) {
    case "completed":
      return <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-700" aria-hidden="true" />;
    case "preliminary":
      return <FastForward className="h-3.5 w-3.5 shrink-0 text-blue-700" aria-hidden="true" />;
    case "skipped":
      return <FastForward className="h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden="true" />;
    case "active":
      return <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-blue-700" aria-hidden="true" />;
    case "failed":
      return <XCircle className="h-3.5 w-3.5 shrink-0 text-rose-700" aria-hidden="true" />;
    case "unavailable":
      return <CircleDashed className="h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden="true" />;
  }
}

export function PipelineStepper({ run }: { run: ClaimRunRecord }) {
  const stages = deriveStages(run);

  return (
    <section aria-label="Pipeline execution stages" className="vc-surface p-3.5">
      <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-[#64748B]">
          Pipeline Execution Path (S0–S6)
        </h2>
        {run.result?.early_exit_used ? (
          <span className="rounded border border-blue-200 bg-blue-50 px-2 py-0.5 text-[11px] font-medium text-blue-900">
            Guarded Early Exit — S4 Deep Analysis &amp; Fraud L2 Skipped
          </span>
        ) : run.result ? (
          <span className="text-[11px] text-[#64748B]">
            Decision basis:{" "}
            <code className="font-mono-code text-[#0F2942]">
              {run.result.decision_basis}
            </code>
          </span>
        ) : null}
      </div>

      <ol className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-7">
        {stages.map((stage) => (
          <li
            key={stage.code}
            className={`rounded-md border px-2.5 py-2 ${STATE_STYLES[stage.state]}`}
          >
            <div className="flex items-center justify-between gap-1">
              <span className="font-mono-code text-[11px] font-semibold">
                {stage.code}
              </span>
              <StepIcon state={stage.state} />
            </div>
            <p className="mt-1 text-xs font-medium leading-tight">{stage.label}</p>
            <p className="mt-0.5 truncate text-[11px] opacity-80" title={stage.detail}>
              {stage.detail}
            </p>
          </li>
        ))}
      </ol>
    </section>
  );
}
