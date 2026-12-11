import {
  AlertCircle,
  ArrowLeft,
  BrainCircuit,
  Check,
  Copy,
  FileSearch,
  Loader2,
  Scale,
} from "lucide-react";
import { useCallback, useState } from "react";
import { Link, NavLink, Outlet, useParams } from "react-router-dom";

import { ApiClientError } from "../../api/client";
import { useRunDetail } from "../../api/hooks";
import { formatUtcTimestamp } from "../../utils/format";
import { EmptyState } from "../common/EmptyState";
import { ErrorState } from "../common/ErrorState";
import { LoadingState } from "../common/LoadingState";
import {
  CoverageBadge,
  EarlyExitBadge,
  ExecutionModeBadge,
  FraudRiskBadge,
  RouteBadge,
  RunStatusBadge,
  SourceKindBadge,
} from "../common/StatusBadge";
import { PipelineStepper } from "./PipelineStepper";
import {
  type ProvenanceSelection,
  WorkspaceContext,
} from "./ProvenanceContext";
import { ProvenanceDrawer } from "./ProvenanceDrawer";

export function ClaimWorkspaceLayout() {
  const { runId } = useParams<{ runId: string }>();
  const [copied, setCopied] = useState(false);
  const [provenance, setProvenance] = useState<ProvenanceSelection | null>(null);

  const runQuery = useRunDetail(runId ?? null);

  const inspectEvidence = useCallback((evidenceId: string) => {
    setProvenance({ kind: "evidence", id: evidenceId });
  }, []);

  const inspectClause = useCallback((clauseId: string) => {
    setProvenance({ kind: "clause", id: clauseId });
  }, []);

  const handleCopyRunId = async (value: string) => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  };

  if (!runId) {
    return (
      <EmptyState
        title="Missing run identifier"
        description="Select a claim run from Claims Management to open its workspace."
        action={
          <Link
            to="/claims"
            className="inline-flex items-center rounded-md bg-[#0F2942] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#163A5C]"
          >
            Back to Claims
          </Link>
        }
      />
    );
  }

  if (runQuery.isLoading) {
    return <LoadingState label={`Loading claim workspace (${runId})...`} />;
  }

  if (runQuery.isError) {
    const isNotFound =
      runQuery.error instanceof ApiClientError && runQuery.error.status === 404;
    if (isNotFound) {
      return (
        <div className="space-y-4">
          <Link
            to="/claims"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-[#1D4ED8] hover:underline"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to Claims Management
          </Link>
          <EmptyState
            title={`Run "${runId}" was not found`}
            description="This run ID does not exist in the active in-memory API session. Note that restarting the backend clears previous runs."
            action={
              <Link
                to="/"
                className="inline-flex items-center rounded-md bg-[#0F2942] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#163A5C]"
              >
                Go to Claims Overview
              </Link>
            }
          />
        </div>
      );
    }
    return (
      <div className="space-y-4">
        <Link
          to="/claims"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-[#1D4ED8] hover:underline"
        >
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          Back to Claims Management
        </Link>
        <ErrorState
          title="Unable to load claim run"
          error={runQuery.error}
          onRetry={() => void runQuery.refetch()}
        />
      </div>
    );
  }

  const run = runQuery.data;
  if (!run) {
    return null;
  }

  const decision = run.result?.final_decision ?? null;
  const isActive = run.status === "pending" || run.status === "running";

  const tabs = [
    {
      to: `/claims/${encodeURIComponent(run.run_id)}/details`,
      label: "Evidence & Policy",
      icon: FileSearch,
    },
    {
      to: `/claims/${encodeURIComponent(run.run_id)}/ai-analysis`,
      label: "AI Analysis",
      icon: BrainCircuit,
    },
    {
      to: `/claims/${encodeURIComponent(run.run_id)}/decision`,
      label: "Decision Review",
      icon: Scale,
    },
  ] as const;

  return (
    <WorkspaceContext.Provider value={{ run, inspectEvidence, inspectClause }}>
      <div className="space-y-5">
        {/* Back link & Workspace Header */}
        <div className="space-y-3">
          <Link
            to="/claims"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-[#1D4ED8] hover:underline"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to Claims Management
          </Link>

          <header className="vc-surface p-5">
            <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center gap-2.5">
                  <h1 className="font-mono-code text-xl font-semibold tracking-tight text-[#0F2942]">
                    {run.claim_id}
                  </h1>
                  <RunStatusBadge value={run.status} />
                  <SourceKindBadge value={run.execution_metadata.source_kind} />
                  <ExecutionModeBadge
                    mode={run.execution_metadata.llm_mode}
                    model={run.execution_metadata.llm_model}
                  />
                  <EarlyExitBadge
                    mode={run.execution_metadata.early_exit_mode}
                    used={run.result?.early_exit_used}
                  />
                </div>

                <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-[#64748B]">
                  <span className="inline-flex items-center gap-1.5">
                    <span>Run ID:</span>
                    <code className="font-mono-code text-[#0F172A]">{run.run_id}</code>
                    <button
                      type="button"
                      onClick={() => void handleCopyRunId(run.run_id)}
                      aria-label="Copy run ID"
                      className="inline-flex items-center gap-1 rounded border border-[#E2E8F0] bg-[#F8FAFC] px-1.5 py-0.5 text-[11px] font-medium text-[#475569] hover:bg-slate-100"
                    >
                      {copied ? (
                        <>
                          <Check className="h-3 w-3 text-emerald-700" aria-hidden="true" />
                          Copied
                        </>
                      ) : (
                        <>
                          <Copy className="h-3 w-3" aria-hidden="true" />
                          Copy
                        </>
                      )}
                    </button>
                  </span>
                  <span>
                    Policy:{" "}
                    <code className="font-mono-code text-[#0F172A]">
                      {run.claim_summary.policy_id}
                    </code>
                  </span>
                  <span className="vc-tabular">
                    Created: {formatUtcTimestamp(run.created_at)}
                  </span>
                </div>
              </div>

              {decision ? (
                <div className="flex flex-wrap items-center gap-2 lg:justify-end">
                  <CoverageBadge value={decision.coverage_decision} />
                  <FraudRiskBadge value={decision.fraud_risk} />
                  <RouteBadge value={decision.final_route} />
                </div>
              ) : null}
            </div>
          </header>
        </div>

        {/* S0-S6 Pipeline Stepper */}
        <PipelineStepper run={run} />

        {/* Live pending / running banner */}
        {isActive ? (
          <div
            role="status"
            aria-live="polite"
            className="vc-surface flex items-center gap-3 border-l-4 border-l-[#1D4ED8] px-5 py-4 text-sm text-[#0F2942]"
          >
            <Loader2 className="h-4 w-4 shrink-0 animate-spin text-[#1D4ED8]" aria-hidden="true" />
            <div>
              <p className="font-medium">
                Pipeline execution is currently {run.status}…
              </p>
              <p className="mt-0.5 text-xs text-[#64748B]">
                Final coverage, fraud, and routing assessments will appear automatically as
                soon as the backend completes processing.
              </p>
            </div>
          </div>
        ) : null}

        {/* Failed run sanitized error banner */}
        {run.status === "failed" ? (
          <div
            role="alert"
            className="rounded-lg border border-rose-200 bg-rose-50 px-5 py-4 text-rose-950"
          >
            <div className="flex items-start gap-3">
              <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-700" aria-hidden="true" />
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-sm font-semibold">Claim pipeline execution failed</h2>
                  {run.error?.error_code ? (
                    <span className="font-mono-code rounded bg-rose-100 px-1.5 py-0.5 text-xs text-rose-800">
                      {run.error.error_code}
                    </span>
                  ) : null}
                </div>
                <p className="mt-1 text-sm text-rose-900">
                  {run.error?.message ?? "No additional error detail was reported by the API."}
                </p>
                {run.error?.source_ref ? (
                  <p className="font-mono-code mt-1 text-xs text-rose-800">
                    Source: {run.error.source_ref}
                  </p>
                ) : null}
              </div>
            </div>
          </div>
        ) : null}

        {/* Deep-linked Workspace Tabs */}
        <nav
          aria-label="Claim workspace sections"
          className="flex gap-1 overflow-x-auto border-b border-[#E2E8F0]"
        >
          {tabs.map((tab) => {
            const Icon = tab.icon;
            return (
              <NavLink
                key={tab.to}
                to={tab.to}
                className={({ isActive: tabActive }) =>
                  `inline-flex items-center gap-2 border-b-2 px-4 py-2.5 text-sm font-medium whitespace-nowrap transition-colors ${
                    tabActive
                      ? "border-[#0F2942] text-[#0F2942]"
                      : "border-transparent text-[#64748B] hover:border-slate-300 hover:text-[#0F172A]"
                  }`
                }
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                {tab.label}
              </NavLink>
            );
          })}
        </nav>

        {/* Active tab content */}
        <Outlet />
      </div>

      {/* Reusable Right-Side Provenance Inspector Drawer */}
      <ProvenanceDrawer
        selection={provenance}
        run={run}
        onClose={() => setProvenance(null)}
      />
    </WorkspaceContext.Provider>
  );
}
