import {
  CheckCircle2,
  Database,
  FileCheck2,
  Info,
  RefreshCw,
  Server,
  ShieldCheck,
  XCircle,
} from "lucide-react";

import { getApiBaseUrl } from "../api/client";
import { usePolicies, useSystemStatus } from "../api/hooks";
import { ErrorState } from "../components/common/ErrorState";
import { LoadingState } from "../components/common/LoadingState";
import {
  EarlyExitBadge,
  ExecutionModeBadge,
} from "../components/common/StatusBadge";
import { formatBytes, formatEur } from "../utils/format";

export function SettingsPage() {
  const statusQuery = useSystemStatus();
  const policiesQuery = usePolicies();

  const status = statusQuery.data;
  const policies = policiesQuery.data;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#0F2942]">
            System &amp; Execution Settings
          </h1>
          <p className="mt-1 text-sm text-[#64748B]">
            Read-only inspection of live backend capabilities, execution defaults, upload limits,
            and loaded policy catalogue.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            void statusQuery.refetch();
            void policiesQuery.refetch();
          }}
          disabled={statusQuery.isFetching || policiesQuery.isFetching}
          className="inline-flex items-center gap-1.5 rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-medium text-[#0F2942] hover:bg-slate-50 disabled:opacity-60"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 ${statusQuery.isFetching ? "animate-spin" : ""}`}
            aria-hidden="true"
          />
          Refresh status
        </button>
      </div>

      {/* Read-only notice */}
      <div className="flex items-start gap-2.5 rounded-lg border border-blue-200 bg-[#EFF6FF] px-4 py-3 text-xs text-[#0F2942]">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-[#1D4ED8]" aria-hidden="true" />
        <p className="leading-relaxed">
          Server-side environment configuration is read-only from the UI. Credentials and API
          keys are never accepted from the browser or exposed in API responses. Per-run
          execution overrides will be configured in the New Claim submission workflow.
        </p>
      </div>

      {statusQuery.isLoading ? (
        <LoadingState label="Querying backend system status..." />
      ) : statusQuery.isError ? (
        <ErrorState
          title="Backend system status unavailable"
          error={statusQuery.error}
          onRetry={() => void statusQuery.refetch()}
        />
      ) : status ? (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {/* Backend Runtime & LLM Capabilities */}
          <section className="vc-surface p-5">
            <div className="flex items-center gap-2 border-b border-[#E2E8F0] pb-3">
              <Server className="h-4 w-4 text-[#0F2942]" aria-hidden="true" />
              <h2 className="text-sm font-semibold text-[#0F2942]">
                Backend Runtime &amp; LLM Configuration
              </h2>
            </div>

            <dl className="mt-4 divide-y divide-[#E2E8F0] text-sm">
              <div className="flex items-center justify-between py-2.5">
                <dt className="text-[#64748B]">API endpoint</dt>
                <dd className="font-mono-code text-xs text-[#0F172A]">{getApiBaseUrl()}</dd>
              </div>
              <div className="flex items-center justify-between py-2.5">
                <dt className="text-[#64748B]">API version</dt>
                <dd className="font-mono-code text-xs font-medium text-[#0F172A]">
                  v{status.api_version}
                </dd>
              </div>
              <div className="flex items-center justify-between py-2.5">
                <dt className="text-[#64748B]">Default execution mode</dt>
                <dd>
                  <ExecutionModeBadge mode={status.default_llm_mode} />
                </dd>
              </div>
              <div className="flex items-center justify-between py-2.5">
                <dt className="text-[#64748B]">Live LLM availability</dt>
                <dd className="inline-flex items-center gap-1.5 text-xs font-medium">
                  {status.live_llm_available ? (
                    <>
                      <CheckCircle2 className="h-4 w-4 text-emerald-700" aria-hidden="true" />
                      <span className="text-emerald-800">Configured on server</span>
                    </>
                  ) : (
                    <>
                      <XCircle className="h-4 w-4 text-slate-500" aria-hidden="true" />
                      <span className="text-slate-700">Not configured (offline only)</span>
                    </>
                  )}
                </dd>
              </div>
              <div className="flex items-center justify-between py-2.5">
                <dt className="text-[#64748B]">Configured model</dt>
                <dd className="font-mono-code text-xs text-[#0F172A]">
                  {status.configured_model ?? "—"}
                </dd>
              </div>
              <div className="flex items-center justify-between py-2.5">
                <dt className="text-[#64748B]">Available LLM modes</dt>
                <dd className="font-mono-code text-xs text-[#0F172A]">
                  {status.available_llm_modes.join(", ")}
                </dd>
              </div>
            </dl>
          </section>

          {/* Guardrails, Persistence & Upload Security */}
          <section className="vc-surface p-5">
            <div className="flex items-center gap-2 border-b border-[#E2E8F0] pb-3">
              <ShieldCheck className="h-4 w-4 text-[#0F2942]" aria-hidden="true" />
              <h2 className="text-sm font-semibold text-[#0F2942]">
                Pipeline Guardrails, Storage &amp; Upload Limits
              </h2>
            </div>

            <dl className="mt-4 divide-y divide-[#E2E8F0] text-sm">
              <div className="flex items-center justify-between py-2.5">
                <dt className="text-[#64748B]">Default Early Exit mode</dt>
                <dd>
                  <EarlyExitBadge mode={status.default_early_exit_mode} />
                </dd>
              </div>
              <div className="flex items-center justify-between py-2.5">
                <dt className="text-[#64748B]">Supported Early Exit modes</dt>
                <dd className="font-mono-code text-xs text-[#0F172A]">
                  {status.available_early_exit_modes.join(", ")}
                </dd>
              </div>
              <div className="flex items-center justify-between py-2.5">
                <dt className="text-[#64748B]">EvidenceAnalysisAgent shadow</dt>
                <dd className="text-xs font-medium text-[#0F172A]">
                  {status.shadow_evidence_agent_available
                    ? status.default_shadow_evidence_agent
                      ? "Available (enabled)"
                      : "Available (disabled by default)"
                    : "Unavailable"}
                </dd>
              </div>
              <div className="flex items-center justify-between py-2.5">
                <dt className="text-[#64748B]">Persistence mode</dt>
                <dd className="inline-flex items-center gap-1.5 font-mono-code text-xs text-amber-900">
                  <Database className="h-3.5 w-3.5" aria-hidden="true" />
                  {status.persistence_mode}
                </dd>
              </div>
              <div className="flex items-center justify-between py-2.5">
                <dt className="text-[#64748B]">Max upload size per file</dt>
                <dd className="vc-tabular font-mono-code text-xs text-[#0F172A]">
                  {formatBytes(status.max_upload_bytes)}
                </dd>
              </div>
              <div className="flex items-start justify-between gap-4 py-2.5">
                <dt className="shrink-0 text-[#64748B]">Permitted extensions</dt>
                <dd className="font-mono-code text-right text-xs text-[#0F172A]">
                  {status.allowed_upload_extensions.join(", ")}
                </dd>
              </div>
            </dl>
          </section>
        </div>
      ) : null}

      {/* Execution Mode Reference Documentation */}
      <section className="vc-surface p-5">
        <h2 className="text-sm font-semibold text-[#0F2942]">
          Execution Mode Semantics
        </h2>
        <div className="mt-3 grid grid-cols-1 gap-4 md:grid-cols-3">
          <div className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3.5">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-[#0F2942]">
              Deterministic vs. Live LLM
            </h3>
            <p className="mt-1.5 text-xs leading-relaxed text-[#475569]">
              <strong>Deterministic (Offline)</strong> runs zero external LLM calls and executes
              reproducible Python evidence analysis. <strong>Live LLM</strong> injects the
              server-configured model into GeneratorAgent and ReflectionAgent while keeping
              policy, coverage, fraud, and routing strictly deterministic.
            </p>
          </div>
          <div className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3.5">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-[#0F2942]">
              Early Exit Modes
            </h3>
            <p className="mt-1.5 text-xs leading-relaxed text-[#475569]">
              <strong>Shadow</strong> (default) evaluates preliminary coverage and all 7 guards
              but always executes full S4–S6 analysis. <strong>Disabled</strong> skips the
              preliminary gate. <strong>Enabled</strong> (explicit opt-in) bypasses S4 only when
              all 7 guards pass and coherence succeeds.
            </p>
          </div>
          <div className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3.5">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-[#0F2942]">
              In-Memory Ephemeral Persistence
            </h3>
            <p className="mt-1.5 text-xs leading-relaxed text-[#475569]">
              MVP run history and uploaded temporary attachment sandboxes live strictly in API
              process memory. Restarting the Uvicorn server clears previous runs and uploaded
              files cleanly.
            </p>
          </div>
        </div>
      </section>

      {/* Loaded Policy Catalogue Summary (from GET /api/policies) */}
      <section className="vc-surface p-5">
        <div className="flex flex-col gap-1 border-b border-[#E2E8F0] pb-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-2">
            <FileCheck2 className="h-4 w-4 text-[#0F2942]" aria-hidden="true" />
            <h2 className="text-sm font-semibold text-[#0F2942]">
              Loaded Policy Catalogue
            </h2>
          </div>
          {policies ? (
            <span className="font-mono-code text-xs text-[#64748B]">
              {policies.catalogue_revision} · Clauses: {policies.available_clause_ids.join(", ")}
            </span>
          ) : null}
        </div>

        {policiesQuery.isLoading ? (
          <div className="pt-4">
            <LoadingState label="Loading policy catalogue..." />
          </div>
        ) : policiesQuery.isError ? (
          <div className="pt-4">
            <ErrorState
              title="Policy catalogue unavailable"
              error={policiesQuery.error}
              onRetry={() => void policiesQuery.refetch()}
            />
          </div>
        ) : policies ? (
          <div className="mt-3 overflow-x-auto">
            <table className="min-w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-[#E2E8F0] text-[#64748B]">
                  <th scope="col" className="py-2 pr-4 font-semibold uppercase">Policy ID</th>
                  <th scope="col" className="py-2 pr-4 font-semibold uppercase">Effective Window</th>
                  <th scope="col" className="py-2 pr-4 font-semibold uppercase">Declared Coverages</th>
                  <th scope="col" className="py-2 text-right font-semibold uppercase">Deductible</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {policies.policies.map((pol) => (
                  <tr key={`${pol.policy_id}-${pol.source_ref}`}>
                    <td className="font-mono-code py-2.5 pr-4 font-medium text-[#0F2942]">
                      {pol.policy_id}
                    </td>
                    <td className="vc-tabular py-2.5 pr-4 text-[#475569]">
                      {pol.effective_from ?? "?"} → {pol.effective_to ?? "?"}
                    </td>
                    <td className="py-2.5 pr-4">
                      <div className="flex flex-wrap gap-1.5">
                        {pol.declared_coverages.map((cov) => (
                          <span
                            key={cov.raw_name}
                            title={cov.rule_gap_note ?? "Grounded contractual rule available"}
                            className={`font-mono-code rounded border px-1.5 py-0.5 text-[11px] ${
                              cov.has_grounded_contractual_rule
                                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                                : "border-amber-200 bg-amber-50 text-amber-900"
                            }`}
                          >
                            {cov.canonical_name}
                            {cov.has_grounded_contractual_rule ? "" : " (ungrounded)"}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className="vc-tabular py-2.5 text-right font-medium text-[#0F172A]">
                      {formatEur(pol.deductible_eur)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </section>
    </div>
  );
}
