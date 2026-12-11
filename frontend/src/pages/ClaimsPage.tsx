import {
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  Database,
  FilePlus2,
  FileSpreadsheet,
  FilterX,
  Loader2,
  RefreshCw,
  Search,
} from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { useRuns } from "../api/hooks";
import type {
  ClaimRunRecord,
  CoverageDecision,
  DecisionRoute,
  FraudRiskBand,
  RunSourceKind,
  RunStatus,
} from "../api/types";
import { DataTable, type ColumnDef } from "../components/common/DataTable";
import { EmptyState } from "../components/common/EmptyState";
import { ErrorState } from "../components/common/ErrorState";
import { LoadingState } from "../components/common/LoadingState";
import {
  CoverageBadge,
  EarlyExitBadge,
  ExecutionModeBadge,
  FraudRiskBadge,
  RouteBadge,
  RunStatusBadge,
  SourceKindBadge,
} from "../components/common/StatusBadge";
import { formatUtcTimestamp } from "../utils/format";

export function ClaimsPage() {
  const [limit, setLimit] = useState(25);
  const [offset, setOffset] = useState(0);
  const [searchTerm, setSearchTerm] = useState("");
  const [sourceFilter, setSourceFilter] = useState<RunSourceKind | "all">("all");
  const [statusFilter, setStatusFilter] = useState<RunStatus | "all">("all");
  const [coverageFilter, setCoverageFilter] = useState<CoverageDecision | "all">("all");
  const [fraudFilter, setFraudFilter] = useState<FraudRiskBand | "all">("all");
  const [routeFilter, setRouteFilter] = useState<DecisionRoute | "all">("all");

  const runsQuery = useRuns({ limit, offset });
  const runs = useMemo(() => runsQuery.data?.runs ?? [], [runsQuery.data?.runs]);
  const total = runsQuery.data?.total ?? 0;

  const hasFilters =
    searchTerm.trim() !== "" ||
    sourceFilter !== "all" ||
    statusFilter !== "all" ||
    coverageFilter !== "all" ||
    fraudFilter !== "all" ||
    routeFilter !== "all";

  const filteredRuns = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    return runs.filter((run) => {
      if (
        q &&
        !run.claim_id.toLowerCase().includes(q) &&
        !run.run_id.toLowerCase().includes(q)
      ) {
        return false;
      }
      if (sourceFilter !== "all" && run.execution_metadata.source_kind !== sourceFilter) {
        return false;
      }
      if (statusFilter !== "all" && run.status !== statusFilter) {
        return false;
      }
      const fd = run.result?.final_decision;
      if (coverageFilter !== "all" && fd?.coverage_decision !== coverageFilter) {
        return false;
      }
      if (fraudFilter !== "all" && fd?.fraud_risk !== fraudFilter) {
        return false;
      }
      if (routeFilter !== "all" && fd?.final_route !== routeFilter) {
        return false;
      }
      return true;
    });
  }, [runs, searchTerm, sourceFilter, statusFilter, coverageFilter, fraudFilter, routeFilter]);

  const clearFilters = () => {
    setSearchTerm("");
    setSourceFilter("all");
    setStatusFilter("all");
    setCoverageFilter("all");
    setFraudFilter("all");
    setRouteFilter("all");
  };

  const columns: ColumnDef<ClaimRunRecord>[] = [
    {
      id: "claim_id",
      header: "Claim ID",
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
      id: "source_kind",
      header: "Source",
      render: (run) => <SourceKindBadge value={run.execution_metadata.source_kind} />,
    },
    {
      id: "run_id",
      header: "Run ID",
      render: (run) => (
        <span className="font-mono-code text-xs text-[#475569]">{run.run_id}</span>
      ),
    },
    {
      id: "created_at",
      header: "Created at",
      render: (run) => (
        <span className="vc-tabular text-xs text-[#64748B] whitespace-nowrap">
          {formatUtcTimestamp(run.created_at)}
        </span>
      ),
    },
    {
      id: "status",
      header: "Status",
      render: (run) => (
        <div className="space-y-1">
          <RunStatusBadge value={run.status} />
          {run.status === "failed" && run.error ? (
            <p
              className="max-w-xs truncate text-xs text-rose-700"
              title={`[${run.error.error_code}] ${run.error.message}`}
            >
              {run.error.error_code}: {run.error.message}
            </p>
          ) : null}
        </div>
      ),
    },
    {
      id: "coverage",
      header: "Coverage",
      render: (run) =>
        run.result ? (
          <CoverageBadge value={run.result.final_decision.coverage_decision} />
        ) : run.status === "pending" || run.status === "running" ? (
          <span className="text-xs text-[#64748B]">Decision pending</span>
        ) : (
          <span className="text-xs text-[#64748B]">Unavailable</span>
        ),
    },
    {
      id: "fraud_risk",
      header: "Fraud risk",
      render: (run) =>
        run.result ? (
          <FraudRiskBadge value={run.result.final_decision.fraud_risk} />
        ) : run.status === "pending" || run.status === "running" ? (
          <span className="text-xs text-[#64748B]">Pending</span>
        ) : (
          <span className="text-xs text-[#64748B]">Unavailable</span>
        ),
    },
    {
      id: "final_route",
      header: "Final route",
      render: (run) =>
        run.result ? (
          <RouteBadge value={run.result.final_decision.final_route} />
        ) : run.status === "pending" || run.status === "running" ? (
          <span className="text-xs text-[#64748B]">Pending</span>
        ) : (
          <span className="text-xs text-[#64748B]">Unavailable</span>
        ),
    },
    {
      id: "execution_mode",
      header: "Execution mode",
      render: (run) => (
        <ExecutionModeBadge
          mode={run.execution_metadata.llm_mode}
          model={run.execution_metadata.llm_model}
        />
      ),
    },
    {
      id: "early_exit",
      header: "Early Exit",
      render: (run) => (
        <EarlyExitBadge
          mode={run.execution_metadata.early_exit_mode}
          used={run.result?.early_exit_used}
        />
      ),
    },
    {
      id: "workspace",
      header: "Workspace",
      align: "right",
      render: (run) => (
        <Link
          to={`/claims/${encodeURIComponent(run.run_id)}/details`}
          className="inline-flex items-center gap-1 whitespace-nowrap rounded-md border border-[#CBD5E1] bg-white px-2.5 py-1 text-xs font-medium text-[#1D4ED8] transition-colors hover:border-[#1D4ED8]/40 hover:bg-blue-50"
        >
          Open workspace
          <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
        </Link>
      ),
    },
  ];

  const hasActiveRuns = runs.some((r) => r.status === "pending" || r.status === "running");
  const canPrev = offset > 0;
  const canNext = offset + limit < total;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#0F2942]">
            Claims Management
          </h1>
          <p className="mt-1 text-sm text-[#64748B]">
            Inspect all executed claim runs, filter review queues, and track processing status.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {hasActiveRuns ? (
            <span className="inline-flex items-center gap-1.5 rounded-md border border-blue-200 bg-blue-50 px-2.5 py-1.5 text-xs font-medium text-blue-800">
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              Live polling active
            </span>
          ) : null}
          <Link
            to="/claims/new"
            className="inline-flex items-center gap-1.5 rounded-md bg-[#0F2942] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#163A5C]"
          >
            <FilePlus2 className="h-3.5 w-3.5" aria-hidden="true" />
            New Claim
          </Link>
          <button
            type="button"
            onClick={() => void runsQuery.refetch()}
            disabled={runsQuery.isFetching}
            className="inline-flex items-center gap-1.5 rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-medium text-[#0F2942] hover:bg-slate-50 disabled:opacity-60"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${runsQuery.isFetching ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            Refresh
          </button>
        </div>
      </div>

      {/* In-memory ephemeral storage notice */}
      <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50/70 px-4 py-2.5 text-xs text-amber-950">
        <Database className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-800" aria-hidden="true" />
        <span>
          Stored runs and attachments are held in API process memory only and are cleared when the
          API process restarts.
        </span>
      </div>

      {/* Filter & search toolbar */}
      <section aria-label="Filter claim runs" className="vc-surface p-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-7">
          <div className="sm:col-span-2">
            <label
              htmlFor="claims-search"
              className="block text-xs font-medium text-[#64748B]"
            >
              Search Claim ID or Run ID
            </label>
            <div className="relative mt-1">
              <Search
                className="pointer-events-none absolute top-2.5 left-2.5 h-4 w-4 text-[#64748B]"
                aria-hidden="true"
              />
              <input
                id="claims-search"
                type="search"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder="e.g. CLM-SYN-001 or run-..."
                className="w-full rounded-md border border-[#CBD5E1] bg-white py-1.5 pr-3 pl-8 text-sm text-[#0F172A] placeholder:text-slate-400"
              />
            </div>
          </div>

          <div>
            <label
              htmlFor="filter-source"
              className="block text-xs font-medium text-[#64748B]"
            >
              Source
            </label>
            <select
              id="filter-source"
              value={sourceFilter}
              onChange={(e) => setSourceFilter(e.target.value as RunSourceKind | "all")}
              className="mt-1 w-full rounded-md border border-[#CBD5E1] bg-white px-2.5 py-1.5 text-sm text-[#0F172A]"
            >
              <option value="all">All sources</option>
              <option value="submitted">Submitted</option>
              <option value="synthetic_fixture">Synthetic fixture</option>
              <option value="sample_fixture">Sample fixture</option>
            </select>
          </div>

          <div>
            <label
              htmlFor="filter-status"
              className="block text-xs font-medium text-[#64748B]"
            >
              Processing status
            </label>
            <select
              id="filter-status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as RunStatus | "all")}
              className="mt-1 w-full rounded-md border border-[#CBD5E1] bg-white px-2.5 py-1.5 text-sm text-[#0F172A]"
            >
              <option value="all">All statuses</option>
              <option value="pending">Pending</option>
              <option value="running">Running</option>
              <option value="completed">Completed</option>
              <option value="failed">Failed</option>
            </select>
          </div>

          <div>
            <label
              htmlFor="filter-coverage"
              className="block text-xs font-medium text-[#64748B]"
            >
              Coverage
            </label>
            <select
              id="filter-coverage"
              value={coverageFilter}
              onChange={(e) =>
                setCoverageFilter(e.target.value as CoverageDecision | "all")
              }
              className="mt-1 w-full rounded-md border border-[#CBD5E1] bg-white px-2.5 py-1.5 text-sm text-[#0F172A]"
            >
              <option value="all">All coverage</option>
              <option value="covered">Covered</option>
              <option value="not_covered">Not covered</option>
              <option value="undetermined">Undetermined</option>
            </select>
          </div>

          <div>
            <label
              htmlFor="filter-fraud"
              className="block text-xs font-medium text-[#64748B]"
            >
              Fraud risk
            </label>
            <select
              id="filter-fraud"
              value={fraudFilter}
              onChange={(e) => setFraudFilter(e.target.value as FraudRiskBand | "all")}
              className="mt-1 w-full rounded-md border border-[#CBD5E1] bg-white px-2.5 py-1.5 text-sm text-[#0F172A]"
            >
              <option value="all">All risk bands</option>
              <option value="low">Low</option>
              <option value="medium">Medium</option>
              <option value="high">High</option>
              <option value="unknown">Unknown</option>
            </select>
          </div>

          <div>
            <label
              htmlFor="filter-route"
              className="block text-xs font-medium text-[#64748B]"
            >
              Final route
            </label>
            <select
              id="filter-route"
              value={routeFilter}
              onChange={(e) => setRouteFilter(e.target.value as DecisionRoute | "all")}
              className="mt-1 w-full rounded-md border border-[#CBD5E1] bg-white px-2.5 py-1.5 text-sm text-[#0F172A]"
            >
              <option value="all">All routes</option>
              <option value="automatic">Automatic</option>
              <option value="human_review">Human review</option>
              <option value="fraud_review">Fraud review</option>
            </select>
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-[#E2E8F0] pt-3 text-xs text-[#64748B]">
          <span className="vc-tabular">
            Showing {filteredRuns.length} of {runs.length} loaded runs (total stored: {total})
          </span>
          {hasFilters ? (
            <button
              type="button"
              onClick={clearFilters}
              className="inline-flex items-center gap-1 rounded-md border border-[#E2E8F0] bg-slate-50 px-2.5 py-1 font-medium text-[#0F2942] hover:bg-slate-100"
            >
              <FilterX className="h-3.5 w-3.5" aria-hidden="true" />
              Clear filters
            </button>
          ) : null}
        </div>
      </section>

      {/* Main data table */}
      {runsQuery.isLoading ? (
        <LoadingState label="Loading claim runs..." />
      ) : runsQuery.isError ? (
        <ErrorState
          title="Unable to load claim runs"
          error={runsQuery.error}
          onRetry={() => void runsQuery.refetch()}
        />
      ) : total === 0 ? (
        <EmptyState
          title="No claims processed in this session"
          description="Submit a new claim with attachments or run an official synthetic fixture to populate the Claims table."
          icon={<FileSpreadsheet className="h-5 w-5" aria-hidden="true" />}
          action={
            <div className="flex flex-wrap items-center justify-center gap-2">
              <Link
                to="/claims/new"
                className="inline-flex items-center gap-1.5 rounded-md bg-[#0F2942] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#163A5C]"
              >
                <FilePlus2 className="h-3.5 w-3.5" aria-hidden="true" />
                Submit New Claim
              </Link>
              <Link
                to="/"
                className="inline-flex items-center rounded-md border border-[#CBD5E1] bg-white px-3.5 py-2 text-xs font-medium text-[#0F2942] hover:bg-slate-50"
              >
                Go to Claims Overview
              </Link>
            </div>
          }
        />
      ) : filteredRuns.length === 0 ? (
        <EmptyState
          title="No runs match your filters"
          description="Adjust or clear the search and status filters to inspect stored runs."
          action={
            <button
              type="button"
              onClick={clearFilters}
              className="inline-flex items-center rounded-md border border-[#CBD5E1] bg-white px-3 py-1.5 text-xs font-medium text-[#0F2942] hover:bg-slate-50"
            >
              Clear filters
            </button>
          }
        />
      ) : (
        <>
          <DataTable
            columns={columns}
            rows={filteredRuns}
            rowKey={(r) => r.run_id}
            caption="Processed insurance claim runs"
          />

          {/* Backend limit/offset pagination */}
          <div className="flex flex-col items-center justify-between gap-3 sm:flex-row">
            <div className="flex items-center gap-2 text-xs text-[#64748B]">
              <label htmlFor="page-size">Rows per page:</label>
              <select
                id="page-size"
                value={limit}
                onChange={(e) => {
                  setLimit(Number(e.target.value));
                  setOffset(0);
                }}
                className="rounded border border-[#CBD5E1] bg-white px-2 py-1 text-xs text-[#0F172A]"
              >
                <option value={10}>10</option>
                <option value={25}>25</option>
                <option value={50}>50</option>
              </select>
            </div>

            <div className="flex items-center gap-2">
              <span className="vc-tabular text-xs text-[#64748B]">
                {offset + 1}–{Math.min(offset + limit, total)} of {total}
              </span>
              <button
                type="button"
                onClick={() => setOffset(Math.max(0, offset - limit))}
                disabled={!canPrev}
                className="inline-flex items-center gap-1 rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#0F2942] hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
                Previous
              </button>
              <button
                type="button"
                onClick={() => setOffset(offset + limit)}
                disabled={!canNext}
                className="inline-flex items-center gap-1 rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#0F2942] hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
              >
                Next
                <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
