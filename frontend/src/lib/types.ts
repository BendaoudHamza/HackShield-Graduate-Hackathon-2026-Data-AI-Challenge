export type SourceType = "form" | "image" | "pdf" | "audio" | "contract";
export type ConsistencyStatus = "consistent" | "ambiguous" | "inconsistent";
export type CoverageDecision = "covered" | "not_covered" | "undetermined";
export type RouteDecision = "automatic" | "human_review" | "fraud_review";
export type FraudRiskLevel = "low" | "unknown" | "high";

export interface EvidenceItem {
  evidence_id: string;
  source_type: SourceType;
  source_ref?: string | null;
  claim: string;
  confidence: number;
  attributes: Record<string, unknown>;
}

export interface FraudAssessment {
  score: number;
  signals: string[];
}

export interface ConsistencyAssessment {
  status: ConsistencyStatus;
  issues: string[];
}

export interface EvidenceStore {
  claim_id: string;
  domain: "auto";
  evidences: EvidenceItem[];
  fraud: FraudAssessment;
  consistency: ConsistencyAssessment;
}

export interface PolicyClause {
  clause_id: string;
  title: string;
  text: string;
  score: number;
}

export interface CitationValidationResult {
  valid: boolean;
  missing_evidence_ids: string[];
  missing_clause_ids: string[];
  grounding_errors: string[];
}

export interface DecisionOutput {
  claim_id: string;
  decision: CoverageDecision;
  route: RouteDecision;
  fraud_score: number;
  fraud_risk: FraudRiskLevel;
  fraud_signals: string[];
  eligible_amount_eur: number | null;
  citations: string[];
  confidence: number;
  needs_human_review: boolean;
  explanation: string;
}

export interface StageTelemetry {
  stage: string;
  status: string;
  latency_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  cost_usd: number;
  used_llm: boolean;
  routed_via?: string | null;
  error_state?: string | null;
  detail?: string | null;
}

export interface PipelineResult {
  claim_id: string;
  decision: DecisionOutput;
  evidence_store: EvidenceStore | null;
  retrieved_clauses: PolicyClause[];
  error_states: string[];
  error_details: string[];
  citation_validation: CitationValidationResult | null;
  draft_letter: string;
  stage_telemetry: StageTelemetry[];
  total_latency_ms: number;
  total_cost_usd: number;
  schema_retries: number;
}

export interface HumanReviewRecord {
  claim_id: string;
  route: string;
  decision: string;
  fraud_score: number;
  fraud_risk: string;
  status: string;
  reviewer_decision?: string | null;
  reviewer_notes?: string | null;
  payload: PipelineResult;
}

export interface EvalCaseRow {
  suite: string;
  claim_id: string;
  is_core_benchmark?: boolean;
  expected_decision: string;
  actual_decision: string;
  decision_ok: boolean;
  expected_route: string;
  actual_route: string;
  route_ok: boolean;
  expected_fraud_risk: string;
  actual_fraud_risk: string;
  fraud_score: number;
  required_citations: string[];
  actual_citations: string[];
  citations_valid: boolean;
  error_states: string[];
  error_ok: boolean;
  pdf_extraction_method?: string | null;
  ocr_ok?: boolean;
  latency_ms: number;
  cost_usd: number;
}

export interface ThresholdSensitivityRow {
  threshold: number;
  tp: number;
  fp: number;
  fn: number;
  tn: number;
  precision: number;
  recall: number;
  f1: number;
  fraud_review_rate: number;
}

export interface FieldExtractionMetric {
  evaluated: number;
  tp: number;
  fp: number;
  fn: number;
  tn: number;
  exact_match_accuracy: number;
  precision: number;
  recall: number;
}

export interface RagBenchmarkReport {
  total_clauses: number;
  top_k: number;
  queries_evaluated: number;
  used_dense_embeddings: boolean;
  recall_at_4: number;
  precision_at_4: number;
  hit_rate_at_4: number;
  mrr: number;
}

export interface StageStats {
  runs: number;
  errors: number;
  error_rate: number;
  llm_calls: number;
  mean_latency_ms: number;
  p95_latency_ms: number;
  providers: string[];
}

export interface EvalReport {
  generated_at: string;
  mode: string;
  fraud_threshold_default?: number;
  summary: {
    total_cases: number;
    synthetic_dev_cases: number;
    held_out_and_perturbation_cases: number;
    decision_accuracy: number;
    route_accuracy: number;
    core_route_accuracy?: number;
    held_out_route_accuracy: number;
    human_review_rate: number;
    invalid_citation_rate: number;
    fraud_precision: number;
    fraud_recall: number;
    fraud_f1: number;
    mean_field_exact_accuracy?: number;
    ocr_scanned_pdf_pass_rate?: number;
    rag_25_clauses_recall_at_4?: number;
    rag_25_clauses_precision_at_4?: number;
    schema_retries: number;
    mean_latency_ms: number;
    p95_latency_ms: number;
    mean_cost_usd: number;
  };
  fraud_confusion_matrix: {
    tp: number;
    fp: number;
    fn: number;
    tn: number;
  };
  threshold_sensitivity?: ThresholdSensitivityRow[];
  field_extraction_metrics?: Record<string, FieldExtractionMetric>;
  rag_benchmark?: RagBenchmarkReport;
  stage_breakdown?: Record<string, StageStats>;
  known_limits?: string[];
  cases: EvalCaseRow[];
}

export interface HealthReady {
  status: string;
  schema_exists: boolean;
  contract_exists: boolean;
  online_llm_enabled: boolean;
  llm_api_base?: string | null;
  llm_model?: string;
  frontend_built: boolean;
}

export interface FreellmapiStatus {
  base_url: string;
  reachable: boolean;
  ready: boolean;
  ready_upstreams: number;
  reason?: string | null;
  ready_models: string[];
  vision_models: string[];
}

export interface FixtureAttachment {
  filename: string;
  declared_type: string;
  url: string;
}

export interface VehideEvalReport {
  status: "not_downloaded" | "completed";
  vehide_dir?: string;
  message?: string;
  annotation_file?: string;
  images_evaluated: number;
  quality_pass_rate?: number;
  damage_detection_recall?: number;
  zone_match_rate?: number;
  mean_latency_ms?: number;
  p95_latency_ms?: number;
  total_cost_usd?: number;
}
