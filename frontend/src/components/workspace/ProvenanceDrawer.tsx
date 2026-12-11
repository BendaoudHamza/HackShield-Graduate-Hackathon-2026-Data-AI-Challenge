import {
  AlertTriangle,
  BookOpen,
  Download,
  Eye,
  FileSearch,
  Hash,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { apiClient } from "../../api/client";
import type { AttachmentPublicMetadata, ClaimRunRecord } from "../../api/types";
import {
  AttachmentPreviewModal,
  getSafePreviewKind,
} from "./AttachmentPreviewModal";
import type { ProvenanceSelection } from "./ProvenanceContext";

interface ProvenanceDrawerProps {
  selection: ProvenanceSelection | null;
  run: ClaimRunRecord;
  onClose: () => void;
}

export function ProvenanceDrawer({ selection, run, onClose }: ProvenanceDrawerProps) {
  const closeButtonRef = useRef<HTMLButtonElement | null>(null);
  const [previewAttachment, setPreviewAttachment] =
    useState<AttachmentPublicMetadata | null>(null);

  useEffect(() => {
    if (!selection) {
      return;
    }
    const previousFocus = document.activeElement as HTMLElement | null;
    closeButtonRef.current?.focus();

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      window.removeEventListener("keydown", handleKeyDown);
      previousFocus?.focus?.();
    };
  }, [selection, onClose]);

  if (!selection) {
    return null;
  }

  const result = run.result;
  const evidenceRecord =
    selection.kind === "evidence" && result
      ? result.evidence_store.evidences.find((e) => e.evidence_id === selection.id) ?? null
      : null;

  const clauseRecord =
    selection.kind === "clause" && result
      ? result.policy_package.clauses[selection.id] ?? null
      : null;

  // Match an attachment preview ONLY when backend explicitly registered one for this run.
  const matchedAttachment =
    evidenceRecord && evidenceRecord.source_ref
      ? run.attachments.find(
          (att) =>
            att.preview_url !== null &&
            (evidenceRecord.source_ref === att.display_name ||
              evidenceRecord.source_ref?.startsWith(`${att.display_name}#`)),
        ) ?? null
      : null;

  // Match artifact hash ONLY when the evidence's source_ref maps to a recorded hash key.
  const matchedArtifactHash =
    evidenceRecord && evidenceRecord.source_ref && result
      ? Object.entries(result.artifact_hashes).find(([key]) => {
          const leaf = key.replace(/\\/g, "/").split("/").pop() ?? key;
          return (
            evidenceRecord.source_ref === key ||
            evidenceRecord.source_ref === leaf ||
            evidenceRecord.source_ref?.startsWith(`${leaf}#`)
          );
        }) ?? null
      : null;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end"
      role="dialog"
      aria-modal="true"
      aria-labelledby="provenance-drawer-title"
    >
      <div
        className="fixed inset-0 bg-slate-900/35"
        onClick={onClose}
        aria-hidden="true"
      />
      <aside className="relative z-10 flex h-full w-full flex-col border-l border-[#E2E8F0] bg-white shadow-xl sm:max-w-lg">
        <div className="flex items-start justify-between gap-3 border-b border-[#E2E8F0] bg-[#F8FAFC] px-5 py-4">
          <div className="min-w-0">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-[#64748B]">
              {selection.kind === "evidence" ? (
                <>
                  <FileSearch className="h-3.5 w-3.5 text-[#1D4ED8]" aria-hidden="true" />
                  <span>Evidence Provenance</span>
                </>
              ) : (
                <>
                  <BookOpen className="h-3.5 w-3.5 text-[#0F2942]" aria-hidden="true" />
                  <span>Contract Clause Source</span>
                </>
              )}
            </div>
            <h2
              id="provenance-drawer-title"
              className="font-mono-code mt-1 truncate text-base font-semibold text-[#0F2942]"
            >
              {selection.id}
            </h2>
          </div>
          <button
            ref={closeButtonRef}
            type="button"
            onClick={onClose}
            aria-label="Close provenance inspector"
            className="rounded-md border border-[#E2E8F0] bg-white p-1.5 text-[#475569] hover:bg-slate-50 hover:text-[#0F172A]"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto px-5 py-5 text-sm">
          {selection.kind === "evidence" ? (
            evidenceRecord ? (
              <>
                <dl className="divide-y divide-[#E2E8F0] rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 text-xs">
                  <div className="flex justify-between gap-3 py-2.5">
                    <dt className="text-[#64748B]">Evidence ID</dt>
                    <dd className="font-mono-code font-medium text-[#0F2942]">
                      {evidenceRecord.evidence_id}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-3 py-2.5">
                    <dt className="text-[#64748B]">Source type</dt>
                    <dd className="font-mono-code text-[#0F172A]">
                      {evidenceRecord.source_type}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-3 py-2.5">
                    <dt className="text-[#64748B]">Source reference</dt>
                    <dd className="font-mono-code text-right break-all text-[#0F172A]">
                      {evidenceRecord.source_ref ?? "Not recorded"}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-3 py-2.5">
                    <dt className="text-[#64748B]">Confidence</dt>
                    <dd className="vc-tabular font-mono-code text-[#0F172A]">
                      {evidenceRecord.confidence !== null
                        ? `${Math.round(evidenceRecord.confidence * 100)}% (${evidenceRecord.confidence.toFixed(2)})`
                        : "Not reported"}
                    </dd>
                  </div>
                </dl>

                <div>
                  <h3 className="text-xs font-semibold uppercase tracking-wide text-[#64748B]">
                    Recorded Fact / Claim
                  </h3>
                  <p className="mt-1.5 rounded-md border border-[#E2E8F0] bg-white p-3 text-sm leading-relaxed text-[#0F172A]">
                    {evidenceRecord.claim}
                  </p>
                </div>

                <div>
                  <h3 className="text-xs font-semibold uppercase tracking-wide text-[#64748B]">
                    Structured Attributes
                  </h3>
                  {Object.keys(evidenceRecord.attributes).length > 0 ? (
                    <pre className="font-mono-code mt-1.5 overflow-x-auto rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3 text-xs leading-relaxed text-[#0F172A]">
                      {JSON.stringify(evidenceRecord.attributes, null, 2)}
                    </pre>
                  ) : (
                    <p className="mt-1.5 text-xs text-[#64748B]">
                      No structured attributes recorded for this evidence item.
                    </p>
                  )}
                </div>

                {matchedArtifactHash ? (
                  <div>
                    <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-[#64748B]">
                      <Hash className="h-3.5 w-3.5" aria-hidden="true" />
                      Artifact SHA-256 Digest
                    </h3>
                    <p className="font-mono-code mt-1.5 break-all rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 text-[11px] text-[#0F172A]">
                      {matchedArtifactHash[1]}
                    </p>
                  </div>
                ) : null}

                <div>
                  <h3 className="text-xs font-semibold uppercase tracking-wide text-[#64748B]">
                    Original Attachment Preview
                  </h3>
                  {matchedAttachment && matchedAttachment.preview_url ? (
                    <div className="mt-1.5 space-y-2 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono-code truncate font-medium text-[#0F2942]">
                          {matchedAttachment.display_name}
                        </span>
                        <div className="flex shrink-0 items-center gap-2">
                          {getSafePreviewKind(matchedAttachment) !== "none" ? (
                            <button
                              type="button"
                              onClick={() => setPreviewAttachment(matchedAttachment)}
                              className="inline-flex items-center gap-1 rounded border border-[#CBD5E1] bg-white px-2 py-0.5 text-[11px] font-medium text-[#0F2942] hover:bg-slate-50"
                            >
                              <Eye className="h-3 w-3" aria-hidden="true" />
                              Preview
                            </button>
                          ) : null}
                          <a
                            href={apiClient.resolveAttachmentUrl(matchedAttachment.preview_url)}
                            target="_blank"
                            rel="noopener noreferrer"
                            download={matchedAttachment.display_name}
                            className="inline-flex items-center gap-1 font-medium text-[#1D4ED8] hover:underline"
                          >
                            <Download className="h-3 w-3" aria-hidden="true" />
                            Download
                          </a>
                        </div>
                      </div>
                      {getSafePreviewKind(matchedAttachment) === "raster_image" ? (
                        <img
                          src={apiClient.resolveAttachmentUrl(matchedAttachment.preview_url)}
                          alt={matchedAttachment.display_name}
                          className="max-h-48 w-full rounded border border-[#E2E8F0] bg-white object-contain"
                        />
                      ) : matchedAttachment.extension.toLowerCase() === ".svg" ? (
                        <p className="text-[11px] text-[#64748B]">
                          Uploaded SVG files are served as plain text download only (inline SVG
                          execution blocked).
                        </p>
                      ) : null}
                    </div>
                  ) : (
                    <p className="mt-1.5 rounded-md border border-dashed border-[#CBD5E1] bg-slate-50 px-3 py-2.5 text-xs text-[#64748B]">
                      Direct file preview unavailable for this evidence record. Structured
                      EvidenceStore data above is the authoritative source used by downstream
                      validation and decision stages.
                    </p>
                  )}
                </div>
              </>
            ) : (
              <div className="rounded-md border border-amber-200 bg-amber-50 p-4 text-amber-950">
                <div className="flex items-start gap-2.5">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" aria-hidden="true" />
                  <div>
                    <p className="text-sm font-semibold">
                      Referenced item not found in this result
                    </p>
                    <p className="mt-1 text-xs text-amber-900">
                      Evidence identifier{" "}
                      <code className="font-mono-code font-semibold">{selection.id}</code>{" "}
                      does not exist in this run&apos;s EvidenceStore. No substitute record
                      is displayed.
                    </p>
                  </div>
                </div>
              </div>
            )
          ) : clauseRecord ? (
            <>
              <dl className="divide-y divide-[#E2E8F0] rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 text-xs">
                <div className="flex justify-between gap-3 py-2.5">
                  <dt className="text-[#64748B]">Clause ID</dt>
                  <dd className="font-mono-code font-medium text-[#0F2942]">
                    {clauseRecord.clause_id}
                  </dd>
                </div>
                <div className="flex justify-between gap-3 py-2.5">
                  <dt className="text-[#64748B]">Title</dt>
                  <dd className="text-right font-medium text-[#0F172A]">
                    {clauseRecord.title ?? "Untitled"}
                  </dd>
                </div>
                <div className="flex justify-between gap-3 py-2.5">
                  <dt className="text-[#64748B]">Source reference</dt>
                  <dd className="font-mono-code text-right text-[#0F172A]">
                    {clauseRecord.source_ref}
                  </dd>
                </div>
                {result ? (
                  <div className="flex justify-between gap-3 py-2.5">
                    <dt className="text-[#64748B]">Policy revision</dt>
                    <dd className="font-mono-code text-right text-[#0F172A]">
                      {result.policy_package.source_revision_id}
                    </dd>
                  </div>
                ) : null}
              </dl>

              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wide text-[#64748B]">
                  Verbatim Contractual Text
                </h3>
                <blockquote className="mt-1.5 whitespace-pre-wrap rounded-md border border-[#E2E8F0] bg-white p-3.5 text-sm leading-relaxed text-[#0F172A]">
                  {clauseRecord.text}
                </blockquote>
              </div>

              <div>
                <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-[#64748B]">
                  <Hash className="h-3.5 w-3.5" aria-hidden="true" />
                  Clause Text SHA-256
                </h3>
                <p className="font-mono-code mt-1.5 break-all rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 text-[11px] text-[#0F172A]">
                  {clauseRecord.sha256}
                </p>
              </div>
            </>
          ) : (
            <div className="rounded-md border border-amber-200 bg-amber-50 p-4 text-amber-950">
              <div className="flex items-start gap-2.5">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" aria-hidden="true" />
                <div>
                  <p className="text-sm font-semibold">
                    Referenced item not found in this result
                  </p>
                  <p className="mt-1 text-xs text-amber-900">
                    Policy clause{" "}
                    <code className="font-mono-code font-semibold">{selection.id}</code> was
                    not resolved in this run&apos;s PolicyPackage. No contractual text is
                    fabricated.
                  </p>
                </div>
              </div>
            </div>
          )}
        </div>
      </aside>
      <AttachmentPreviewModal
        attachment={previewAttachment}
        onClose={() => setPreviewAttachment(null)}
      />
    </div>
  );
}
