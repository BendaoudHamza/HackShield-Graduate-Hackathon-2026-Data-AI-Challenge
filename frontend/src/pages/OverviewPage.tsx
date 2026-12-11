import {
  Activity,
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Database,
  FilePlus2,
  FileText,
  Loader2,
  Play,
  RefreshCw,
  ShieldAlert,
  UserCheck,
} from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { ApiClientError } from "../api/client";
import {
  useCreateFixtureRun,
  useDashboardSummary,
  useFixtureClaims,
  useRunDetail,
  useRuns,
  useSystemStatus,
} from "../api/hooks";
import type { ClaimRunRecord } from "../api/types";
import { DataTable, type ColumnDef } from "../components/common/DataTable";
import { EmptyState } from "../components/common/EmptyState";
import { ErrorState } from "../components/common/ErrorState";
import { LoadingState } from "../components/common/LoadingState";
import { MetricCard } from "../components/common/MetricCard";
import {
  CoverageBadge,
  ExecutionModeBadge,
  FraudRiskBadge,
  RouteBadge,
  RunStatusBadge,
  SourceKindBadge,
} from "../components/common/StatusBadge";
import { formatEur, formatUtcTimestamp } from "../utils/format";

export function OverviewPage() {
  const [submittingFixtureId, setSubmittingFixtureId] = useState<string | null>(null);
  const [trackedRunId, setTrackedRunId] = useState<string | null>(null);
  const [submissionError, setSubmissionError] = useState<string | null>(null);

  const systemQuery = useSystemStatus();
  const recentRunsQuery = useRuns({ limit: 8, offset: 0 });
  const fixturesQuery = useFixtureClaims();
  const trackedRunQuery = useRunDetail(trackedRunId);

  const hasActiveRuns =
    (recentRunsQuery.data?.runs.some(
      (r) => r.status === "pending" || r.status === "running",
    ) ??
      false) ||
    trackedRunQuery.data?.status === "pending" ||
    trackedRunQuery.data?.status === "running";

  const summaryQuery = useDashboardSummary(hasActiveRuns);
  const createFixtureRun = useCreateFixtureRun();

  const handleRunFixture = async (claimId: string) => {
    setSubmissionError(null);
    setSubmittingFixtureId(claimId);
    try {
      const created = await createFixtureRun.mutateAsync({
        claimId,
        options: {
          llm_mode: "deterministic",
          early_exit_mode: "shadow",
          shadow_evidence_agent: false,
        },
      });
      setTrackedRunId(created.run_id);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setSubmissionError(`[${err.errorCode}] ${err.message}`);
      } else {
        setSubmissionError("Failed to trigger fixture run.");
      }
    } finally {
      setSubmittingFixtureId(null);
    }
  };

  const handleRefreshAll = () => {
    void summaryQuery.refetch();
    void recentRunsQuery.refetch();
    void fixturesQuery.refetch();
    void systemQuery.refetch();
  };

  const summary = summaryQuery.data;
  const recentRuns = recentRunsQuery.data?.runs ?? [];

  const recentColumns: ColumnDef<ClaimRunRecord>[] = [
    {
      id: "claim",
      header: "Claim",
      render: (run) => (
        <div>
          <Link
            to={`/claims/${encodeURIComponent(run.run_id)}/details`}
            className="font-mono-code font-medium text-[#0F2942] hover:text-[#1D4ED8] hover:underline"
          >
            {run.claim_id}
          </Link>
          <p className="font-mono-code text-xs text-[#64748B]">{run.claim_summary.policy_id}</p>
        </div>
      ),
    },
    {
      id: "source",
      header: "Source",
      render: (run) => <SourceKindBadge value={run.execution_metadata.source_kind} />,
    },
    {
      id: "created",
      header: "Created",
      render: (run) => (
        <span className="vc-tabular text-xs text-[#64748B] whitespace-nowrap">
          {formatUtcTimestamp(run.created_at)}
        </span>
      ),
    },
    {
      id: "status",
      header: "Status",
      render: (run) => <RunStatusBadge value={run.status} />,
    },
    {
      id: "coverage",
      header: "Coverage",
      render: (run) =>
        run.result ? (
          <CoverageBadge value={run.result.final_decision.coverage_decision} />
        ) : run.status === "failed" ? (
          <span className="text-xs text-rose-700">Failed</span>
        ) : (
          <span className="text-xs text-[#64748B]">Pending decision</span>
        ),
    },
    {
      id: "fraud",
      header: "Fraud risk",
      render: (run) =>
        run.result ? (
          <FraudRiskBadge value={run.result.final_decision.fraud_risk} />
        ) : (
          <span className="text-xs text-[#64748B]">—</span>
        ),
    },
    {
      id: "route",
      header: "Final route",
      render: (run) =>
        run.result ? (
          <RouteBadge value={run.result.final_decision.final_route} />
        ) : (
          <span className="text-xs text-[#64748B]">—</span>
        ),
    },
    {
      id: "mode",
      header: "Mode",
      render: (run) => (
        <ExecutionModeBadge
          mode={run.execution_metadata.llm_mode}
          model={run.execution_metadata.llm_model}
        />
      ),
    },
    {
      id: "action",
      header: "Workspace",
      align: "right",
      render: (run) => (
        <Link
          to={`/claims/${encodeURIComponent(run.run_id)}/details`}
          className="inline-flex items-center gap-1 rounded-md border border-[#CBD5E1] bg-white px-2.5 py-1 text-xs font-medium text-[#1D4ED8] transition-colors hover:border-[#1D4ED8]/40 hover:bg-blue-50"
        >
          Open workspace
          <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
        </Link>
      ),
    },
  ];

  const isAnyRefetching = summaryQuery.isFetching || recentRunsQuery.isFetching;

  return (
    <div className="space-y-6">
      {/* Page header */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#0F2942]">
            Claims Overview
          </h1>
          <p className="mt-1 text-sm text-[#64748B]">
            Monitor claim processing, deterministic coverage assessments, and review queues.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {hasActiveRuns ? (
            <span className="inline-flex items-center gap-1.5 rounded-md border border-blue-200 bg-blue-50 px-2.5 py-1.5 text-xs font-medium text-blue-800">
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              Polling active runs
            </span>
          ) : null}
          <Link
            to="/claims/new"
            className="inline-flex items-center gap-1.5 rounded-md bg-[#0F2942] px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-[#163A5C]"
          >
            <FilePlus2 className="h-3.5 w-3.5" aria-hidden="true" />
            New Claim
          </Link>
          <button
            type="button"
            onClick={handleRefreshAll}
            disabled={isAnyRefetching}
            className="inline-flex items-center gap-1.5 rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-medium text-[#0F2942] transition-colors hover:bg-slate-50 disabled:opacity-60"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${isAnyRefetching ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            Refresh
          </button>
        </div>
      </div>

      {/* Ephemeral in-memory storage notice */}
      <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50/70 px-4 py-2.5 text-xs text-amber-950">
        <Database className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-800" aria-hidden="true" />
        <span>
          Run history and uploaded claim attachments are stored strictly in API process memory (
          <code className="font-mono-code">in_memory_ephemeral</code>) and are cleared whenever
          the backend process restarts.
        </span>
      </div>

      {/* Summary metrics */}
      {summaryQuery.isLoading ? (
        <LoadingState label="Loading dashboard summary..." />
      ) : summaryQuery.isError ? (
        <ErrorState
          title="Dashboard summary unavailable"
          error={summaryQuery.error}
          onRetry={() => void summaryQuery.refetch()}
        />
      ) : summary ? (
        <>
          <section aria-label="Key run metrics" className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <MetricCard
              label="Total runs"
              value={summary.total_runs}
              helper={`${summary.status_counts.completed ?? 0} completed · ${summary.status_counts.failed ?? 0} failed`}
              accent="default"
              icon={<Activity className="h-4 w-4" aria-hidden="true" />}
            />
            <MetricCard
              label="Automatic decisions"
              value={summary.route_counts.automatic ?? 0}
              helper="Determinate coverage & low fraud risk"
              accent="navy"
              icon={<CheckCircle2 className="h-4 w-4" aria-hidden="true" />}
            />
            <MetricCard
              label="Human review queue"
              value={summary.route_counts.human_review ?? 0}
              helper="Undetermined, unknown, or missing evidence"
              accent="amber"
              icon={<UserCheck className="h-4 w-4" aria-hidden="true" />}
            />
            <MetricCard
              label="Fraud review queue"
              value={summary.route_counts.fraud_review ?? 0}
              helper="Indicators requiring investigation (not proof)"
              accent="crimson"
              icon={<ShieldAlert className="h-4 w-4" aria-hidden="true" />}
            />
          </section>

          {summary.total_runs > 0 ? (
            <section
              aria-label="Coverage and fraud distributions"
              className="grid grid-cols-1 gap-4 lg:grid-cols-2"
            >
              <div className="vc-surface p-4">
                <h2 className="text-sm font-semibold text-[#0F2942]">
                  Coverage Outcome Breakdown
                </h2>
                <p className="mt-0.5 text-xs text-[#64748B]">
                  Undetermined claims remain distinct from Not covered claims.
                </p>
                <dl className="mt-3 grid grid-cols-3 gap-3 border-t border-[#E2E8F0] pt-3">
                  <div>
                    <dt className="text-xs text-[#64748B]">Covered</dt>
                    <dd className="vc-tabular mt-1 text-lg font-semibold text-emerald-800">
                      {summary.coverage_counts.covered ?? 0}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs text-[#64748B]">Not covered</dt>
                    <dd className="vc-tabular mt-1 text-lg font-semibold text-rose-800">
                      {summary.coverage_counts.not_covered ?? 0}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs text-[#64748B]">Undetermined</dt>
                    <dd className="vc-tabular mt-1 text-lg font-semibold text-amber-900">
                      {summary.coverage_counts.undetermined ?? 0}
                    </dd>
                  </div>
                </dl>
              </div>

              <div className="vc-surface p-4">
                <h2 className="text-sm font-semibold text-[#0F2942]">
                  Fraud Risk Breakdown
                </h2>
                <p className="mt-0.5 text-xs text-[#64748B]">
                  Fraud risk is independent of coverage. High risk signals warrant review, not proof of fraud.
                </p>
                <dl className="mt-3 grid grid-cols-4 gap-3 border-t border-[#E2E8F0] pt-3">
                  <div>
                    <dt className="text-xs text-[#64748B]">Low</dt>
                    <dd className="vc-tabular mt-1 text-lg font-semibold text-emerald-800">
                      {summary.fraud_risk_counts.low ?? 0}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs text-[#64748B]">Medium</dt>
                    <dd className="vc-tabular mt-1 text-lg font-semibold text-amber-900">
                      {summary.fraud_risk_counts.medium ?? 0}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs text-[#64748B]">High</dt>
                    <dd className="vc-tabular mt-1 text-lg font-semibold text-red-800">
                      {summary.fraud_risk_counts.high ?? 0}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs text-[#64748B]">Unknown</dt>
                    <dd className="vc-tabular mt-1 text-lg font-semibold text-slate-700">
                      {summary.fraud_risk_counts.unknown ?? 0}
                    </dd>
                  </div>
                </dl>
              </div>
            </section>
          ) : null}
        </>
      ) : null}

      {/* Tracked submission status banner */}
      {submissionError ? (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-900"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-700" aria-hidden="true" />
          <span>{submissionError}</span>
        </div>
      ) : null}

      {trackedRunQuery.data ? (
        <div
          role="status"
          aria-live="polite"
          className="vc-surface flex flex-col gap-3 border-l-4 border-l-[#1D4ED8] px-4 py-3 sm:flex-row sm:items-center sm:justify-between"
        >
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-semibold uppercase tracking-wide text-[#64748B]">
                Latest Triggered Run
              </span>
              <span className="font-mono-code text-xs font-semibold text-[#0F2942]">
                {trackedRunQuery.data.claim_id}
              </span>
              <span className="font-mono-code text-xs text-[#64748B]">
                ({trackedRunQuery.data.run_id})
              </span>
              <RunStatusBadge value={trackedRunQuery.data.status} />
            </div>
            {trackedRunQuery.data.result ? (
              <div className="flex flex-wrap items-center gap-2 pt-0.5">
                <CoverageBadge value={trackedRunQuery.data.result.final_decision.coverage_decision} />
                <FraudRiskBadge value={trackedRunQuery.data.result.final_decision.fraud_risk} />
                <RouteBadge value={trackedRunQuery.data.result.final_decision.final_route} />
                {trackedRunQuery.data.result.final_decision.eligible_amount_eur !== null ? (
                  <span className="vc-tabular text-xs font-medium text-[#0F2942]">
                    Payable: {formatEur(trackedRunQuery.data.result.final_decision.eligible_amount_eur)}
                  </span>
                ) : null}
              </div>
            ) : trackedRunQuery.data.error ? (
              <p className="text-xs text-rose-800">
                [{trackedRunQuery.data.error.error_code}] {trackedRunQuery.data.error.message}
              </p>
            ) : (
              <p className="text-xs text-[#64748B]">
                Executing deterministic ClaimsPipeline stages S0–S6…
              </p>
            )}
          </div>
          <div className="flex shrink-0 flex-wrap items-center gap-2">
            <Link
              to={`/claims/${encodeURIComponent(trackedRunQuery.data.run_id)}/details`}
              className="inline-flex items-center justify-center gap-1 rounded-md bg-[#0F2942] px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-[#163A5C]"
            >
              Open workspace
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
            <Link
              to="/claims"
              className="inline-flex items-center justify-center rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-medium text-[#1D4ED8] hover:bg-slate-50"
            >
              View in Claims table
            </Link>
          </div>
        </div>
      ) : null}

      {/* Quick Run Official Synthetic Fixtures */}
      <section aria-label="Quick run synthetic fixtures" className="space-y-3">
        <div className="flex flex-col gap-1 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h2 className="text-base font-semibold text-[#0F2942]">
              Official Synthetic Fixtures — Quick Run
            </h2>
            <p className="text-xs text-[#64748B]">
              Execute claims loaded directly from the backend dataset via{" "}
              <code className="font-mono-code">POST /api/runs/fixture/{"{claim_id}"}</code>{" "}
              (deterministic mode, Early Exit shadow).
            </p>
          </div>
        </div>

        {fixturesQuery.isLoading ? (
          <LoadingState label="Loading official fixtures..." />
        ) : fixturesQuery.isError ? (
          <ErrorState
            title="Unable to load synthetic fixtures"
            error={fixturesQuery.error}
            onRetry={() => void fixturesQuery.refetch()}
          />
        ) : fixturesQuery.data && fixturesQuery.data.fixtures.length > 0 ? (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {fixturesQuery.data.fixtures.map((fixture) => {
              const isSubmittingThis = submittingFixtureId === fixture.claim_id;
              return (
                <div
                  key={fixture.claim_id}
                  className="vc-surface flex flex-col justify-between gap-3 p-4"
                >
                  <div>
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono-code text-sm font-semibold text-[#0F2942]">
                            {fixture.claim_id}
                          </span>
                          <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-medium text-slate-700">
                            {fixture.fixture_kind === "sample_claim"
                              ? "Sample claim"
                              : "Synthetic dataset"}
                          </span>
                        </div>
                        <p className="font-mono-code mt-0.5 text-xs text-[#64748B]">
                          {fixture.policy_id} · {fixture.incident_date}
                          {fixture.incident_type ? ` · ${fixture.incident_type}` : ""}
                        </p>
                      </div>
                      <span className="vc-tabular shrink-0 text-sm font-semibold text-[#0F172A]">
                        {formatEur(fixture.declared_amount_eur)}
                      </span>
                    </div>

                    <p className="mt-2.5 text-sm leading-relaxed text-slate-700">
                      {fixture.description}
                    </p>
                  </div>

                  <div className="flex items-center justify-between gap-3 border-t border-[#E2E8F0] pt-3">
                    <span className="text-xs text-[#64748B]">
                      {fixture.attachment_names.length} attachment
                      {fixture.attachment_names.length === 1 ? "" : "s"}
                      {fixture.attachment_names.length > 0
                        ? ` (${fixture.attachment_names.join(", ")})`
                        : ""}
                    </span>
                    <button
                      type="button"
                      onClick={() => void handleRunFixture(fixture.claim_id)}
                      disabled={isSubmittingThis}
                      className="inline-flex shrink-0 items-center gap-1.5 rounded-md bg-[#0F2942] px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-[#163A5C] disabled:cursor-not-allowed disabled:opacity-60"
                    >
                      {isSubmittingThis ? (
                        <>
                          <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                          Submitting…
                        </>
                      ) : (
                        <>
                          <Play className="h-3.5 w-3.5" aria-hidden="true" />
                          Run pipeline
                        </>
                      )}
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        ) : (
          <EmptyState
            title="No synthetic fixtures available"
            description="The backend did not report any official claim fixtures."
            icon={<FileText className="h-5 w-5" aria-hidden="true" />}
          />
        )}
      </section>

      {/* Recent Runs */}
      <section aria-label="Recent claim runs" className="space-y-3">
        <div className="flex items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-[#0F2942]">Recent Claim Runs</h2>
            <p className="text-xs text-[#64748B]">
              Most recently executed pipeline runs stored in the current API session.
            </p>
          </div>
          {recentRuns.length > 0 ? (
            <Link
              to="/claims"
              className="text-xs font-medium text-[#1D4ED8] hover:underline"
            >
              View all claims ({recentRunsQuery.data?.total ?? recentRuns.length})
            </Link>
          ) : null}
        </div>

        {recentRunsQuery.isLoading ? (
          <LoadingState label="Loading recent runs..." />
        ) : recentRunsQuery.isError ? (
          <ErrorState
            title="Unable to load recent runs"
            error={recentRunsQuery.error}
            onRetry={() => void recentRunsQuery.refetch()}
          />
        ) : recentRuns.length === 0 ? (
          <EmptyState
            title="No claim runs recorded yet"
            description="Trigger any official synthetic fixture above to run the S0–S6 ClaimsPipeline and populate live coverage, fraud, and routing metrics."
            icon={<FileText className="h-5 w-5" aria-hidden="true" />}
          />
        ) : (
          <DataTable
            columns={recentColumns}
            rows={recentRuns}
            rowKey={(r) => r.run_id}
            caption="Recent claim pipeline runs"
          />
        )}
      </section>
    </div>
  );
}
