// Claim report helpers: flatten evidence and audit events into printable rows.
// Pure and unit-tested.
import { SOURCE_LABELS, SOURCE_ORDER, describeLocator, formatValue, parseSourceRef, readObservation } from "./evidence";
import type { AuditEvent, Evidence } from "./types";

export interface EvidenceRow {
  id: string;
  source: string;
  field: string;
  value: string;
  confidence: string;
  location: string;
  method: string;
  statement: string;
}

const MAX_VALUE = 160;

export function evidenceRows(evidences: Evidence[]): EvidenceRow[] {
  const rank = (e: Evidence) => SOURCE_ORDER.indexOf(e.source_type);
  return [...evidences]
    .sort((a, b) => rank(a) - rank(b) || a.evidence_id.localeCompare(b.evidence_id))
    .map((e) => {
      const obs = readObservation(e);
      const ref = parseSourceRef(e.source_ref);
      const value = formatValue(obs.value);
      return {
        id: e.evidence_id,
        source: SOURCE_LABELS[e.source_type] ?? e.source_type,
        field: obs.field ? obs.field.replace(/_/g, " ") : "—",
        value: value.length > MAX_VALUE ? `${value.slice(0, MAX_VALUE)}…` : value,
        confidence: `${Math.round(e.confidence * 100)}%`,
        location: ref ? [ref.file, describeLocator(ref.locator)].filter(Boolean).join(" · ") : "—",
        method: obs.method ?? "—",
        statement: e.claim,
      };
    });
}

const AUDIT_LABELS: Record<string, string> = {
  review: "Reviewer action",
  review_rejected: "Reviewer action rejected",
  new_evidence: "Evidence added",
  chat: "Investigator question",
  letter_rendered: "Customer letter rendered",
  pipeline: "Processing event",
  decision_published: "Automated decision published",
};

export function auditLabel(kind: string): string {
  return AUDIT_LABELS[kind] ?? kind.replace(/_/g, " ");
}

// One short line per event, from fields that are safe to print (no chat text:
// the backend already omits other investigators' questions).
export function auditSummary(e: AuditEvent): string {
  const d = e.detail ?? {};
  const parts: string[] = [];
  if (typeof d.action === "string") parts.push(d.action.replace(/_/g, " "));
  if (typeof d.reason === "string") parts.push(d.reason.replace(/_/g, " "));
  if (typeof d.language === "string") parts.push(d.language);
  if (typeof d.mode === "string") parts.push(d.mode);
  if (Array.isArray(d.assets)) parts.push(`${d.assets.length} file${d.assets.length === 1 ? "" : "s"}`);
  if (Array.isArray(d.citations)) parts.push(`${d.citations.length} citations`);
  if (typeof d.validation === "string") parts.push(d.validation.replace(/_/g, " "));
  return parts.join(" · ") || "—";
}

export function formatUtc(at: string | null | undefined): string {
  if (!at) return "—";
  const d = new Date(at);
  return Number.isNaN(d.getTime()) ? at : `${d.toISOString().slice(0, 16).replace("T", " ")} UTC`;
}
