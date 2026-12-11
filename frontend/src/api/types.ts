/**
 * Strict TypeScript contracts mirroring VeriClaim FastAPI & Pydantic v2 models
 * (api/models.py, policy/models.py, coverage/models.py, fraud/models.py,
 *  decision/models.py, orchestration/basic_facts.py, schemas/agent_contracts.py,
 *  schemas/multimodal_contracts.py, orchestration/shadow_evaluation.py).
 */

export type RunStatus = "pending" | "running" | "completed" | "failed";
export type LLMExecutionMode = "deterministic" | "live";
export type EarlyExitMode = "disabled" | "shadow" | "enabled";
export type RunSourceKind = "synthetic_fixture" | "sample_fixture" | "submitted";

export type CoverageStage = "preliminary" | "final";
export type CoverageDecision = "covered" | "not_covered" | "undetermined";
export type DeterminacyStatus = "determinate" | "indeterminate";
export type FactBasis = "declared" | "validated";
export type TriBool = "TRUE" | "FALSE" | "UNKNOWN";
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

export type ProvenanceTier =
  | "declared_structured"
  | "document_parsed"
  | "model_inferred"
  | "validated";
export type FactEpistemicStatus = "established" | "uncertain" | "missing";

export type ManifestRequirementStatus = "present" | "missing" | "not_triggered";
export type RequirementStatus =
  | "present"
  | "missing"
  | "unusable"
  | "not_triggered"
  | "satisfied"
  | "satisfied_by_alternative";

export type ImageAnalysisStatus =
  | "analyzed"
  | "no_damage_detected"
  | "uncertain"
  | "unsupported"
  | "failed";

export type PDFExtractionStatus =
  | "extracted"
  | "partial"
  | "scanned_ocr_required"
  | "ocr_extracted"
  | "empty"
  | "unsupported"
  | "failed";

export type ReflectionDecision = "approved" | "corrected" | "rejected";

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

// ---------------------------------------------------------------------------
// BasicClaimFacts (Stage S1)
// ---------------------------------------------------------------------------

export interface ClaimFactPayload {
  fact_id: string;
  key: string;
  value: string | number | boolean | null;
  status: FactEpistemicStatus;
  provenance_tier: ProvenanceTier;
  evidence_id: string | null;
  source_ref: string | null;
  extraction_method: string;
  confidence: number | null;
  explanation: string | null;
}

export interface BasicClaimFactsPayload {
  claim_id: string;
  policy_id: ClaimFactPayload;
  incident_date: ClaimFactPayload;
  declared_incident_type: ClaimFactPayload;
  declared_incident_category: ClaimFactPayload;
  incident_description: ClaimFactPayload;
  declared_amount_eur: ClaimFactPayload;
  declared_at: ClaimFactPayload;
  declared_mechanical_failure: ClaimFactPayload;
  declared_collision_involvement: ClaimFactPayload;
  physical_cause_verified: ClaimFactPayload;
  cheap_source_conflict: boolean;
  cheap_source_conflict_reasons: string[];
}

// ---------------------------------------------------------------------------
// PolicyPackage (Stage S2A)
// ---------------------------------------------------------------------------

export interface ClauseSourcePayload {
  clause_id: string;
  title: string | null;
  text: string;
  source_ref: string;
  sha256: string;
}

export interface DeclaredCoveragePayload {
  raw_name: string;
  canonical_name: string;
  normalized_from_alias: boolean;
  has_grounded_contractual_rule: boolean;
  rule_gap_note: string | null;
}

export interface CoveragePartPayload {
  coverage_id: string;
  display_name: string;
  covered_incident_types: string[];
  requires_in_force_policy: boolean;
  requires_consistent_damage: boolean;
  clause_ids: string[];
  description: string;
}

export interface ExclusionRulePayload {
  exclusion_id: string;
  applies_to_coverages: string[];
  excluded_cause: string;
  requires_absence_of_insured_collision: boolean;
  clause_ids: string[];
  description: string;
}

export interface EndorsementRulePayload {
  endorsement_id: string;
  effect: "extend_coverage" | "override_exclusion" | "modify_deductible" | "add_condition";
  target_coverages: string[];
  overrides_exclusion_ids: string[];
  clause_ids: string[];
  description: string;
}

export interface DeductibleRulePayload {
  deductible_eur: number;
  applies_to_coverages: string[];
  applies_only_when_covered: boolean;
  requires_established_eligible_amount: boolean;
  clause_ids: string[];
  source_ref: string;
}

export interface PolicyEvidenceRequirementPayload {
  requirement_id: string;
  evidence_kind: string;
  description: string;
  triggered_by: string[];
  blocking_for: string[];
  mandatory: boolean;
  acceptable_alternatives: string[];
  missing_is_not_fraud: boolean;
  clause_ids: string[];
}

export interface PolicyProvenancePayload {
  catalogue_revision: string;
  source_revision_id: string;
  source_policy_version: string | null;
  policy_source_ref: string;
  policy_source_sha256: string | null;
  contract_source_ref: string;
  contract_source_sha256: string;
}

export interface PolicyPackagePayload {
  policy_id: string;
  incident_date: string;
  resolution_status: PolicyResolutionStatus;
  validity_status: PolicyValidityStatus;
  product: string | null;
  source_policy_version: string | null;
  source_revision_id: string;
  catalogue_revision: string;
  effective_from: string | null;
  effective_to: string | null;
  declared_coverages: DeclaredCoveragePayload[];
  coverage_parts: CoveragePartPayload[];
  exclusions: ExclusionRulePayload[];
  endorsements: EndorsementRulePayload[];
  deductible: DeductibleRulePayload | null;
  evidence_requirements: PolicyEvidenceRequirementPayload[];
  clauses: Record<string, ClauseSourcePayload>;
  provenance: PolicyProvenancePayload;
  resolution_notes: string[];
  candidate_revisions: string[];
}

// ---------------------------------------------------------------------------
// EvidenceStore, ManifestGate & Evidence Sufficiency
// ---------------------------------------------------------------------------

export interface EvidenceRecordPayload {
  evidence_id: string;
  source_type: string;
  source_ref: string | null;
  claim: string;
  confidence: number | null;
  attributes: Record<string, unknown>;
}

export interface EvidenceStorePayload {
  claim_id: string;
  domain: string;
  evidences: EvidenceRecordPayload[];
  fraud: { score: number; signals: string[] };
  consistency: { status: "consistent" | "ambiguous" | "inconsistent"; issues: string[] };
}

export interface ManifestRequirementResultPayload {
  requirement_id: string;
  evidence_kind: string;
  status: ManifestRequirementStatus;
  triggered: boolean;
  mandatory: boolean;
  blocking_for: string[];
  blocks_preliminary_path: boolean;
  present_attachment_refs: string[];
  present_evidence_ids: string[];
  matched_categories: string[];
  clause_ids: string[];
  reason: string;
}

export interface ManifestAssessmentPayload {
  claim_id: string;
  policy_id: string;
  requirements: ManifestRequirementResultPayload[];
  has_blocking_missing_requirement: boolean;
  submitted_attachment_count: number;
  existing_attachment_count: number;
  missing_referenced_attachments: string[];
  limitations: string[];
}

export interface EvaluatedRequirementPayload {
  requirement_id: string;
  evidence_kind: string;
  status: RequirementStatus;
  triggered: boolean;
  blocking_for: string[];
  blocks_decision: boolean;
  satisfied_by_alternative_kind: string | null;
  supporting_evidence_ids: string[];
  clause_ids: string[];
  reason: string;
}

// ---------------------------------------------------------------------------
// Multimodal, Generator, Reflection & Validation (Stage S4)
// ---------------------------------------------------------------------------

export interface BoundingBoxPayload {
  x_min: number;
  y_min: number;
  x_max: number;
  y_max: number;
  label: string;
  confidence: number;
}

export interface ImageAnalysisOutputPayload {
  source_ref: string;
  source_type: "image";
  detected_damage: boolean | null;
  damage_type: string | null;
  vehicle_zone: string;
  severity: string;
  confidence: number;
  bounding_boxes: BoundingBoxPayload[];
  status: ImageAnalysisStatus;
  is_synthetic_fixture: boolean;
  model_name: string;
  model_version: string;
  summary: string;
  warnings: string[];
  error_message: string | null;
  extraction_metadata: Record<string, unknown>;
}

export interface PDFExtractedFieldPayload {
  field_name: string;
  value: string | number | boolean;
  confidence: number;
  page_number: number | null;
  source_ref: string;
  raw_text: string | null;
}

export interface PDFTablePayload {
  page_number: number;
  headers: string[];
  rows: string[][];
  caption: string | null;
}

export interface PDFPageReferencePayload {
  page_number: number;
  section: string | null;
  source_ref: string;
}

export interface PDFAnalysisOutputPayload {
  source_ref: string;
  document_type: string;
  extracted_fields: PDFExtractedFieldPayload[];
  missing_fields: string[];
  tables: PDFTablePayload[];
  page_references: PDFPageReferencePayload[];
  is_scanned: boolean;
  ocr_applied: boolean;
  confidence: number;
  status: PDFExtractionStatus;
  warnings: string[];
  errors: string[];
  parser_name: string;
  parser_version: string;
  extraction_metadata: Record<string, unknown>;
}

export interface AgentExecutionMetricsPayload {
  llm_calls: number;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  latency_ms: number;
  http_429_count: number;
  rate_limit_retries: number;
  validation_retries: number;
  tool_calls_total: number;
  parallel_tool_calls: number;
  cache_hits: number;
  tool_execution_ms: number;
  context_chars: number;
}

export interface EvidenceRelevancePayload {
  evidence_id: string;
  status: "relevant" | "not_applicable" | "uncertain";
  reason: string;
  evidence_domain: string;
}

export interface ConsistencyFindingPayload {
  check: string;
  outcome: "consistent" | "ambiguous" | "inconsistent" | "skipped";
  message: string;
  evidence_ids: string[];
  excluded_evidence_ids: string[];
}

export interface GeneratorOutputPayload {
  claim_id: string;
  incident_category: string;
  relevance_assessments: EvidenceRelevancePayload[];
  consistency_findings: ConsistencyFindingPayload[];
  limitations: string[];
  metrics: AgentExecutionMetricsPayload | null;
}

export interface ReflectionCritiquePayload {
  critique_id: string | null;
  category: string;
  severity: "info" | "warning" | "error";
  message: string;
  affected_target_type: string | null;
  affected_target_key: string | null;
  why_incorrect: string | null;
  evidence_ids: string[];
}

export interface ReflectionCorrectionPayload {
  target_type: string;
  operation: "update" | "add" | "remove";
  target_key: string | null;
  field_name: string | null;
  original_value: unknown;
  corrected_value: unknown;
  reason: string;
  critique_ids: string[];
  supporting_evidence_ids: string[];
}

export interface ReflectionOutputPayload {
  claim_id: string;
  decision: ReflectionDecision;
  justification: string;
  critiques: ReflectionCritiquePayload[];
  corrections: ReflectionCorrectionPayload[];
  corrected_output: GeneratorOutputPayload | null;
  rejection_reason: string | null;
  confidence: number | null;
  requires_human_review: boolean;
  metrics: AgentExecutionMetricsPayload | null;
}

export interface ConsistencyAnalysisPayload {
  claim_id: string;
  incident_category: string;
  relevance: EvidenceRelevancePayload[];
  findings: ConsistencyFindingPayload[];
  evidence_store: EvidenceStorePayload;
  limitations: string[];
  tool_calls_used: string[];
  analysis_mode: string;
  metrics: AgentExecutionMetricsPayload | null;
}

export interface FinalAnalysisResultPayload {
  claim_id: string;
  analysis: ConsistencyAnalysisPayload;
  generator_output: GeneratorOutputPayload;
  reflection_output: ReflectionOutputPayload;
  reflection_decision: ReflectionDecision;
  requires_human_review: boolean;
  validation_passed: boolean;
  validation_errors: string[];
  total_metrics: AgentExecutionMetricsPayload;
}

// ---------------------------------------------------------------------------
// Coverage, Fraud, Early Exit & DecisionRouter (Stages S3, S5A, S5B, S6)
// ---------------------------------------------------------------------------

export interface RuleEvaluationTracePayload {
  rule_id: string;
  rule_type: string;
  clause_ids: string[];
  clause_source_refs: string[];
  predicates: Record<string, TriBool>;
  result: TriBool;
  status: string;
  supporting_evidence_ids: string[];
  explanation: string;
}

export interface BlockingUnknownPayload {
  predicate_name: string;
  reason: string;
  blocking_for: string[];
  clause_ids: string[];
  related_evidence_ids: string[];
  resolvable_by: string[];
}

export interface DeductibleComputationPayload {
  clause_ids: string[];
  deductible_eur: number;
  eligible_repair_amount_eur: number;
  deductible_applied_eur: number;
  payable_amount_eur: number;
  raw_net_eur: number;
  amount_below_or_equal_deductible: boolean;
  supporting_evidence_ids: string[];
  formula: string;
}

export interface CoverageAssessmentPayload {
  stage: CoverageStage;
  decision: CoverageDecision;
  determinacy: DeterminacyStatus;
  policy_id: string;
  policy_source_revision: string;
  policy_catalogue_revision: string;
  policy_resolution_status: PolicyResolutionStatus;
  policy_validity_status: PolicyValidityStatus;
  fact_basis: FactBasis;
  applicable_clause_ids: string[];
  supporting_evidence_ids: string[];
  rule_trace: RuleEvaluationTracePayload[];
  blocking_unknowns: BlockingUnknownPayload[];
  evaluated_requirements: EvaluatedRequirementPayload[];
  deductible: DeductibleComputationPayload | null;
  limitations: string[];
  reason_codes: string[];
  explanation: string;
}

export interface FraudSignalPayload {
  signal_id: string;
  rule_id: string;
  kind: string;
  severity: "info" | "medium" | "high";
  description: string;
  clause_ids: string[];
  evidence_ids: string[];
  source_refs: string[];
}

export interface FraudCheckRecordPayload {
  check_id: string;
  status:
    | "completed_clear"
    | "signal_raised"
    | "unavailable_optional"
    | "blocked_missing_evidence"
    | "not_applicable";
  mandatory: boolean;
  detail: string;
  evidence_ids: string[];
}

export interface ClaimFraudAssessmentPayload {
  claim_id: string;
  level: FraudAssessmentLevel;
  risk: FraudRiskBand;
  score: number | null;
  signals: FraudSignalPayload[];
  checks: FraudCheckRecordPayload[];
  applicable_clause_ids: string[];
  supporting_evidence_ids: string[];
  source_refs: string[];
  limitations: string[];
  unknown_reasons: string[];
  investigation_recommended: boolean;
  escalation_required: boolean;
  explanation: string;
}

export interface EarlyExitGuardResultPayload {
  guard_id: string;
  passed: boolean;
  reason: string;
  clause_ids: string[];
  evidence_ids: string[];
  fact_keys: string[];
}

export interface EarlyExitEvaluationPayload {
  early_exit_eligible: boolean;
  guards: EarlyExitGuardResultPayload[];
  failed_guard_ids: string[];
  summary: string;
}

export interface CoherenceCheckResultPayload {
  check_id: string;
  passed: boolean;
  severity: "info" | "warning" | "critical";
  message: string;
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
  coherence_checks: CoherenceCheckResultPayload[];
  coherence_passed: boolean;
  reason_codes: string[];
  limitations: string[];
  recommended_action: string;
  explanation: string;
}

export interface ShadowDiagnosticPayload {
  claim_id: string;
  enabled: boolean;
  executed: boolean;
  status: "disabled" | "skipped_early_exit" | "succeeded" | "failed";
  analysis: ConsistencyAnalysisPayload | null;
  error_type: string | null;
  error_message: string | null;
  llm_calls: number;
  tool_calls_total: number;
  tool_calls_used: string[];
  latency_ms: number;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  invalid_evidence_ids: string[];
}

export interface PathComparisonMetricsPayload {
  claim_id: string;
  shadow_status: "disabled" | "skipped_early_exit" | "succeeded" | "failed";
  active_incident_category: string;
  shadow_incident_category: string | null;
  incident_category_match: boolean | null;
  active_relevance_count: number;
  shadow_relevance_count: number;
  relevance_agreement_rate: number | null;
  relevance_differences: Record<string, [string, string]>;
  active_contradiction_checks: string[];
  shadow_contradiction_checks: string[];
  contradiction_agreement: boolean | null;
  active_valid_citations_only: boolean;
  shadow_valid_citations_only: boolean | null;
  shadow_invalid_evidence_ids: string[];
  active_store_coverage_ratio: number;
  shadow_store_coverage_ratio: number | null;
  active_llm_calls: number;
  shadow_llm_calls: number;
  active_tool_calls: number;
  shadow_tool_calls: number;
  active_latency_ms: number;
  shadow_latency_ms: number;
  shadow_error_message: string | null;
  grounding_summary: string;
}

export interface ClaimPipelineResultPayload {
  claim_id: string;
  policy_package: PolicyPackagePayload;
  fraud_l1: ClaimFraudAssessmentPayload;
  final_analysis: FinalAnalysisResultPayload | null;
  evidence_sufficiency: EvaluatedRequirementPayload[];
  coverage_assessment: CoverageAssessmentPayload;
  fraud_assessment: ClaimFraudAssessmentPayload;
  final_decision: FinalDecisionPayload;
  evidence_store: EvidenceStorePayload;
  image_outputs: ImageAnalysisOutputPayload[];
  pdf_outputs: PDFAnalysisOutputPayload[];
  artifact_hashes: Record<string, string>;
  early_exit_mode: EarlyExitMode;
  basic_facts: BasicClaimFactsPayload | null;
  manifest_assessment: ManifestAssessmentPayload | null;
  preliminary_coverage: CoverageAssessmentPayload | null;
  early_exit_evaluation: EarlyExitEvaluationPayload | null;
  early_exit_used: boolean;
  decision_basis: "validated_full_analysis" | "preliminary_early_exit";
  shadow_evidence_diagnostic: ShadowDiagnosticPayload | null;
  shadow_comparison: PathComparisonMetricsPayload | null;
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

export interface InlinePolicySubmission {
  product?: string | null;
  effective_from?: string | null;
  effective_to?: string | null;
  coverages: string[];
  deductible_eur?: number;
}

export interface ClaimSubmissionPayload {
  claim_id?: string | null;
  policy_id: string;
  incident_date: string;
  incident_type?: string | null;
  location?: string | null;
  description: string;
  declared_amount_eur: number;
  declared_at?: string | null;
  reported_by?: string | null;
  inline_policy?: InlinePolicySubmission | null;
}

export interface SubmitClaimRequest {
  claim: ClaimSubmissionPayload;
  options?: RunExecutionOptions;
  files: File[];
}
