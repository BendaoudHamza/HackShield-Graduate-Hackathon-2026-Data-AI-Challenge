import {
  AlertTriangle,
  BrainCircuit,
  CheckCircle2,
  FileText,
  FlaskConical,
  Image as ImageIcon,
  ShieldCheck,
  XCircle,
} from "lucide-react";

import type { AgentExecutionMetricsPayload } from "../../api/types";
import { EmptyState } from "../../components/common/EmptyState";
import { ExecutionModeBadge } from "../../components/common/StatusBadge";
import {
  EvidenceChip,
  useWorkspace,
} from "../../components/workspace/ProvenanceContext";

function formatUnknownValue(value: unknown): string {
  if (value === null || value === undefined) {
    return "null";
  }
  if (typeof value === "string") {
    return value;
  }
  return JSON.stringify(value, null, 2);
}

function MetricCell({ label, value }: { label: string; value: string | number | null | undefined }) {
  return (
    <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2">
      <p className="text-[11px] text-[#64748B]">{label}</p>
      <p className="vc-tabular font-mono-code mt-0.5 text-sm font-semibold text-[#0F172A]">
        {value === null || value === undefined ? "—" : value}
      </p>
    </div>
  );
}

function MetricsGrid({
  title,
  metrics,
}: {
  title: string;
  metrics: AgentExecutionMetricsPayload | null | undefined;
}) {
  if (!metrics) {
    return (
      <div className="rounded-md border border-[#E2E8F0] p-3.5 text-xs text-[#64748B]">
        {title}: metrics not reported.
      </div>
    );
  }
  return (
    <div className="rounded-md border border-[#E2E8F0] p-3.5">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-[#64748B]">
        {title}
      </h3>
      <div className="mt-2.5 grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
        <MetricCell label="LLM calls" value={metrics.llm_calls} />
        <MetricCell label="Prompt tokens" value={metrics.prompt_tokens} />
        <MetricCell label="Completion tokens" value={metrics.completion_tokens} />
        <MetricCell label="Latency (ms)" value={metrics.latency_ms.toFixed(2)} />
        <MetricCell label="Tool calls" value={metrics.tool_calls_total} />
        <MetricCell label="Parallel tools" value={metrics.parallel_tool_calls} />
        <MetricCell label="Cache hits" value={metrics.cache_hits} />
        <MetricCell label="Tool time (ms)" value={metrics.tool_execution_ms.toFixed(2)} />
        <MetricCell label="HTTP 429s" value={metrics.http_429_count} />
        <MetricCell label="Rate-limit retries" value={metrics.rate_limit_retries} />
        <MetricCell label="Validation retries" value={metrics.validation_retries} />
        <MetricCell label="Context chars" value={metrics.context_chars} />
      </div>
    </div>
  );
}

export function AIAnalysisTab() {
  const { run } = useWorkspace();
  const result = run.result;

  if (!result) {
    return (
      <EmptyState
        title="AI Analysis outputs not yet available"
        description="Multimodal extraction, GeneratorAgent, ReflectionAgent, and validation metrics appear once the run completes."
      />
    );
  }

  const finalAnalysis = result.final_analysis;
  const shadow = result.shadow_evidence_diagnostic;
  const shadowComp = result.shadow_comparison;

  return (
    <div className="space-y-6">
      {/* Clear Non-Decisional AI Boundary Banner */}
      <div className="vc-surface flex flex-col gap-3 border-l-4 border-l-indigo-600 px-4 py-3.5 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-2.5">
          <BrainCircuit className="mt-0.5 h-4 w-4 shrink-0 text-indigo-700" aria-hidden="true" />
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-indigo-950">
              AI &amp; Multimodal Extraction — Non-Decisional Outputs
            </p>
            <p className="mt-0.5 text-xs text-[#475569]">
              Outputs below extract evidence and audit consistency. Contractual coverage,
              deductible, fraud risk, and final routing are computed separately by deterministic
              Python rules in Decision Review.
            </p>
          </div>
        </div>
        <ExecutionModeBadge
          mode={run.execution_metadata.llm_mode}
          model={run.execution_metadata.llm_model}
        />
      </div>

      {/* Early Exit S4 Skipped Notice */}
      {result.early_exit_used && !finalAnalysis ? (
        <div className="rounded-lg border border-blue-200 bg-blue-50/70 px-4 py-3.5 text-sm text-blue-950">
          <p className="font-semibold">
            Stage S4 Full Evidence Analysis Skipped (Guarded Early Exit)
          </p>
          <p className="mt-1 text-xs text-blue-900">
            All 7 early-exit guards passed under opt-in{" "}
            <code className="font-mono-code">early_exit_mode=&quot;enabled&quot;</code>. Image
            analysis, PDF analysis, GeneratorAgent, ReflectionAgent, and EvidenceValidator were
            not invoked for this run.
          </p>
        </div>
      ) : null}

      {/* A. Image Analysis & B. PDF Analysis */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* A. Image Analysis */}
        <section className="vc-surface p-5 space-y-3">
          <div className="flex items-center gap-2 border-b border-[#E2E8F0] pb-3">
            <ImageIcon className="h-4 w-4 text-[#0F2942]" aria-hidden="true" />
            <h2 className="text-sm font-semibold text-[#0F2942]">
              A. Image Analysis ({result.image_outputs.length})
            </h2>
          </div>

          <p className="rounded border border-slate-200 bg-[#F8FAFC] px-2.5 py-1.5 text-[11px] leading-relaxed text-[#475569]">
            Model detections are unverified candidate observations, not confirmed physical damage.
            YOLO scores are uncalibrated model scores, not probabilities of fraud or correctness.
            Missing detections do not prove that damage is absent.
          </p>

          {result.image_outputs.length === 0 ? (
            <p className="text-xs text-[#64748B]">
              No image analysis outputs recorded for this run.
            </p>
          ) : (
            <div className="space-y-3">
              {result.image_outputs.map((img, idx) => (
                <div
                  key={`${img.source_ref}-${idx}`}
                  className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3.5 text-xs space-y-2"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono-code font-semibold text-[#0F2942]">
                      {img.source_ref}
                    </span>
                    <div className="flex flex-wrap gap-1.5">
                      <span
                        className={`font-mono-code rounded border px-1.5 py-0.5 text-[11px] font-medium ${
                          img.status === "analyzed"
                            ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                            : img.status === "failed"
                              ? "border-rose-200 bg-rose-50 text-rose-800"
                              : "border-amber-200 bg-amber-50 text-amber-900"
                        }`}
                      >
                        {img.status}
                      </span>
                      {img.is_synthetic_fixture ? (
                        <span className="rounded border border-slate-200 bg-white px-1.5 py-0.5 text-[11px] text-slate-600">
                          Synthetic SVG fixture
                        </span>
                      ) : null}
                    </div>
                  </div>

                  <p className="text-sm text-[#0F172A]">{img.summary}</p>

                  <dl className="grid grid-cols-2 gap-2 border-t border-[#E2E8F0] pt-2 sm:grid-cols-4">
                    <div>
                      <dt className="text-[#64748B]">Damage detected</dt>
                      <dd className="font-mono-code font-medium">
                        {img.detected_damage === null
                          ? "Unknown"
                          : img.detected_damage
                            ? "Yes"
                            : "No"}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[#64748B]">Vehicle zone</dt>
                      <dd className="font-medium">{img.vehicle_zone}</dd>
                    </div>
                    <div>
                      <dt className="text-[#64748B]">Severity</dt>
                      <dd className="font-mono-code">{img.severity}</dd>
                    </div>
                    <div>
                      <dt className="text-[#64748B]">Model score (uncalibrated)</dt>
                      <dd className="vc-tabular font-mono-code">
                        {img.confidence.toFixed(2)}
                      </dd>
                    </div>
                  </dl>

                  <p className="font-mono-code text-[11px] text-[#64748B]">
                    Model: {img.model_name} v{img.model_version} · Candidate boxes:{" "}
                    {img.bounding_boxes.length}
                  </p>

                  {img.bounding_boxes.length > 0 ? (
                    <div className="overflow-x-auto rounded border border-[#E2E8F0] bg-white">
                      <table className="min-w-full border-collapse text-left text-[11px]">
                        <thead>
                          <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#64748B]">
                            <th scope="col" className="px-2 py-1 font-semibold">Candidate Class</th>
                            <th scope="col" className="px-2 py-1 font-semibold">Score (uncal.)</th>
                            <th scope="col" className="px-2 py-1 font-semibold">Box [x1, y1, x2, y2]</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[#E2E8F0]">
                          {img.bounding_boxes.map((box, bIdx) => (
                            <tr key={`${box.label}-${bIdx}`}>
                              <td className="font-mono-code px-2 py-1 font-medium text-[#0F2942]">
                                {box.label}
                              </td>
                              <td className="vc-tabular font-mono-code px-2 py-1 text-[#0F172A]">
                                {box.confidence.toFixed(2)}
                              </td>
                              <td className="vc-tabular font-mono-code px-2 py-1 text-[#64748B]">
                                [{box.x_min.toFixed(0)}, {box.y_min.toFixed(0)},{" "}
                                {box.x_max.toFixed(0)}, {box.y_max.toFixed(0)}]
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : null}

                  {img.warnings.length > 0 ? (
                    <div className="rounded border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-amber-900">
                      Warnings: {img.warnings.join("; ")}
                    </div>
                  ) : null}
                  {img.error_message ? (
                    <div className="rounded border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-rose-900">
                      Error: {img.error_message}
                    </div>
                  ) : null}
                </div>
              ))}
            </div>
          )}
        </section>

        {/* B. PDF / Document Analysis */}
        <section className="vc-surface p-5 space-y-3">
          <div className="flex items-center gap-2 border-b border-[#E2E8F0] pb-3">
            <FileText className="h-4 w-4 text-[#0F2942]" aria-hidden="true" />
            <h2 className="text-sm font-semibold text-[#0F2942]">
              B. PDF / Document Analysis ({result.pdf_outputs.length})
            </h2>
          </div>

          {result.pdf_outputs.length === 0 ? (
            <p className="text-xs text-[#64748B]">
              No PDF or repair-estimate extraction outputs recorded for this run.
            </p>
          ) : (
            <div className="space-y-3">
              {result.pdf_outputs.map((pdf, idx) => (
                <div
                  key={`${pdf.source_ref}-${idx}`}
                  className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3.5 text-xs space-y-2.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono-code font-semibold text-[#0F2942]">
                      {pdf.source_ref}
                    </span>
                    <div className="flex flex-wrap gap-1.5">
                      <span
                        className={`font-mono-code rounded border px-1.5 py-0.5 text-[11px] font-medium ${
                          pdf.status === "extracted" || pdf.status === "ocr_extracted"
                            ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                            : pdf.status === "failed"
                              ? "border-rose-200 bg-rose-50 text-rose-800"
                              : "border-amber-200 bg-amber-50 text-amber-900"
                        }`}
                      >
                        {pdf.status}
                      </span>
                      <span className="font-mono-code rounded border border-slate-200 bg-white px-1.5 py-0.5 text-[11px] text-slate-600">
                        {pdf.document_type}
                      </span>
                    </div>
                  </div>

                  <div className="flex flex-wrap gap-x-4 gap-y-1 font-mono-code text-[11px] text-[#64748B]">
                    <span>
                      mode=
                      {pdf.ocr_applied
                        ? "scanned_ocr"
                        : pdf.is_scanned
                          ? "scanned_no_ocr"
                          : "digital_text"}
                    </span>
                    <span>is_scanned={String(pdf.is_scanned)}</span>
                    <span>ocr_applied={String(pdf.ocr_applied)}</span>
                    <span>pages={pdf.page_references.length}</span>
                    {pdf.tables.length > 0 ? <span>tables={pdf.tables.length}</span> : null}
                    <span className="vc-tabular">
                      confidence={pdf.confidence.toFixed(2)}
                    </span>
                    <span>
                      parser={pdf.parser_name} v{pdf.parser_version}
                    </span>
                  </div>

                  {pdf.ocr_applied ? (
                    <div className="rounded border border-blue-200 bg-blue-50 px-2.5 py-1.5 text-blue-950">
                      OCR applied (<code className="font-mono-code">is_scanned=true</code>,{" "}
                      <code className="font-mono-code">ocr_applied=true</code>): OCR extraction is
                      not guaranteed to be accurate; verify extracted figures against the original
                      scanned document.
                    </div>
                  ) : null}

                  {pdf.status === "scanned_ocr_required" && !pdf.ocr_applied ? (
                    <div className="rounded border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-amber-900">
                      <span className="font-mono-code font-semibold">scanned_ocr_required</span> (
                      <code className="font-mono-code">is_scanned=true</code>,{" "}
                      <code className="font-mono-code">ocr_applied=false</code>): OCR is not
                      active or failed; scanned PDF content was not extracted.
                    </div>
                  ) : null}

                  {pdf.extracted_fields.length > 0 ? (
                    <div className="overflow-x-auto rounded border border-[#E2E8F0] bg-white">
                      <table className="min-w-full border-collapse text-left text-xs">
                        <thead>
                          <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#64748B]">
                            <th scope="col" className="px-2.5 py-1.5 font-semibold">Field</th>
                            <th scope="col" className="px-2.5 py-1.5 font-semibold">Value</th>
                            <th scope="col" className="px-2.5 py-1.5 font-semibold">Source Ref</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[#E2E8F0]">
                          {pdf.extracted_fields.map((f) => (
                            <tr key={`${f.field_name}-${f.source_ref}`}>
                              <td className="font-mono-code px-2.5 py-1.5 font-medium text-[#0F2942]">
                                {f.field_name}
                              </td>
                              <td className="px-2.5 py-1.5 text-[#0F172A]">{String(f.value)}</td>
                              <td className="font-mono-code px-2.5 py-1.5 text-[11px] text-[#64748B]">
                                {f.source_ref}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : null}

                  {pdf.missing_fields.length > 0 ? (
                    <p className="text-amber-900">
                      Missing fields:{" "}
                      <span className="font-mono-code">{pdf.missing_fields.join(", ")}</span>
                    </p>
                  ) : null}
                  {pdf.warnings.length > 0 ? (
                    <div className="rounded border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-amber-900">
                      Warnings: {pdf.warnings.join("; ")}
                    </div>
                  ) : null}
                  {pdf.errors.length > 0 ? (
                    <div className="rounded border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-rose-900">
                      Errors: {pdf.errors.join("; ")}
                    </div>
                  ) : null}
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      {/* C. Generator Output, D. Reflection Output & E. Validation */}
      {finalAnalysis ? (
        <>
          {/* C. Generator Output */}
          <section className="vc-surface p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] pb-3">
              <div>
                <h2 className="text-sm font-semibold text-[#0F2942]">
                  C. GeneratorAgent Output (Initial Structured Analysis)
                </h2>
                <p className="text-xs text-[#64748B]">
                  Incident category:{" "}
                  <code className="font-mono-code font-semibold text-[#0F2942]">
                    {finalAnalysis.generator_output.incident_category}
                  </code>
                </p>
              </div>
              <span className="font-mono-code rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-0.5 text-[11px] text-[#475569]">
                mode: {finalAnalysis.analysis.analysis_mode}
              </span>
            </div>

            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wide text-[#64748B]">
                  Relevance Assessments ({finalAnalysis.generator_output.relevance_assessments.length})
                </h3>
                <div className="mt-2 overflow-x-auto rounded border border-[#E2E8F0]">
                  <table className="min-w-full border-collapse text-left text-xs">
                    <thead>
                      <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#64748B]">
                        <th scope="col" className="px-2.5 py-2 font-semibold">Evidence</th>
                        <th scope="col" className="px-2.5 py-2 font-semibold">Status</th>
                        <th scope="col" className="px-2.5 py-2 font-semibold">Reason</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#E2E8F0]">
                      {finalAnalysis.generator_output.relevance_assessments.map((rel) => (
                        <tr key={rel.evidence_id}>
                          <td className="px-2.5 py-2 whitespace-nowrap">
                            <EvidenceChip evidenceId={rel.evidence_id} />
                          </td>
                          <td className="font-mono-code px-2.5 py-2 whitespace-nowrap">
                            {rel.status}
                          </td>
                          <td className="px-2.5 py-2 text-[#475569]">{rel.reason}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wide text-[#64748B]">
                  Consistency Findings ({finalAnalysis.generator_output.consistency_findings.length})
                </h3>
                <div className="mt-2 space-y-2">
                  {finalAnalysis.generator_output.consistency_findings.map((finding) => (
                    <div
                      key={finding.check}
                      className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-mono-code font-semibold text-[#0F2942]">
                          {finding.check}
                        </span>
                        <span
                          className={`font-mono-code rounded border px-1.5 py-0.5 text-[11px] font-medium ${
                            finding.outcome === "inconsistent"
                              ? "border-rose-200 bg-rose-50 text-rose-800"
                              : finding.outcome === "ambiguous"
                                ? "border-amber-200 bg-amber-50 text-amber-900"
                                : finding.outcome === "consistent"
                                  ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                                  : "border-slate-200 bg-white text-slate-600"
                          }`}
                        >
                          {finding.outcome}
                        </span>
                      </div>
                      <p className="mt-1 text-[#475569]">{finding.message}</p>
                      <div className="mt-1.5 flex flex-wrap gap-1">
                        {finding.evidence_ids.map((eid) => (
                          <EvidenceChip key={eid} evidenceId={eid} />
                        ))}
                        {finding.excluded_evidence_ids.map((eid) => (
                          <EvidenceChip key={`excl-${eid}`} evidenceId={eid} variant="muted" />
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>

            <details className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2.5 text-xs">
              <summary className="cursor-pointer font-medium text-[#0F2942]">
                Raw GeneratorOutput technical JSON
              </summary>
              <pre className="font-mono-code mt-2 overflow-x-auto text-[11px] text-[#0F172A]">
                {JSON.stringify(finalAnalysis.generator_output, null, 2)}
              </pre>
            </details>
          </section>

          {/* D. Reflection Output & Correction Diff Viewer */}
          <section className="vc-surface p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] pb-3">
              <div>
                <h2 className="text-sm font-semibold text-[#0F2942]">
                  D. ReflectionAgent Audit &amp; Bijective Diff Viewer
                </h2>
                <p className="text-xs text-[#64748B]">
                  Single-pass critique verifying citations, logical distinctions, and traceable
                  corrections.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={`font-mono-code rounded border px-2 py-0.5 text-xs font-semibold ${
                    finalAnalysis.reflection_output.decision === "approved"
                      ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                      : finalAnalysis.reflection_output.decision === "corrected"
                        ? "border-blue-200 bg-blue-50 text-blue-900"
                        : "border-rose-200 bg-rose-50 text-rose-800"
                  }`}
                >
                  decision: {finalAnalysis.reflection_output.decision}
                </span>
                {finalAnalysis.reflection_output.requires_human_review ? (
                  <span className="rounded border border-amber-300 bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-900">
                    Requires human review
                  </span>
                ) : null}
              </div>
            </div>

            <p className="text-sm text-[#0F172A]">
              {finalAnalysis.reflection_output.justification}
            </p>

            {finalAnalysis.reflection_output.rejection_reason ? (
              <div className="rounded-md border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-900">
                <strong>Rejection reason:</strong>{" "}
                {finalAnalysis.reflection_output.rejection_reason}
              </div>
            ) : null}

            {/* Critiques */}
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wide text-[#64748B]">
                Critiques ({finalAnalysis.reflection_output.critiques.length})
              </h3>
              {finalAnalysis.reflection_output.critiques.length === 0 ? (
                <p className="mt-1.5 text-xs text-[#64748B]">
                  No critiques raised — initial GeneratorOutput was approved as-is.
                </p>
              ) : (
                <ul className="mt-2 space-y-2 text-xs">
                  {finalAnalysis.reflection_output.critiques.map((cr, idx) => (
                    <li
                      key={cr.critique_id ?? `cr-${idx}`}
                      className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-3"
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        {cr.critique_id ? (
                          <span className="font-mono-code font-semibold text-[#0F2942]">
                            {cr.critique_id}
                          </span>
                        ) : null}
                        <span className="font-mono-code rounded bg-slate-200/70 px-1.5 py-0.5 text-[11px]">
                          {cr.category}
                        </span>
                        <span className="font-mono-code text-[11px] text-[#64748B]">
                          severity: {cr.severity}
                        </span>
                      </div>
                      <p className="mt-1 text-[#0F172A]">{cr.message}</p>
                      {cr.why_incorrect ? (
                        <p className="mt-1 text-[#64748B]">Why incorrect: {cr.why_incorrect}</p>
                      ) : null}
                      {cr.evidence_ids.length > 0 ? (
                        <div className="mt-1.5 flex flex-wrap gap-1">
                          {cr.evidence_ids.map((eid) => (
                            <EvidenceChip key={eid} evidenceId={eid} />
                          ))}
                        </div>
                      ) : null}
                    </li>
                  ))}
                </ul>
              )}
            </div>

            {/* Side-by-side Correction Diff Viewer */}
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wide text-[#64748B]">
                Bijective Corrections ({finalAnalysis.reflection_output.corrections.length})
              </h3>
              {finalAnalysis.reflection_output.corrections.length === 0 ? (
                <p className="mt-1.5 text-xs text-[#64748B]">
                  No corrections applied.
                </p>
              ) : (
                <div className="mt-2 space-y-2.5">
                  {finalAnalysis.reflection_output.corrections.map((corr, idx) => (
                    <div
                      key={`${corr.target_type}-${corr.target_key ?? idx}-${corr.field_name ?? ""}`}
                      className="rounded-md border border-[#E2E8F0] p-3 text-xs"
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono-code font-semibold text-[#0F2942]">
                          {corr.target_type}
                          {corr.target_key ? ` / ${corr.target_key}` : ""}
                          {corr.field_name ? `.${corr.field_name}` : ""}
                        </span>
                        <span className="font-mono-code rounded bg-blue-50 px-1.5 py-0.5 text-[11px] text-blue-800">
                          {corr.operation}
                        </span>
                      </div>
                      <p className="mt-1 text-[#475569]">{corr.reason}</p>
                      <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
                        <div className="rounded border border-rose-200 bg-rose-50/60 p-2">
                          <p className="text-[10px] font-semibold uppercase text-rose-800">
                            Original Value
                          </p>
                          <pre className="font-mono-code mt-1 whitespace-pre-wrap break-words text-[11px] text-rose-950">
                            {formatUnknownValue(corr.original_value)}
                          </pre>
                        </div>
                        <div className="rounded border border-emerald-200 bg-emerald-50/60 p-2">
                          <p className="text-[10px] font-semibold uppercase text-emerald-800">
                            Corrected Value
                          </p>
                          <pre className="font-mono-code mt-1 whitespace-pre-wrap break-words text-[11px] text-emerald-950">
                            {formatUnknownValue(corr.corrected_value)}
                          </pre>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>

          {/* E. Evidence Validation & F. LLM Execution Metrics */}
          <section className="vc-surface p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] pb-3">
              <div className="flex items-center gap-2">
                <ShieldCheck className="h-4 w-4 text-[#0F2942]" aria-hidden="true" />
                <div>
                  <h2 className="text-sm font-semibold text-[#0F2942]">
                    E. Deterministic Evidence Validation &amp; F. Execution Metrics
                  </h2>
                  <p className="text-xs text-[#64748B]">
                    Validation verifies schema, citation integrity, and correction bijection —
                    distinct from contractual coverage approval.
                  </p>
                </div>
              </div>
              <span
                className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-xs font-medium ${
                  finalAnalysis.validation_passed
                    ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                    : "border-rose-200 bg-rose-50 text-rose-800"
                }`}
              >
                {finalAnalysis.validation_passed ? (
                  <>
                    <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                    validation_passed = true
                  </>
                ) : (
                  <>
                    <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                    validation_passed = false
                  </>
                )}
              </span>
            </div>

            {finalAnalysis.validation_errors.length > 0 ? (
              <div className="rounded-md border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-900">
                <p className="font-semibold">Validation Errors:</p>
                <ul className="mt-1 list-disc space-y-0.5 pl-4">
                  {finalAnalysis.validation_errors.map((err) => (
                    <li key={err}>{err}</li>
                  ))}
                </ul>
              </div>
            ) : null}

            <MetricsGrid title="Aggregated S4 Metrics (Total)" metrics={finalAnalysis.total_metrics} />
            <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
              <MetricsGrid
                title="GeneratorAgent Metrics"
                metrics={finalAnalysis.generator_output.metrics}
              />
              <MetricsGrid
                title="ReflectionAgent Metrics"
                metrics={finalAnalysis.reflection_output.metrics}
              />
            </div>
          </section>
        </>
      ) : null}

      {/* G. Experimental Shadow EvidenceAnalysisAgent */}
      <section className="rounded-lg border-2 border-dashed border-slate-300 bg-white p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] pb-3">
          <div className="flex items-center gap-2">
            <FlaskConical className="h-4 w-4 text-slate-600" aria-hidden="true" />
            <div>
              <h2 className="text-sm font-semibold text-[#0F2942]">
                G. Experimental Shadow Agent — Does Not Affect Final Decision
              </h2>
              <p className="text-xs text-[#64748B]">
                Optional isolated diagnostic run of legacy EvidenceAnalysisAgent (disabled by
                default; cannot alter EvidenceStore, coverage, fraud, or routing).
              </p>
            </div>
          </div>
          <span className="font-mono-code rounded border border-slate-200 bg-slate-100 px-2 py-0.5 text-xs text-slate-700">
            status: {shadow ? shadow.status : "disabled"}
          </span>
        </div>

        {!shadow || shadow.status === "disabled" ? (
          <p className="text-xs text-[#64748B]">
            Shadow EvidenceAnalysisAgent was disabled for this run.
          </p>
        ) : shadow.status === "skipped_early_exit" ? (
          <p className="text-xs text-[#64748B]">
            Shadow EvidenceAnalysisAgent was skipped because guarded Early Exit triggered.
          </p>
        ) : (
          <div className="space-y-3 text-xs">
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
              <MetricCell label="Executed" value={shadow.executed ? "Yes" : "No"} />
              <MetricCell label="LLM / backend turns" value={shadow.llm_calls} />
              <MetricCell label="Tool calls" value={shadow.tool_calls_total} />
              <MetricCell label="Latency (ms)" value={shadow.latency_ms.toFixed(2)} />
              <MetricCell label="Prompt tokens" value={shadow.prompt_tokens} />
              <MetricCell label="Invalid IDs" value={shadow.invalid_evidence_ids.length} />
            </div>

            {shadow.error_message ? (
              <div className="flex items-start gap-2 rounded border border-rose-200 bg-rose-50 px-3 py-2 text-rose-900">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <span>
                  Shadow failure ({shadow.error_type ?? "Error"}): {shadow.error_message}
                </span>
              </div>
            ) : null}

            {shadowComp ? (
              <div className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3 space-y-1.5">
                <p className="font-semibold text-[#0F2942]">Active vs. Shadow Comparison</p>
                <p className="text-[#475569]">{shadowComp.grounding_summary}</p>
                <div className="flex flex-wrap gap-x-4 gap-y-1 font-mono-code text-[11px] text-[#475569]">
                  <span>category_match: {String(shadowComp.incident_category_match)}</span>
                  <span>
                    relevance_agreement:{" "}
                    {shadowComp.relevance_agreement_rate !== null
                      ? `${Math.round(shadowComp.relevance_agreement_rate * 100)}%`
                      : "—"}
                  </span>
                  <span>contradiction_match: {String(shadowComp.contradiction_agreement)}</span>
                  <span>
                    store_coverage: {Math.round(shadowComp.active_store_coverage_ratio * 100)}% /{" "}
                    {shadowComp.shadow_store_coverage_ratio !== null
                      ? `${Math.round(shadowComp.shadow_store_coverage_ratio * 100)}%`
                      : "—"}
                  </span>
                </div>
              </div>
            ) : null}
          </div>
        )}
      </section>
    </div>
  );
}
