/**
 * Types centralisés du frontend VeriClaim.
 * Toutes les structures correspondent aux contrats de l'API backend (FastAPI).
 */

// ------------------------------------------------------------------ auth
export interface User {
  username: string;
  role: 'admin' | 'adjuster' | string;
  display_name: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  user: User;
}

// ------------------------------------------------------------- dossiers
export type ClaimStatus =
  | 'received'
  | 'processing'
  | 'decided'
  | 'failed'
  | 'needs_human_review'
  | 'closed';

export type ClaimDecision = 'COVERED' | 'NOT_COVERED' | 'HUMAN_REVIEW';

export type ClaimRoute = 'automatic' | 'human_review' | 'fraud_review';

export interface ClaimOut {
  claim_id: string;
  policy_id: string;
  status: ClaimStatus | string;
  decision: ClaimDecision | string | null;
  route: ClaimRoute | string | null;
  fraud_score: number | null;
  confidence: number | null;
  error_state: string | null;
  processing_ms: number | null;
  created_at: string;
  updated_at: string;
  review_decision?: string | null;
  reviewed_by?: string | null;
  nb_documents?: number;
}

export interface ClaimListResponse {
  total: number;
  page: number;
  page_size: number;
  items: ClaimOut[];
}

export interface ClaimListQuery {
  status?: string;
  decision?: string;
  q?: string;
  page?: number;
  page_size?: number;
}

// ---------------------------------------------------------------- détail
export interface FraudFactor {
  feature: string;
  label: string;
  /** Contribution signée approximative, en points de score 0-100 */
  impact: number;
  direction: 'up' | 'down' | string;
  detail: string;
}

export interface DecisionOut {
  decision: ClaimDecision | string;
  route: ClaimRoute | string | null;
  justification: string;
  citations: string[];
  fraud_score_100: number | null;
  confidence: number | null;
  missing_info: string[];
  anomalies: string[];
  fraud_signals: string[];
  fraud_factors: FraudFactor[];
  letter: string;
  engine: string;
  created_at: string;
}

export interface ClaimDocument {
  doc_id: string;
  filename: string;
  doc_type: string;
  status: string;
  size_bytes: number;
  analysis: Record<string, unknown>;
  ocr_text: string | null;
}

/** Sous-objet d'analyse produit par l'agent image */
export interface ImageAnalysis {
  method?: string;
  width?: number;
  height?: number;
  damage_detected?: boolean;
  analysis_path?: string;
  zone_label?: string | null;
  /** [x, y, w, h] en pixels */
  bbox?: number[] | null;
  damage_extent_ratio?: number;
  severity?: string;
  severity_basis?: string;
  confidence?: number;
  damage_type?: string;
  damage_type_confidence?: number;
  severity_confidence?: number;
  limitation?: string;
  image_quality?: string;
  [key: string]: unknown;
}

export interface EvidenceItem {
  evidence_id: string;
  source_type: string;
  source_ref: string;
  claim: string;
  confidence: number;
  attributes: Record<string, unknown>;
}

export interface ReviewInfo {
  decision: string | null;
  comment: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
}

export interface AuditEvent {
  ts: string;
  claim_id?: string | null;
  actor: string;
  event: string;
  level: string;
  payload: Record<string, unknown> | null;
}

export interface ClaimDetail {
  claim: ClaimOut;
  form: Record<string, unknown> & {
    claim_id?: string;
    incident?: Record<string, unknown>;
    policy?: Record<string, unknown>;
  };
  documents: ClaimDocument[];
  evidences: EvidenceItem[];
  decision: DecisionOut | null;
  review: ReviewInfo | null;
  audit: AuditEvent[];
}

export interface AuditListResponse {
  total: number;
  items: AuditEvent[];
}

export interface AuditQuery {
  claim_id?: string;
  level?: string;
  limit?: number;
}

// ------------------------------------------------------- résultat pipeline
export interface FraudDetail {
  score_100?: number;
  rule_score?: number;
  ml_probability?: number | null;
  rules?: Array<Record<string, unknown>>;
  factors?: FraudFactor[];
  [key: string]: unknown;
}

export interface ClauseMatch {
  clause_id?: string;
  title?: string;
  matched?: boolean;
  reason?: string;
  [key: string]: unknown;
}

export interface DamageFinding {
  filename?: string;
  doc_id?: string;
  damage_detected?: boolean;
  severity?: string;
  zone_label?: string | null;
  bbox?: number[] | null;
  analysis_path?: string;
  confidence?: number;
  [key: string]: unknown;
}

export interface ProcessResult {
  decision?: Record<string, unknown> & { eligible_amount_eur?: number | null };
  evidence_store?: {
    claim_id?: string;
    domain?: string;
    evidences?: EvidenceItem[];
    fraud?: Record<string, unknown>;
    consistency?: Record<string, unknown>;
    [key: string]: unknown;
  };
  clause_matches?: ClauseMatch[];
  damage_findings?: DamageFinding[];
  fraud_detail?: FraudDetail;
  consistency?: Record<string, unknown>;
  timings?: Record<string, number>;
  total_ms?: number;
  policy?: Record<string, unknown>;
  documents?: Array<Record<string, unknown>>;
}

export interface CreateClaimResponse {
  claim: ClaimOut;
  result: ProcessResult;
}

// ------------------------------------------------------------- revue
export interface ReviewQueueResponse {
  total: number;
  items: ClaimOut[];
}

export type ReviewAction = 'approve_covered' | 'reject_not_covered' | 'request_info';

// ------------------------------------------------------------- stats
export interface Stats {
  total_claims: number;
  by_status: Record<string, number>;
  by_decision: Record<string, number>;
  avg_fraud_score: number;
  high_risk_claims: number;
  human_review_rate: number;
  avg_processing_ms: number;
  p95_processing_ms: number;
  citation_validity_rate: number;
  automated_rate: number;
}

// ------------------------------------------------------------- santé
export interface HealthResponse {
  status: string;
  app: string;
  version: string;
  models: { fraud: boolean; damage: boolean };
}

// ------------------------------------------------------------- clauses
export interface Clause {
  clause_id: string;
  title: string;
  text: string;
}

export interface ClausesResponse {
  total: number;
  items: Clause[];
}

// ---------------------------------------------------------- évaluation
export interface EvaluationExpected {
  coverage_decision?: string;
  route?: string;
  fraud_risk?: string;
  required_citations?: string[];
}

export interface EvaluationObserved {
  decision?: string;
  route?: string;
  fraud_score?: number;
  fraud_risk_bucket?: string;
  citations?: string[];
  confidence?: number;
  eligible_amount_eur?: number | null;
  consistency?: string;
}

export interface EvaluationChecks {
  decision?: boolean;
  route?: boolean;
  fraud_risk?: boolean;
  required_citations?: boolean;
  citations_valid?: boolean;
  schema_official?: boolean;
  [key: string]: boolean | undefined;
}

export interface EvaluationCase {
  claim_id: string;
  scenario?: string;
  source?: string;
  expected?: EvaluationExpected;
  observed?: EvaluationObserved;
  checks?: EvaluationChecks;
  pass?: boolean;
  latency_ms?: number;
}

export interface EvaluationSummary {
  n_cases?: number;
  n_pass?: number;
  decision_accuracy?: number;
  routing_accuracy?: number;
  fraud_risk_accuracy?: number;
  required_citations_rate?: number;
  citation_validity_rate?: number;
  schema_conformity_rate?: number;
  human_review_rate?: number;
  avg_latency_ms?: number;
  p95_latency_ms?: number;
  [key: string]: number | undefined;
}

export interface FraudModelMetrics {
  model?: string;
  threshold?: number;
  accuracy?: number;
  precision_fraud?: number;
  recall_fraud?: number;
  f1_fraud?: number;
  /** [[TN, FP], [FN, TP]] */
  confusion_matrix?: number[][];
  dataset?: string;
  note?: string;
}

export interface EvaluationResult {
  available: boolean;
  hint?: string;
  id?: number;
  label?: string;
  run_at?: string;
  summary?: EvaluationSummary;
  cases?: EvaluationCase[];
  fraud_model_test_metrics?: FraudModelMetrics;
}
