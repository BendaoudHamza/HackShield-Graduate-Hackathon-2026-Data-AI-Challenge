import {
  AlertTriangle,
  Calculator,
  CheckCircle2,
  Scale,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from "lucide-react";

import type { ClaimFraudAssessmentPayload, TriBool } from "../../api/types";
import { EmptyState } from "../../components/common/EmptyState";
import {
  CoverageBadge,
  FraudRiskBadge,
  RouteBadge,
} from "../../components/common/StatusBadge";
import {
  ClauseChip,
  EvidenceChip,
  useWorkspace,
} from "../../components/workspace/ProvenanceContext";
import { formatEur } from "../../utils/format";

function TriBoolBadge({ value }: { value: TriBool }) {
  if (value === "TRUE") {
    return (
      <span className="font-mono-code inline-flex rounded border border-emerald-200 bg-emerald-50 px-1.5 py-0.5 text-[11px] font-semibold text-emerald-800">
        TRUE
      </span>
    );
  }
  if (value === "FALSE") {
    return (
      <span className="font-mono-code inline-flex rounded border border-rose-200 bg-rose-50 px-1.5 py-0.5 text-[11px] font-semibold text-rose-800">
        FALSE
      </span>
    );
  }
  return (
    <span
      className="font-mono-code inline-flex rounded border border-amber-300 bg-amber-50 px-1.5 py-0.5 text-[11px] font-semibold text-amber-900"
      title="Kleene three-valued UNKNOWN: cannot be established or disproven from current evidence; never treated as FALSE."
    >
      UNKNOWN
    </span>
  );
}

function FraudLevelCard({
  title,
  assessment,
}: {
  title: string;
  assessment: ClaimFraudAssessmentPayload;
}) {
  return (
    <div className="rounded-md border border-[#E2E8F0] p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] pb-2.5">
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wide text-[#0F2942]">
            {title}
          </h3>
          <p className="font-mono-code text-[11px] text-[#64748B]">
            level: {assessment.level} · score: {assessment.score !== null ? assessment.score : "—"}
          </p>
        </div>
        <FraudRiskBadge value={assessment.risk} />
      </div>

      <p className="text-xs leading-relaxed text-[#0F172A]">{assessment.explanation}</p>

      <div className="flex flex-wrap gap-2 text-[11px]">
        <span className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-0.5 text-[#475569]">
          Investigation recommended:{" "}
          <strong>{assessment.investigation_recommended ? "Yes" : "No"}</strong>
        </span>
        <span className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-0.5 text-[#475569]">
          Escalation required:{" "}
          <strong>{assessment.escalation_required ? "Yes" : "No"}</strong>
        </span>
      </div>

      {/* Signals */}
      <div>
        <h4 className="text-[11px] font-semibold uppercase tracking-wide text-[#64748B]">
          Signals ({assessment.signals.length})
        </h4>
        {assessment.signals.length === 0 ? (
          <p className="mt-1 text-xs text-[#64748B]">No fraud signals raised.</p>
        ) : (
          <ul className="mt-1.5 space-y-2 text-xs">
            {assessment.signals.map((sig) => (
              <li
                key={sig.signal_id}
                className="rounded border border-rose-200/80 bg-rose-50/40 p-2.5 space-y-1.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-1.5">
                  <span className="font-mono-code font-semibold text-[#0F2942]">
                    {sig.rule_id}
                  </span>
                  <span className="font-mono-code rounded bg-rose-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-rose-900">
                    {sig.severity} · {sig.kind}
                  </span>
                </div>
                <p className="text-[#0F172A]">{sig.description}</p>
                <div className="flex flex-wrap gap-1">
                  {sig.clause_ids.map((cid) => (
                    <ClauseChip key={cid} clauseId={cid} />
                  ))}
                  {sig.evidence_ids.map((eid) => (
                    <EvidenceChip key={eid} evidenceId={eid} />
                  ))}
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>

      {/* Deterministic Checks */}
      <div>
        <h4 className="text-[11px] font-semibold uppercase tracking-wide text-[#64748B]">
          Checks ({assessment.checks.length})
        </h4>
        {assessment.checks.length === 0 ? (
          <p className="mt-1 text-xs text-[#64748B]">No check records.</p>
        ) : (
          <div className="mt-1.5 overflow-x-auto rounded border border-[#E2E8F0]">
            <table className="min-w-full border-collapse text-left text-[11px]">
              <thead>
                <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#64748B]">
                  <th scope="col" className="px-2 py-1.5 font-semibold">Check</th>
                  <th scope="col" className="px-2 py-1.5 font-semibold">Req</th>
                  <th scope="col" className="px-2 py-1.5 font-semibold">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {assessment.checks.map((chk) => (
                  <tr key={chk.check_id}>
                    <td className="px-2 py-1.5">
                      <p className="font-mono-code font-medium text-[#0F2942]">{chk.check_id}</p>
                      <p className="text-[#64748B]">{chk.detail}</p>
                    </td>
                    <td className="px-2 py-1.5 whitespace-nowrap text-[#475569]">
                      {chk.mandatory ? "Mandatory" : "Optional"}
                    </td>
                    <td className="font-mono-code px-2 py-1.5 whitespace-nowrap text-[#0F172A]">
                      {chk.status}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {assessment.unknown_reasons.length > 0 ? (
        <div className="rounded border border-slate-200 bg-slate-50 p-2.5 text-xs text-slate-800">
          <p className="font-semibold">Unknown risk reason(s):</p>
          <ul className="mt-1 list-disc pl-4">
            {assessment.unknown_reasons.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        </div>
      ) : null}

      {assessment.limitations.length > 0 ? (
        <div className="text-[11px] text-[#64748B]">
          <p className="font-semibold text-[#475569]">Limitations:</p>
          <ul className="mt-0.5 list-disc pl-4">
            {assessment.limitations.map((lim) => (
              <li key={lim}>{lim}</li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

export function DecisionReviewTab() {
  const { run } = useWorkspace();
  const result = run.result;

  if (!result) {
    return (
      <EmptyState
        title="Decision Review not yet available"
        description="Deterministic coverage rules, deductible calculations, fraud screening, and DecisionRouter coherence checks appear once processing completes."
      />
    );
  }

  const cov = result.coverage_assessment;
  const fd = result.final_decision;
  const ee = result.early_exit_evaluation;

  return (
    <div className="space-y-6">
      {/* Deterministic Engine Banner */}
      <div className="vc-surface border-t-2 border-t-[#0F2942] px-4 py-3.5">
        <div className="flex items-start gap-2.5">
          <Scale className="mt-0.5 h-4 w-4 shrink-0 text-[#0F2942]" aria-hidden="true" />
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-[#0F2942]">
              Deterministic Business Decision Engine — Policy-Grounded
            </p>
            <p className="mt-0.5 text-xs text-[#475569]">
              AI outputs inform evidence analysis, while contractual coverage, deductibles,
              independent fraud screening, and final routing are calculated strictly by
              deterministic Python rules. This view displays backend-computed verdicts only.
            </p>
          </div>
        </div>
      </div>

      {/* A. Coverage Assessment & B. Kleene Three-Valued Rule Trace */}
      <section className="vc-surface p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] pb-3">
          <div>
            <h2 className="text-sm font-semibold text-[#0F2942]">
              A &amp; B. Coverage Assessment &amp; Kleene Three-Valued Rule Trace
            </h2>
            <p className="font-mono-code mt-0.5 text-xs text-[#64748B]">
              stage: {cov.stage} · determinacy: {cov.determinacy} · fact_basis: {cov.fact_basis}
            </p>
          </div>
          <CoverageBadge value={cov.decision} />
        </div>

        <p className="text-sm leading-relaxed text-[#0F172A]">{cov.explanation}</p>

        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="font-medium text-[#64748B]">Clauses:</span>
          {cov.applicable_clause_ids.length > 0 ? (
            cov.applicable_clause_ids.map((cid) => <ClauseChip key={cid} clauseId={cid} />)
          ) : (
            <span className="text-[#64748B]">None cited</span>
          )}
          <span className="ml-2 font-medium text-[#64748B]">Evidence:</span>
          {cov.supporting_evidence_ids.length > 0 ? (
            cov.supporting_evidence_ids.map((eid) => <EvidenceChip key={eid} evidenceId={eid} />)
          ) : (
            <span className="text-[#64748B]">None cited</span>
          )}
        </div>

        {/* Rule Trace Table */}
        <div className="overflow-x-auto rounded-md border border-[#E2E8F0]">
          <table className="min-w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#64748B]">
                <th scope="col" className="px-3 py-2 font-semibold uppercase">Rule</th>
                <th scope="col" className="px-3 py-2 font-semibold uppercase">Predicates (3-Valued)</th>
                <th scope="col" className="px-3 py-2 font-semibold uppercase">Result</th>
                <th scope="col" className="px-3 py-2 font-semibold uppercase">Clauses &amp; Evidence</th>
                <th scope="col" className="px-3 py-2 font-semibold uppercase">Explanation</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {cov.rule_trace.map((rt) => (
                <tr key={rt.rule_id} className="align-top hover:bg-slate-50/70">
                  <td className="px-3 py-2.5 whitespace-nowrap">
                    <p className="font-mono-code font-medium text-[#0F2942]">{rt.rule_id}</p>
                    <p className="font-mono-code text-[11px] text-[#64748B]">
                      {rt.rule_type} · {rt.status}
                    </p>
                  </td>
                  <td className="px-3 py-2.5">
                    <div className="flex flex-col gap-1">
                      {Object.entries(rt.predicates).map(([pred, val]) => (
                        <div key={pred} className="flex items-center gap-1.5">
                          <span className="font-mono-code text-[11px] text-[#475569]">
                            {pred}:
                          </span>
                          <TriBoolBadge value={val} />
                        </div>
                      ))}
                    </div>
                  </td>
                  <td className="px-3 py-2.5 whitespace-nowrap">
                    <TriBoolBadge value={rt.result} />
                  </td>
                  <td className="px-3 py-2.5">
                    <div className="flex flex-wrap gap-1">
                      {rt.clause_ids.map((cid) => (
                        <ClauseChip key={cid} clauseId={cid} />
                      ))}
                      {rt.supporting_evidence_ids.map((eid) => (
                        <EvidenceChip key={eid} evidenceId={eid} />
                      ))}
                    </div>
                  </td>
                  <td className="max-w-sm px-3 py-2.5 text-[#475569]">{rt.explanation}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {/* Blocking Unknowns */}
        {cov.blocking_unknowns.length > 0 ? (
          <div className="rounded-md border border-amber-200 bg-amber-50/70 p-3.5 text-xs text-amber-950">
            <h3 className="font-semibold">
              Blocking Outcome-Sensitive Unknowns ({cov.blocking_unknowns.length})
            </h3>
            <ul className="mt-1.5 space-y-1.5">
              {cov.blocking_unknowns.map((unk) => (
                <li key={`${unk.predicate_name}-${unk.reason}`}>
                  <span className="font-mono-code font-semibold">{unk.predicate_name}:</span>{" "}
                  {unk.reason}
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        {cov.reason_codes.length > 0 ? (
          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <span className="font-medium text-[#64748B]">Reason codes:</span>
            {cov.reason_codes.map((code) => (
              <span
                key={code}
                className="font-mono-code rounded border border-[#E2E8F0] bg-[#F8FAFC] px-1.5 py-0.5 text-[#0F2942]"
              >
                {code}
              </span>
            ))}
          </div>
        ) : null}
      </section>

      {/* C. Deductible Breakdown */}
      <section className="vc-surface p-5 space-y-3">
        <div className="flex items-center gap-2 border-b border-[#E2E8F0] pb-3">
          <Calculator className="h-4 w-4 text-[#0F2942]" aria-hidden="true" />
          <h2 className="text-sm font-semibold text-[#0F2942]">
            C. Deductible Calculation (Clause C-05)
          </h2>
        </div>

        {cov.deductible ? (
          <div className="space-y-3">
            <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-3">
                <dt className="text-xs text-[#64748B]">Eligible Repair Amount</dt>
                <dd className="vc-tabular mt-1 text-base font-semibold text-[#0F172A]">
                  {formatEur(cov.deductible.eligible_repair_amount_eur)}
                </dd>
              </div>
              <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-3">
                <dt className="text-xs text-[#64748B]">Policy Deductible</dt>
                <dd className="vc-tabular mt-1 text-base font-semibold text-[#0F172A]">
                  {formatEur(cov.deductible.deductible_eur)}
                </dd>
              </div>
              <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-3">
                <dt className="text-xs text-[#64748B]">Deductible Applied</dt>
                <dd className="vc-tabular mt-1 text-base font-semibold text-[#0F172A]">
                  {formatEur(cov.deductible.deductible_applied_eur)}
                </dd>
              </div>
              <div className="rounded border border-emerald-200 bg-emerald-50 p-3">
                <dt className="text-xs font-medium text-emerald-900">Net Payable Amount</dt>
                <dd className="vc-tabular mt-1 text-base font-semibold text-emerald-900">
                  {formatEur(cov.deductible.payable_amount_eur)}
                </dd>
              </div>
            </dl>
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <p className="font-mono-code text-[#475569]">
                Formula: {cov.deductible.formula}
              </p>
              <div className="flex flex-wrap gap-1">
                {cov.deductible.clause_ids.map((cid) => (
                  <ClauseChip key={cid} clauseId={cid} />
                ))}
                {cov.deductible.supporting_evidence_ids.map((eid) => (
                  <EvidenceChip key={eid} evidenceId={eid} />
                ))}
              </div>
            </div>
          </div>
        ) : (
          <p className="text-xs text-[#64748B]">
            No deductible payable amount calculated (deductible applies only when coverage is
            determinately <code className="font-mono-code">covered</code> and an eligible repair
            amount is established).
          </p>
        )}
      </section>

      {/* D. Fraud L1 vs Fraud L2 */}
      <section className="vc-surface p-5 space-y-4">
        <div className="border-b border-[#E2E8F0] pb-3">
          <h2 className="text-sm font-semibold text-[#0F2942]">
            D. Fraud Assessment — Level 1 (Basic) vs. Level 2 (Full)
          </h2>
          <p className="mt-0.5 text-xs text-[#64748B]">
            Evaluated independently of CoverageAssessment. Missing evidence never creates high
            fraud risk.
          </p>
        </div>

        <div className="flex items-start gap-2 rounded-md border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs font-medium text-amber-950">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-800" aria-hidden="true" />
          <span>Fraud indicators are signals requiring assessment, not proof of fraud.</span>
        </div>

        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <FraudLevelCard title="Stage S2B — Fraud L1 (Basic Screening)" assessment={result.fraud_l1} />
          <FraudLevelCard
            title={
              result.early_exit_used
                ? "Final Fraud Basis (L1 Only — L2 Skipped via Early Exit)"
                : "Stage S5B — Fraud L2 (Full Cross-Modal Assessment)"
            }
            assessment={result.fraud_assessment}
          />
        </div>
      </section>

      {/* E. Early Exit Guard Inspector */}
      <section className="vc-surface p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] pb-3">
          <div>
            <h2 className="text-sm font-semibold text-[#0F2942]">
              E. Early Exit Guard Inspector (7 Deterministic Safety Guards)
            </h2>
            <p className="text-xs text-[#64748B]">
              Mode: <code className="font-mono-code">{result.early_exit_mode}</code> · Early Exit
              used: <code className="font-mono-code">{String(result.early_exit_used)}</code>
            </p>
          </div>
          {ee ? (
            <span
              className={`font-mono-code rounded border px-2 py-0.5 text-xs font-medium ${
                ee.early_exit_eligible
                  ? "border-blue-200 bg-blue-50 text-blue-900"
                  : "border-slate-200 bg-slate-50 text-slate-700"
              }`}
            >
              eligible: {String(ee.early_exit_eligible)} ({7 - ee.failed_guard_ids.length}/7 passed)
            </span>
          ) : null}
        </div>

        {!ee ? (
          <p className="text-xs text-[#64748B]">
            Early Exit guards were not evaluated for this run (
            <code className="font-mono-code">early_exit_mode=&quot;{result.early_exit_mode}&quot;</code>
            ).
          </p>
        ) : (
          <>
            <p className="text-xs text-[#475569]">{ee.summary}</p>
            <div className="overflow-x-auto rounded-md border border-[#E2E8F0]">
              <table className="min-w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#64748B]">
                    <th scope="col" className="px-3 py-2 font-semibold uppercase">Guard ID</th>
                    <th scope="col" className="px-3 py-2 font-semibold uppercase">Verdict</th>
                    <th scope="col" className="px-3 py-2 font-semibold uppercase">Reason &amp; References</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E2E8F0]">
                  {ee.guards.map((g) => (
                    <tr key={g.guard_id} className="align-top">
                      <td className="font-mono-code px-3 py-2.5 font-medium text-[#0F2942] whitespace-nowrap">
                        {g.guard_id}
                      </td>
                      <td className="px-3 py-2.5 whitespace-nowrap">
                        {g.passed ? (
                          <span className="inline-flex items-center gap-1 rounded border border-emerald-200 bg-emerald-50 px-1.5 py-0.5 text-[11px] font-medium text-emerald-800">
                            <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                            Passed
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 rounded border border-amber-200 bg-amber-50 px-1.5 py-0.5 text-[11px] font-medium text-amber-900">
                            <AlertTriangle className="h-3 w-3" aria-hidden="true" />
                            Blocked Early Exit
                          </span>
                        )}
                      </td>
                      <td className="px-3 py-2.5 space-y-1.5">
                        <p className="text-[#475569]">{g.reason}</p>
                        <div className="flex flex-wrap gap-1">
                          {g.clause_ids.map((cid) => (
                            <ClauseChip key={cid} clauseId={cid} />
                          ))}
                          {g.evidence_ids.map((eid) => (
                            <EvidenceChip key={eid} evidenceId={eid} />
                          ))}
                          {g.fact_keys.map((fk) => (
                            <span
                              key={fk}
                              className="font-mono-code rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[10px] text-slate-600"
                            >
                              fact:{fk}
                            </span>
                          ))}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>

      {/* F. DecisionRouter Coherence & Final Route */}
      <section className="vc-surface p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] pb-3">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-[#0F2942]" aria-hidden="true" />
            <div>
              <h2 className="text-sm font-semibold text-[#0F2942]">
                F. DecisionRouter Final Assembly &amp; Coherence Checks (Stage S6)
              </h2>
              <p className="font-mono-code text-xs text-[#64748B]">
                recommended_action: {fd.recommended_action} · evidence_status:{" "}
                {fd.evidence_analysis_status}
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <RouteBadge value={fd.final_route} />
            <span
              className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-xs font-medium ${
                fd.coherence_passed
                  ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                  : "border-rose-200 bg-rose-50 text-rose-800"
              }`}
            >
              {fd.coherence_passed ? (
                <>
                  <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                  Coherence passed
                </>
              ) : (
                <>
                  <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                  Coherence failed
                </>
              )}
            </span>
          </div>
        </div>

        <p className="text-sm leading-relaxed text-[#0F172A]">{fd.explanation}</p>

        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="font-medium text-[#64748B]">Verified Clauses:</span>
          {fd.all_clause_ids.length > 0 ? (
            fd.all_clause_ids.map((cid) => <ClauseChip key={cid} clauseId={cid} />)
          ) : (
            <span className="text-[#64748B]">None</span>
          )}
          <span className="ml-2 font-medium text-[#64748B]">Verified Evidence:</span>
          {fd.evidence_ids.length > 0 ? (
            fd.evidence_ids.map((eid) => <EvidenceChip key={eid} evidenceId={eid} />)
          ) : (
            <span className="text-[#64748B]">None</span>
          )}
        </div>

        {/* Coherence Checks Table */}
        <div className="overflow-x-auto rounded-md border border-[#E2E8F0]">
          <table className="min-w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#64748B]">
                <th scope="col" className="px-3 py-2 font-semibold uppercase">Check ID</th>
                <th scope="col" className="px-3 py-2 font-semibold uppercase">Result</th>
                <th scope="col" className="px-3 py-2 font-semibold uppercase">Severity</th>
                <th scope="col" className="px-3 py-2 font-semibold uppercase">Message</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {fd.coherence_checks.map((chk) => (
                <tr key={chk.check_id}>
                  <td className="font-mono-code px-3 py-2 font-medium text-[#0F2942] whitespace-nowrap">
                    {chk.check_id}
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">
                    {chk.passed ? (
                      <span className="text-emerald-800 font-medium">Passed</span>
                    ) : (
                      <span className="text-rose-800 font-medium">Failed</span>
                    )}
                  </td>
                  <td className="font-mono-code px-3 py-2 text-[#64748B] whitespace-nowrap">
                    {chk.severity}
                  </td>
                  <td className="px-3 py-2 text-[#475569]">{chk.message}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {fd.limitations.length > 0 ? (
          <div className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3 text-xs text-[#475569]">
            <p className="font-semibold text-[#0F2942]">Decision Limitations &amp; Audit Notes</p>
            <ul className="mt-1 list-disc space-y-0.5 pl-4">
              {fd.limitations.map((lim) => (
                <li key={lim}>{lim}</li>
              ))}
            </ul>
          </div>
        ) : null}
      </section>
    </div>
  );
}
