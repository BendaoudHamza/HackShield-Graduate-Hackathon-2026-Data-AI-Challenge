/**
 * Strict TypeScript contracts mirroring VeriClaim FastAPI Pydantic v2 models
 * (src/vericlaim/api/models.py & src/vericlaim/decision/models.py).
 */

export type RunStatus = "pending" | "running" | "completed" | "failed";
export type LLMExecutionMode = "deterministic" | "live";
export type EarlyExitMode = "disabled" | "shadow" | "enabled";
export type RunSourceKind = "synthetic_fixture" | "sample_fixture" | "submitted";

export type CoverageDecision = "covered" | "not_covered" | "undetermined";
export type DeterminacyStatus = "determinate" | "indeterminate";
export type FraudRiskBand = "low" | "medium" | "high" | "unknown";
export type FraudAssessmentLevel = "basic" | "full";
export type DecisionRoute = "automatic" | "human_review" | "fraud_review";
export type EvidenceAnalysisStatus =
  | "analyzed"
  | "partial"
  | "failed"
  | "not_analyzed_early_exit";

export type PolicyResolutionStatus = "resolved" | "not_found" | "ambiguous_version";
export type PolicyValidityStatus = "in_force" | "not_in_force" | "unknown";

export interface APIErrorResponse {
  error_code: string;
  message: string;
  source_ref: string | null;
  details: Record<string, unknown>;
}

export interface RunExecutionOptions {
  llm_mode?: LLMExecutionMode;
  early_exit_mode?: EarlyExitMode;
  shadow_evidence_agent?: boolean;
  max_tool_rounds?: number;
}

export interface RunExecutionMetadata {
  llm_mode: LLMExecutionMode;
  llm_model: string | null;
  early_exit_mode: EarlyExitMode;
  shadow_evidence_agent: boolean;
  source_kind: RunSourceKind;
}

export interface ClaimSummary {
  claim_id: string;
  policy_id: string;
  incident_date: string;
  incident_type: string | null;
  location: string | null;
  description: string;
  declared_amount_eur: number;
  declared_at: string | null;
  reported_by: string | null;
  attachment_count: number;
}

export interface AttachmentPublicMetadata {
  attachment_id: string;
  display_name: string;
  attachment_type: "image" | "pdf" | "audio" | "document" | "unknown";
  extension: string;
  size_bytes: number | null;
  exists: boolean;
  preview_url: string | null;
  preview_content_type: string | null;
}

export interface FinalDecisionPayload {
  claim_id: string;
  coverage_decision: CoverageDecision;
  coverage_determinacy: DeterminacyStatus;
  fraud_risk: FraudRiskBand;
  fraud_assessment_level: FraudAssessmentLevel | null;
  evidence_analysis_status: EvidenceAnalysisStatus;
  final_route: DecisionRoute;
  eligible_amount_eur: number | null;
  deductible_eur: number | null;
  policy_id: string | null;
  policy_source_revision: string | null;
  policy_catalogue_revision: string | null;
  policy_resolution_status: PolicyResolutionStatus | null;
  policy_validity_status: PolicyValidityStatus | null;
  coverage_clause_ids: string[];
  fraud_clause_ids: string[];
  all_clause_ids: string[];
  evidence_ids: string[];
  fraud_signals: string[];
  coherence_passed: boolean;
  reason_codes: string[];
  limitations: string[];
  recommended_action: string;
  explanation: string;
}

export interface EarlyExitEvaluationSummary {
  early_exit_eligible: boolean;
  failed_guard_ids: string[];
  summary: string;
}

export interface ShadowDiagnosticSummary {
  claim_id: string;
  enabled: boolean;
  executed: boolean;
  status: "disabled" | "skipped_early_exit" | "succeeded" | "failed";
  error_type: string | null;
  error_message: string | null;
}

export interface ClaimPipelineResultPayload {
  claim_id: string;
  early_exit_mode: EarlyExitMode;
  early_exit_used: boolean;
  decision_basis: "validated_full_analysis" | "preliminary_early_exit";
  final_decision: FinalDecisionPayload;
  early_exit_evaluation: EarlyExitEvaluationSummary | null;
  shadow_evidence_diagnostic: ShadowDiagnosticSummary | null;
}

export interface ClaimRunRecord {
  run_id: string;
  created_at: string;
  updated_at: string;
  status: RunStatus;
  claim_id: string;
  claim_summary: ClaimSummary;
  execution_metadata: RunExecutionMetadata;
  attachments: AttachmentPublicMetadata[];
  result: ClaimPipelineResultPayload | null;
  error: APIErrorResponse | null;
}

export interface RunListResponse {
  runs: ClaimRunRecord[];
  total: number;
  limit: number;
  offset: number;
}

export interface DashboardSummaryResponse {
  total_runs: number;
  status_counts: Record<string, number>;
  coverage_counts: Record<string, number>;
  fraud_risk_counts: Record<string, number>;
  route_counts: Record<string, number>;
  human_review_count: number;
  early_exit_used_count: number;
}

export interface SystemStatusResponse {
  api_version: string;
  live_llm_available: boolean;
  configured_model: string | null;
  configured_base_url: string | null;
  available_llm_modes: LLMExecutionMode[];
  default_llm_mode: "deterministic";
  available_early_exit_modes: EarlyExitMode[];
  default_early_exit_mode: "shadow";
  shadow_evidence_agent_available: boolean;
  default_shadow_evidence_agent: boolean;
  persistence_mode: "in_memory_ephemeral";
  max_upload_bytes: number;
  allowed_upload_extensions: string[];
}

export interface DeclaredCoveragePayload {
  raw_name: string;
  canonical_name: string;
  normalized_from_alias: boolean;
  has_grounded_contractual_rule: boolean;
  rule_gap_note: string | null;
}

export interface PolicyCatalogItemResponse {
  policy_id: string;
  product: string | null;
  source_policy_version: string | null;
  effective_from: string | null;
  effective_to: string | null;
  declared_coverages: DeclaredCoveragePayload[];
  deductible_eur: number;
  source_ref: string;
}

export interface PolicyListResponse {
  catalogue_revision: string;
  policy_source_ref: string;
  contract_source_ref: string;
  available_clause_ids: string[];
  policies: PolicyCatalogItemResponse[];
}

export interface FixtureClaimSummary {
  claim_id: string;
  fixture_kind: "synthetic_dataset" | "sample_claim";
  policy_id: string;
  incident_date: string;
  incident_type: string | null;
  location: string | null;
  description: string;
  declared_amount_eur: number;
  attachment_names: string[];
}

export interface FixtureListResponse {
  fixtures: FixtureClaimSummary[];
  total: number;
}
