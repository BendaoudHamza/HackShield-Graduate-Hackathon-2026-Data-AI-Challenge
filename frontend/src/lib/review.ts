// Pure helpers for the Phase 5 decision and review workflow (docs/PHASE5.md).
// No I/O here, so the rules can be unit tested.
import {
  REQUESTABLE_FIELDS,
  type Decision,
  type DecisionVersion,
  type Disposition,
  type FraudSignalDetail,
  type RequestableField,
  type ReviewAction,
} from "./types";

export const ACTIONS: { value: ReviewAction; label: string; hint: string }[] = [
  { value: "approve", label: "Approve", hint: "Needs verified coverage, an eligible amount, claim evidence and a policy clause." },
  { value: "decline", label: "Decline", hint: "Needs claim evidence and a policy clause other than the fraud-review clause." },
  { value: "request_evidence", label: "Request evidence", hint: "Name the documents the customer must provide." },
  { value: "escalate", label: "Escalate", hint: "Hand the claim to a second investigator." },
];

export const DISPOSITION_LABELS: Record<Disposition, string> = {
  covered: "Covered",
  not_covered: "Not covered",
  missing: "Evidence requested",
  investigation: "Under investigation",
  undetermined: "Undetermined",
};

export const ROUTE_LABELS: Record<Decision["route"], string> = {
  automatic: "Automatic",
  human_review: "Human review",
  fraud_review: "Fraud review",
};

export const FIELD_LABELS: Record<RequestableField, string> = {
  policy_id: "Policy number",
  applicable_policy: "Applicable policy",
  incident_description: "Incident description",
  incident_type: "Incident type",
  incident_date: "Incident date",
  vehicle_damage: "Vehicle damage photos",
  repair_amount_eur: "Repair estimate",
  policy_clause: "Policy clause",
};

// Mirrors backend/claimshield/investigation/language.py category(): the effective
// customer disposition of a decision version. Used for mock mode only; live mode
// reads the disposition the backend computed.
export function dispositionOf(action: DecisionVersion["action"], decision: Decision): Disposition {
  if (action === "approve") return "covered";
  if (action === "decline") return "not_covered";
  if (action === "request_evidence") return "missing";
  if (action === "escalate") return "investigation";
  if (decision.decision !== "undetermined") return decision.decision;
  return decision.missing_documents.length > 0 && decision.route !== "fraud_review" ? "missing" : "investigation";
}

export interface ReviewInput {
  expected_version: number;
  action: ReviewAction;
  justification: string;
  citations: string[];
  requested_fields: RequestableField[];
}

const MAX_TEXT = 1500;
const MAX_CITATIONS = 200;

// Shape checks that the backend also enforces. Evidence-based rules (clauses,
// verified coverage) are left to the backend, which reports them as 422 reasons.
export function parseReview(form: {
  expected_version: unknown;
  action: unknown;
  justification: unknown;
  citations: unknown[];
  requested_fields: unknown[];
}): { ok: true; value: ReviewInput } | { ok: false; error: string } {
  const version = Number(form.expected_version);
  if (!Number.isInteger(version) || version < 1) return { ok: false, error: "invalid_version" };
  const action = ACTIONS.find((a) => a.value === form.action)?.value;
  if (!action) return { ok: false, error: "invalid_action" };
  const justification = typeof form.justification === "string" ? form.justification.trim() : "";
  if (!justification || justification.length > MAX_TEXT) return { ok: false, error: "justification_required" };
  const citations = [...new Set(form.citations.filter((c): c is string => typeof c === "string" && c.length > 0))];
  if (citations.length === 0 || citations.length > MAX_CITATIONS) return { ok: false, error: "citations_required" };
  const requested = [
    ...new Set(
      form.requested_fields.filter((f): f is RequestableField =>
        (REQUESTABLE_FIELDS as readonly unknown[]).includes(f),
      ),
    ),
  ];
  if (action === "request_evidence" && requested.length === 0) return { ok: false, error: "requested_fields_required" };
  return {
    ok: true,
    value: {
      expected_version: version,
      action,
      justification,
      citations,
      requested_fields: action === "request_evidence" ? requested : [],
    },
  };
}

// Messages for the reasons the review endpoint and this UI can return.
export const REVIEW_ERRORS: Record<string, string> = {
  invalid_version: "The displayed version is invalid. Reload the claim.",
  invalid_action: "Choose an action.",
  justification_required: "Write a justification (up to 1,500 characters).",
  citations_required: "Cite at least one evidence item.",
  requested_fields_required: "Select at least one document to request.",
  unexpected_requested_fields: "Requested documents apply only to an evidence request.",
  citation_invalid: "A cited evidence ID does not belong to this decision version.",
  contract_and_claim_support_required:
    "Approve and decline need at least one claim evidence item and one policy clause other than the fraud-review clause.",
  verified_coverage_and_financials_required:
    "Approval needs verified coverage and a calculated eligible amount.",
  decision_version_conflict:
    "Another reviewer or a processing run changed this claim. The latest version is now shown; check it before resubmitting.",
  processing_in_progress: "The claim is being reprocessed. Wait for processing to finish, then review it.",
  claim_missing: "This claim no longer exists.",
  reviewer_permission_required: "Your credential cannot submit reviews for this claim.",
  investigator_authentication_required: "The frontend server has no valid investigator credential.",
  investigator_access_unconfigured: "The backend has no investigator grants configured.",
  claim_unavailable: "This claim is outside your access scope.",
  schema_invalid: "The backend rejected the review format.",
  read_only: "Mock mode is read-only. Connect a backend to submit reviews.",
  unavailable: "The backend is unavailable. Try again later.",
};

export function reviewError(reason: string): string {
  return REVIEW_ERRORS[reason] ?? `The review was rejected (${reason}).`;
}

export function formatEur(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  const n = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(n)) return String(value);
  return new Intl.NumberFormat("en-IE", { style: "currency", currency: "EUR" }).format(n);
}

// Decision snapshots cite risk indicators by ID only. Describe each one from the
// risk report when it is available; an ID the report does not list stays visible.
export function describeSignals(ids: string[], details: FraudSignalDetail[] | undefined): string[] {
  const byId = new Map((details ?? []).map((s) => [s.signal_id, s]));
  return ids.map((id) => {
    const s = byId.get(id);
    return s ? `${s.description} (${s.type.replaceAll("_", " ")}, ${s.severity})` : id;
  });
}
