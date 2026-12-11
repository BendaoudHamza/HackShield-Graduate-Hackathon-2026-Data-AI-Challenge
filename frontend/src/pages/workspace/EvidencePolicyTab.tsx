import {
  AlertTriangle,
  BookOpen,
  Download,
  Eye,
  FileSearch,
  Hash,
  Info,
} from "lucide-react";
import { useState } from "react";

import { apiClient } from "../../api/client";
import type {
  AttachmentPublicMetadata,
  ClaimFactPayload,
  FactEpistemicStatus,
  ManifestRequirementStatus,
  RequirementStatus,
} from "../../api/types";
import { EmptyState } from "../../components/common/EmptyState";
import {
  AttachmentPreviewModal,
  getSafePreviewKind,
} from "../../components/workspace/AttachmentPreviewModal";
import {
  ClauseChip,
  EvidenceChip,
  useWorkspace,
} from "../../components/workspace/ProvenanceContext";
import { formatBytes, formatEur } from "../../utils/format";

function FactStatusBadge({ status }: { status: FactEpistemicStatus }) {
  const styles: Record<FactEpistemicStatus, string> = {
    established: "border-emerald-200 bg-emerald-50 text-emerald-800",
    uncertain: "border-amber-200 bg-amber-50 text-amber-900",
    missing: "border-slate-200 bg-slate-100 text-slate-700",
  };
  const labels: Record<FactEpistemicStatus, string> = {
    established: "Established",
    uncertain: "Uncertain",
    missing: "Missing",
  };
  return (
    <span className={`inline-flex rounded border px-1.5 py-0.5 text-[11px] font-medium ${styles[status]}`}>
      {labels[status]}
    </span>
  );
}

function RequirementStatusBadge({
  status,
}: {
  status: ManifestRequirementStatus | RequirementStatus;
}) {
  const map: Record<string, string> = {
    satisfied: "border-emerald-200 bg-emerald-50 text-emerald-800",
    satisfied_by_alternative: "border-emerald-200 bg-emerald-50 text-emerald-800",
    present: "border-blue-200 bg-blue-50 text-blue-800",
    missing: "border-amber-200 bg-amber-50 text-amber-900",
    unusable: "border-rose-200 bg-rose-50 text-rose-800",
    not_triggered: "border-slate-200 bg-slate-50 text-slate-600",
  };
  return (
    <span
      className={`font-mono-code inline-flex rounded border px-1.5 py-0.5 text-[11px] font-medium ${
        map[status] ?? "border-slate-200 bg-slate-50 text-slate-700"
      }`}
    >
      {status}
    </span>
  );
}

function formatFactValue(value: ClaimFactPayload["value"]): string {
  if (value === null || value === undefined) {
    return "—";
  }
  if (typeof value === "boolean") {
    return value ? "true" : "false";
  }
  return String(value);
}

function RunAttachmentsList({
  attachments,
  onPreview,
}: {
  attachments: AttachmentPublicMetadata[];
  onPreview: (att: AttachmentPublicMetadata) => void;
}) {
  if (attachments.length === 0) {
    return <p className="mt-2 text-xs text-[#64748B]">No attachments submitted for this run.</p>;
  }

  return (
    <ul className="mt-2 space-y-2 text-xs">
      {attachments.map((att) => {
        const previewKind = getSafePreviewKind(att);
        const isSvg = att.extension.toLowerCase() === ".svg";
        const downloadUrl = att.preview_url
          ? apiClient.resolveAttachmentUrl(att.preview_url)
          : null;

        return (
          <li
            key={att.attachment_id}
            className="flex flex-col gap-2 rounded border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2.5 sm:flex-row sm:items-center sm:justify-between"
          >
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <p className="font-mono-code truncate font-medium text-[#0F2942]">
                  {att.display_name}
                </p>
                <span
                  className={`rounded border px-1.5 py-0.5 text-[10px] font-medium ${
                    att.exists
                      ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                      : "border-rose-200 bg-rose-50 text-rose-800"
                  }`}
                >
                  {att.exists ? "Available" : "Missing"}
                </span>
              </div>
              <p className="mt-0.5 text-[11px] text-[#64748B]">
                {att.attachment_type} ({att.extension || "file"})
                {att.size_bytes !== null ? ` · ${formatBytes(att.size_bytes)}` : ""}
                {isSvg ? " · inline SVG preview blocked" : ""}
              </p>
            </div>

            <div className="flex shrink-0 flex-wrap items-center gap-2">
              {previewKind !== "none" ? (
                <button
                  type="button"
                  onClick={() => onPreview(att)}
                  className="inline-flex items-center gap-1 rounded border border-[#CBD5E1] bg-white px-2 py-1 text-[11px] font-medium text-[#0F2942] hover:bg-slate-50"
                >
                  <Eye className="h-3 w-3" aria-hidden="true" />
                  Preview
                </button>
              ) : null}
              {downloadUrl ? (
                <a
                  href={downloadUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  download={att.display_name}
                  className="inline-flex items-center gap-1 font-medium text-[#1D4ED8] hover:underline"
                >
                  <Download className="h-3 w-3" aria-hidden="true" />
                  {isSvg ? "Safe download" : "Download"}
                </a>
              ) : (
                <span className="text-[11px] text-[#64748B]">Unavailable</span>
              )}
            </div>
          </li>
        );
      })}
    </ul>
  );
}

export function EvidencePolicyTab() {
  const { run, inspectEvidence, inspectClause } = useWorkspace();
  const [previewAttachment, setPreviewAttachment] =
    useState<AttachmentPublicMetadata | null>(null);
  const result = run.result;

  if (!result) {
    return (
      <div className="space-y-4">
        <div className="vc-surface p-5 space-y-4">
          <h2 className="text-sm font-semibold text-[#0F2942]">Submitted Claim Summary</h2>
          <dl className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-3">
            <div>
              <dt className="text-[#64748B]">Policy ID</dt>
              <dd className="font-mono-code mt-0.5 font-medium text-[#0F2942]">
                {run.claim_summary.policy_id}
              </dd>
            </div>
            <div>
              <dt className="text-[#64748B]">Incident date</dt>
              <dd className="vc-tabular mt-0.5 text-[#0F172A]">
                {run.claim_summary.incident_date}
              </dd>
            </div>
            <div>
              <dt className="text-[#64748B]">Declared amount</dt>
              <dd className="vc-tabular mt-0.5 font-medium text-[#0F172A]">
                {formatEur(run.claim_summary.declared_amount_eur)}
              </dd>
            </div>
            <div className="sm:col-span-3">
              <dt className="text-[#64748B]">Description</dt>
              <dd className="mt-0.5 text-sm text-[#0F172A]">{run.claim_summary.description}</dd>
            </div>
          </dl>

          <div className="border-t border-[#E2E8F0] pt-4">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-[#64748B]">
              Submitted Attachments ({run.attachments.length})
            </h3>
            <RunAttachmentsList
              attachments={run.attachments}
              onPreview={setPreviewAttachment}
            />
          </div>
        </div>
        <EmptyState
          title="EvidenceStore and PolicyPackage not yet available"
          description="Detailed facts, policy resolution, sufficiency checks, and evidence provenance appear once the run reaches completed status."
        />
        <AttachmentPreviewModal
          attachment={previewAttachment}
          onClose={() => setPreviewAttachment(null)}
        />
      </div>
    );
  }

  const bf = result.basic_facts;
  const factsList: ClaimFactPayload[] = bf
    ? [
        bf.policy_id,
        bf.incident_date,
        bf.declared_incident_type,
        bf.declared_incident_category,
        bf.incident_description,
        bf.declared_amount_eur,
        bf.declared_at,
        bf.declared_mechanical_failure,
        bf.declared_collision_involvement,
        bf.physical_cause_verified,
      ]
    : [];

  const policy = result.policy_package;
  const clauses = Object.values(policy.clauses);
  const manifest = result.manifest_assessment;
  const sufficiency = result.evidence_sufficiency;
  const store = result.evidence_store;
  const artifactEntries = Object.entries(result.artifact_hashes);

  return (
    <div className="space-y-6">
      {/* Section Header */}
      <div className="flex items-start gap-2.5 rounded-lg border border-[#E2E8F0] bg-white px-4 py-3 text-xs text-[#0F2942]">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-[#0F2942]" aria-hidden="true" />
        <p className="leading-relaxed">
          <strong>Evidence &amp; Policy Source Material:</strong> Inspect normalized intake facts,
          pinned policy clauses, requirement sufficiency, and the immutable EvidenceStore. Click
          any <code className="font-mono-code">ev-*</code> or{" "}
          <code className="font-mono-code">C-0*</code> badge to open the Provenance Inspector.
        </p>
      </div>

      {/* A. Basic Claim Facts */}
      <section className="vc-surface p-5">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] pb-3">
          <div>
            <h2 className="text-sm font-semibold text-[#0F2942]">
              A. Basic Claim Facts (Stage S1 Projection)
            </h2>
            <p className="text-xs text-[#64748B]">
              Read-only projection distinguishing claimant declarations from verified physical cause.
            </p>
          </div>
          {bf?.cheap_source_conflict ? (
            <span className="inline-flex items-center gap-1 rounded border border-amber-300 bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-900">
              <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
              Preliminary Source Conflict
            </span>
          ) : null}
        </div>

        {!bf ? (
          <p className="mt-3 text-xs text-[#64748B]">
            BasicClaimFacts projection was not computed for this run (
            <code className="font-mono-code">early_exit_mode=&quot;{result.early_exit_mode}&quot;</code>
            ).
          </p>
        ) : (
          <>
            {bf.cheap_source_conflict && bf.cheap_source_conflict_reasons.length > 0 ? (
              <div className="mt-3 rounded-md border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-950">
                <p className="font-semibold">Detected Preliminary Source Conflict(s):</p>
                <ul className="mt-1 list-disc space-y-0.5 pl-4">
                  {bf.cheap_source_conflict_reasons.map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ul>
              </div>
            ) : null}

            <div className="mt-3 overflow-x-auto">
              <table className="min-w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#64748B]">
                    <th scope="col" className="px-3 py-2 font-semibold uppercase">Fact Key</th>
                    <th scope="col" className="px-3 py-2 font-semibold uppercase">Value</th>
                    <th scope="col" className="px-3 py-2 font-semibold uppercase">Epistemic</th>
                    <th scope="col" className="px-3 py-2 font-semibold uppercase">Provenance Tier</th>
                    <th scope="col" className="px-3 py-2 font-semibold uppercase">Evidence / Ref</th>
                    <th scope="col" className="px-3 py-2 font-semibold uppercase">Notes</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E2E8F0]">
                  {factsList.map((fact) => (
                    <tr key={fact.fact_id} className="hover:bg-slate-50/70">
                      <td className="font-mono-code px-3 py-2.5 font-medium text-[#0F2942] whitespace-nowrap">
                        {fact.key}
                      </td>
                      <td className="max-w-xs px-3 py-2.5 text-[#0F172A] break-words">
                        {formatFactValue(fact.value)}
                      </td>
                      <td className="px-3 py-2.5 whitespace-nowrap">
                        <FactStatusBadge status={fact.status} />
                      </td>
                      <td className="font-mono-code px-3 py-2.5 text-[#475569] whitespace-nowrap">
                        {fact.provenance_tier}
                      </td>
                      <td className="px-3 py-2.5">
                        <div className="flex flex-col items-start gap-1">
                          {fact.evidence_id ? (
                            <EvidenceChip evidenceId={fact.evidence_id} />
                          ) : null}
                          {fact.source_ref ? (
                            <span className="font-mono-code text-[11px] text-[#64748B]">
                              {fact.source_ref}
                            </span>
                          ) : null}
                        </div>
                      </td>
                      <td className="max-w-xs px-3 py-2.5 text-[#64748B]">
                        {fact.explanation ?? "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>

      {/* B. Policy Package & Verbatim Clause Explorer */}
      <section className="vc-surface p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] pb-3">
          <div className="flex items-center gap-2">
            <BookOpen className="h-4 w-4 text-[#0F2942]" aria-hidden="true" />
            <div>
              <h2 className="text-sm font-semibold text-[#0F2942]">
                B. Policy Package &amp; Verbatim Clauses (Stage S2A)
              </h2>
              <p className="text-xs text-[#64748B]">
                Resolved policy schedule, coverage rules, exclusions, and SHA-256 verified clause wording.
              </p>
            </div>
          </div>
          <div className="flex flex-wrap gap-1.5">
            <span className="font-mono-code rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-0.5 text-[11px] text-[#0F2942]">
              resolution: {policy.resolution_status}
            </span>
            <span
              className={`font-mono-code rounded border px-2 py-0.5 text-[11px] ${
                policy.validity_status === "in_force"
                  ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                  : policy.validity_status === "not_in_force"
                    ? "border-rose-200 bg-rose-50 text-rose-800"
                    : "border-amber-200 bg-amber-50 text-amber-900"
              }`}
            >
              validity: {policy.validity_status}
            </span>
          </div>
        </div>

        <dl className="grid grid-cols-1 gap-3 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3.5 text-xs sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <dt className="text-[#64748B]">Policy ID</dt>
            <dd className="font-mono-code mt-0.5 font-semibold text-[#0F2942]">{policy.policy_id}</dd>
          </div>
          <div>
            <dt className="text-[#64748B]">Effective Window</dt>
            <dd className="vc-tabular mt-0.5 text-[#0F172A]">
              {policy.effective_from ?? "Unknown"} → {policy.effective_to ?? "Unknown"}
            </dd>
          </div>
          <div>
            <dt className="text-[#64748B]">Source Policy Version / Revision</dt>
            <dd className="font-mono-code mt-0.5 text-[#0F172A]">
              {policy.source_policy_version ?? "None"} · {policy.source_revision_id}
            </dd>
          </div>
          <div>
            <dt className="text-[#64748B]">Deductible Rule</dt>
            <dd className="vc-tabular mt-0.5 font-medium text-[#0F172A]">
              {policy.deductible ? formatEur(policy.deductible.deductible_eur) : "Not resolved"}
            </dd>
          </div>
        </dl>

        {/* Declared Coverages, Coverage Parts, Exclusions, Endorsements */}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div className="rounded-md border border-[#E2E8F0] p-3.5">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-[#64748B]">
              Declared Coverages &amp; Grounded Parts
            </h3>
            {policy.declared_coverages.length > 0 ? (
              <ul className="mt-2 space-y-2 text-xs">
                {policy.declared_coverages.map((cov) => (
                  <li key={cov.raw_name} className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono-code font-semibold text-[#0F2942]">
                        {cov.canonical_name}
                      </span>
                      <span
                        className={`rounded px-1.5 py-0.5 text-[11px] font-medium ${
                          cov.has_grounded_contractual_rule
                            ? "bg-emerald-50 text-emerald-800"
                            : "bg-amber-50 text-amber-900"
                        }`}
                      >
                        {cov.has_grounded_contractual_rule
                          ? "Grounded contractual rule"
                          : "No grounded contractual rule"}
                      </span>
                    </div>
                    {cov.normalized_from_alias ? (
                      <p className="mt-1 text-[11px] text-[#64748B]">
                        Normalized from source alias: &quot;{cov.raw_name}&quot;
                      </p>
                    ) : null}
                    {cov.rule_gap_note ? (
                      <p className="mt-1 text-[11px] text-amber-900">{cov.rule_gap_note}</p>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-2 text-xs text-[#64748B]">No declared coverages resolved.</p>
            )}
          </div>

          <div className="rounded-md border border-[#E2E8F0] p-3.5 space-y-3">
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wide text-[#64748B]">
                Grounded Exclusions ({policy.exclusions.length})
              </h3>
              {policy.exclusions.length > 0 ? (
                <ul className="mt-1.5 space-y-1.5 text-xs">
                  {policy.exclusions.map((ex) => (
                    <li key={ex.exclusion_id} className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-2.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-mono-code font-medium text-[#0F2942]">
                          {ex.exclusion_id}
                        </span>
                        <div className="flex gap-1">
                          {ex.clause_ids.map((cid) => (
                            <ClauseChip key={cid} clauseId={cid} />
                          ))}
                        </div>
                      </div>
                      <p className="mt-1 text-[#475569]">{ex.description}</p>
                      <p className="font-mono-code mt-1 text-[11px] text-[#64748B]">
                        Scope: {ex.applies_to_coverages.join(", ")}
                      </p>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-1.5 text-xs text-[#64748B]">No grounded exclusions in package.</p>
              )}
            </div>

            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wide text-[#64748B]">
                Endorsements ({policy.endorsements.length})
              </h3>
              {policy.endorsements.length > 0 ? (
                <ul className="mt-1.5 space-y-1 text-xs">
                  {policy.endorsements.map((end) => (
                    <li key={end.endorsement_id} className="rounded border border-[#E2E8F0] p-2">
                      <span className="font-mono-code font-medium">{end.endorsement_id}</span> (
                      {end.effect}) — {end.description}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-1 text-xs text-[#64748B]">No endorsements on this policy.</p>
              )}
            </div>
          </div>
        </div>

        {/* Verbatim Clause Explorer */}
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wide text-[#64748B]">
            Verbatim Contract Clauses ({clauses.length})
          </h3>
          {clauses.length > 0 ? (
            <div className="mt-2 grid grid-cols-1 gap-3 md:grid-cols-2">
              {clauses.map((clause) => (
                <article
                  key={clause.clause_id}
                  className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3.5"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-2">
                        <ClauseChip clauseId={clause.clause_id} />
                        <span className="text-xs font-semibold text-[#0F2942]">
                          {clause.title ?? "Contract Clause"}
                        </span>
                      </div>
                      <p className="font-mono-code mt-1 text-[11px] text-[#64748B]">
                        {clause.source_ref}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => inspectClause(clause.clause_id)}
                      className="text-[11px] font-medium text-[#1D4ED8] hover:underline"
                    >
                      Inspect
                    </button>
                  </div>
                  <p className="mt-2 whitespace-pre-wrap text-xs leading-relaxed text-[#0F172A]">
                    {clause.text}
                  </p>
                  <p className="font-mono-code mt-2 truncate text-[10px] text-[#64748B]" title={clause.sha256}>
                    SHA-256: {clause.sha256}
                  </p>
                </article>
              ))}
            </div>
          ) : (
            <p className="mt-2 text-xs text-[#64748B]">No verbatim clauses present in PolicyPackage.</p>
          )}
        </div>
      </section>

      {/* C. Manifest Gate vs. Evidence Sufficiency */}
      <section className="vc-surface p-5 space-y-3">
        <div className="border-b border-[#E2E8F0] pb-3">
          <h2 className="text-sm font-semibold text-[#0F2942]">
            C. Manifest Gate (Pre-Analysis) vs. Evidence Sufficiency (Post-Extraction)
          </h2>
          <p className="mt-0.5 text-xs text-[#64748B]">
            Attachment presence does not mean evidence sufficiency. Missing or unreadable evidence
            is never equated with fraud.
          </p>
        </div>

        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {/* Manifest Gate */}
          <div className="rounded-md border border-[#E2E8F0] p-3.5">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-[#0F2942]">
              Stage S3 — Manifest Gate (Submission Presence Only)
            </h3>
            {!manifest ? (
              <p className="mt-2 text-xs text-[#64748B]">
                Not evaluated (early_exit_mode=&quot;{result.early_exit_mode}&quot;).
              </p>
            ) : manifest.requirements.length === 0 ? (
              <p className="mt-2 text-xs text-[#64748B]">No requirements evaluated.</p>
            ) : (
              <ul className="mt-2.5 space-y-2 text-xs">
                {manifest.requirements.map((req) => (
                  <li key={req.requirement_id} className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono-code font-medium text-[#0F2942]">
                        {req.requirement_id}
                      </span>
                      <RequirementStatusBadge status={req.status} />
                    </div>
                    <p className="mt-1 text-[#475569]">{req.reason}</p>
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      {req.clause_ids.map((cid) => (
                        <ClauseChip key={cid} clauseId={cid} />
                      ))}
                      {req.present_evidence_ids.map((eid) => (
                        <EvidenceChip key={eid} evidenceId={eid} />
                      ))}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>

          {/* S4 Evidence Sufficiency */}
          <div className="rounded-md border border-[#E2E8F0] p-3.5">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-[#0F2942]">
              Stage S4 — Policy-Aware Evidence Sufficiency
            </h3>
            {sufficiency.length === 0 ? (
              <p className="mt-2 text-xs text-[#64748B]">
                {result.early_exit_used
                  ? "Post-extraction sufficiency skipped because guarded Early Exit was used."
                  : "No post-extraction sufficiency items recorded."}
              </p>
            ) : (
              <ul className="mt-2.5 space-y-2 text-xs">
                {sufficiency.map((req) => (
                  <li key={req.requirement_id} className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono-code font-medium text-[#0F2942]">
                        {req.requirement_id}
                      </span>
                      <div className="flex items-center gap-1.5">
                        <RequirementStatusBadge status={req.status} />
                        {req.blocks_decision ? (
                          <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-900">
                            Blocks decision
                          </span>
                        ) : null}
                      </div>
                    </div>
                    <p className="mt-1 text-[#475569]">{req.reason}</p>
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      {req.clause_ids.map((cid) => (
                        <ClauseChip key={cid} clauseId={cid} />
                      ))}
                      {req.supporting_evidence_ids.map((eid) => (
                        <EvidenceChip key={eid} evidenceId={eid} />
                      ))}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </section>

      {/* D. EvidenceStore Explorer & Attachments */}
      <section className="vc-surface p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] pb-3">
          <div className="flex items-center gap-2">
            <FileSearch className="h-4 w-4 text-[#0F2942]" aria-hidden="true" />
            <div>
              <h2 className="text-sm font-semibold text-[#0F2942]">
                D. Immutable EvidenceStore Explorer ({store.evidences.length} records)
              </h2>
              <p className="text-xs text-[#64748B]">
                Select any evidence row to inspect exact attributes, provenance, and safe preview status.
              </p>
            </div>
          </div>
          <span className="font-mono-code rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-0.5 text-[11px] text-[#0F2942]">
            store.consistency: {store.consistency.status}
          </span>
        </div>

        {store.consistency.issues.length > 0 ? (
          <div className="rounded-md border border-amber-200 bg-amber-50/70 px-3.5 py-2.5 text-xs text-amber-950">
            <p className="font-semibold">Recorded Consistency / Ingestion Issues:</p>
            <ul className="mt-1 list-disc space-y-0.5 pl-4">
              {store.consistency.issues.map((issue) => (
                <li key={issue}>{issue}</li>
              ))}
            </ul>
          </div>
        ) : null}

        <div className="overflow-x-auto">
          <table className="min-w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#64748B]">
                <th scope="col" className="px-3 py-2 font-semibold uppercase">Evidence ID</th>
                <th scope="col" className="px-3 py-2 font-semibold uppercase">Type</th>
                <th scope="col" className="px-3 py-2 font-semibold uppercase">Source Ref</th>
                <th scope="col" className="px-3 py-2 font-semibold uppercase">Claim / Extracted Fact</th>
                <th scope="col" className="px-3 py-2 text-right font-semibold uppercase">Conf.</th>
                <th scope="col" className="px-3 py-2 text-right font-semibold uppercase">Provenance</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {store.evidences.map((ev) => (
                <tr key={ev.evidence_id} className="hover:bg-slate-50/70">
                  <td className="px-3 py-2.5 whitespace-nowrap">
                    <EvidenceChip evidenceId={ev.evidence_id} />
                  </td>
                  <td className="font-mono-code px-3 py-2.5 text-[#475569] whitespace-nowrap">
                    {ev.source_type}
                  </td>
                  <td className="font-mono-code max-w-[180px] truncate px-3 py-2.5 text-[#64748B]" title={ev.source_ref ?? ""}>
                    {ev.source_ref ?? "—"}
                  </td>
                  <td className="max-w-md px-3 py-2.5 text-[#0F172A]">{ev.claim}</td>
                  <td className="vc-tabular font-mono-code px-3 py-2.5 text-right text-[#475569] whitespace-nowrap">
                    {ev.confidence !== null ? `${Math.round(ev.confidence * 100)}%` : "—"}
                  </td>
                  <td className="px-3 py-2.5 text-right whitespace-nowrap">
                    <button
                      type="button"
                      onClick={() => inspectEvidence(ev.evidence_id)}
                      className="text-xs font-medium text-[#1D4ED8] hover:underline"
                    >
                      Inspect
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {/* Submitted Attachments & Artifact SHA-256 Hashes */}
        <div className="grid grid-cols-1 gap-4 border-t border-[#E2E8F0] pt-4 lg:grid-cols-2">
          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wide text-[#64748B]">
              Run Attachments ({run.attachments.length})
            </h3>
            <RunAttachmentsList
              attachments={run.attachments}
              onPreview={setPreviewAttachment}
            />
          </div>

          <div>
            <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-[#64748B]">
              <Hash className="h-3.5 w-3.5" aria-hidden="true" />
              Artifact SHA-256 Fingerprints ({artifactEntries.length})
            </h3>
            {artifactEntries.length > 0 ? (
              <ul className="mt-2 space-y-1.5 text-xs">
                {artifactEntries.map(([name, sha]) => (
                  <li key={name} className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2">
                    <p className="font-mono-code font-medium text-[#0F2942]">{name}</p>
                    <p className="font-mono-code mt-0.5 break-all text-[10px] text-[#64748B]">
                      {sha}
                    </p>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-2 text-xs text-[#64748B]">No hashed file artifacts recorded.</p>
            )}
          </div>
        </div>
      </section>

      <AttachmentPreviewModal
        attachment={previewAttachment}
        onClose={() => setPreviewAttachment(null)}
      />
    </div>
  );
}
