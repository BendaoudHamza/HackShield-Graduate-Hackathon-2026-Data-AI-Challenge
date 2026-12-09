// Mirrors contracts/evidence-store.schema.json and docs/SHARED_INTERFACE_V1.md.
// Developer A owns the schema; update these types only after a shared contract change.

export type SourceType = "form" | "image" | "pdf" | "audio" | "contract";

export type JsonValue =
  | string
  | number
  | boolean
  | null
  | JsonValue[]
  | { [key: string]: JsonValue };

export interface Evidence {
  evidence_id: string;
  source_type: SourceType;
  source_ref?: string;
  claim: string;
  confidence: number;
  // v1 observations carry field, value and extraction_method. Legacy records
  // (such as the organizer's sample store) may carry arbitrary keys only.
  attributes?: { [key: string]: JsonValue };
}

export interface FraudSignalDetail {
  signal_id: string;
  type: string;
  severity: "low" | "medium" | "high";
  score_contribution: number;
  description: string;
  evidence_ids: string[];
}

export interface EvidenceStore {
  schema_version?: number;
  claim_id: string;
  domain: "auto";
  evidences: Evidence[];
  fraud: {
    score: number;
    signals: string[];
    signal_details?: FraudSignalDetail[] | null;
  };
  consistency: {
    status: "consistent" | "ambiguous" | "inconsistent";
    issues: string[];
  };
}

// GET /api/v1/claims/{id}/fraud (docs/PHASE3.md). Developer A owns this shape.
export interface FraudIndicator extends FraudSignalDetail {
  group?: string;
  recommended_action?: string;
  historical_evidence?: { claim_id: string; evidence_id: string }[];
}

export interface FraudAssessment {
  claim_id: string;
  score: number | null; // null = unassessed
  band?: "low" | "elevated" | "high" | null;
  assessment_status: string; // "assessed" | "partial" | ...
  signals: string[];
  signal_details: FraudIndicator[];
  rule_version?: string;
  thresholds?: { elevated: number; high: number };
  semantic_status?: string;
  historical_similarity_status?: string;
  duration_ms?: number;
}

// GET /api/v1/claims/{id}/graph: React Flow nodes and edges.
export type GraphNodeKind =
  | "claim"
  | "evidence"
  | "document"
  | "vehicle_identifier"
  | "fraud_indicator"
  | "historical_claim"
  | "policy_clause";

export interface GraphNode {
  id: string;
  type?: string;
  position: { x: number; y: number };
  data: { kind: GraphNodeKind | string; label: string; [key: string]: JsonValue | undefined };
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  label?: string;
  data: { kind: string; basis: string };
}

export interface InvestigationGraph {
  claim_id: string;
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface ClaimSummary {
  claim_id: string;
  origin: "mock" | "live";
  label: string;
}

// Phase 4 automated recommendation (backend/claimshield/decisions.py). Developer A owns this shape.
export interface Decision {
  claim_id: string;
  decision: "covered" | "not_covered" | "undetermined";
  route: "automatic" | "human_review" | "fraud_review";
  fraud_score: number | null;
  fraud_signals: string[];
  confidence: number | null;
  evidence_completeness: number | null;
  needs_human_review: boolean;
  financials: {
    repair_amount_eur: number | null;
    deductible_eur: number | null;
    eligible_amount_eur: number | null;
  };
  citations: string[];
  applicable_clauses: string[];
  explanation: string;
  missing_documents: string[];
  recommended_actions: string[];
}

// Phase 5 review workflow (docs/PHASE5.md).
export type ReviewAction = "approve" | "decline" | "request_evidence" | "escalate";
export type Disposition = "covered" | "not_covered" | "missing" | "investigation" | "undetermined";

export const REQUESTABLE_FIELDS = [
  "policy_id",
  "applicable_policy",
  "incident_description",
  "incident_type",
  "incident_date",
  "vehicle_damage",
  "repair_amount_eur",
  "policy_clause",
] as const;
export type RequestableField = (typeof REQUESTABLE_FIELDS)[number];

// One decision version: "automated" for a processing run, otherwise a reviewer action.
export interface DecisionVersion {
  claim_id: string;
  version: number;
  evidence_version: number;
  job_id: string | null;
  actor: string | null;
  action: ReviewAction | "automated";
  at: string | null;
  detail: {
    justification?: string;
    citations?: string[];
    requested_fields?: RequestableField[];
    [key: string]: JsonValue | undefined;
  } | null;
}

// GET /api/v1/claims/{id}/review
export interface ReviewState extends DecisionVersion {
  disposition: Disposition;
  automated_recommendation: Decision;
  eligible_amount_eur: string | number | null;
}

// GET /api/v1/reviews/queue
export interface QueueItem {
  claim_id: string;
  version: number;
  priority: "high" | "normal";
  reason: string;
  action: ReviewAction | "automated";
}
