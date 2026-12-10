// Shapes returned by the local API (api/main.py, api/views.py).

export type Decision = 'covered' | 'not_covered' | 'undetermined';
export type Route = 'automatic' | 'human_review' | 'fraud_review';

export interface Policy {
  policy_id: string;
  product: string;
  effective_from: string;
  effective_to: string;
  coverage: string[];
  deductible_eur: number;
  /** The client's display number ("Contrat auto n° 1"); the POL-* reference stays the data. */
  number: number | null;
  /** What the client picks and reads: "Tous risques · Contrat auto n° 1" (api/i18n.py policy_label). */
  label: { fr: string; en: string };
  /** "Contrat auto n° 1" */
  name: { fr: string | null; en: string | null };
  /** Formula (the picker's groups): "premium" | "standard" | "basic", from policies.json product. */
  formula: string | null;
  formula_name: { fr: string | null; en: string | null };
  /** What the formula covers, said once per group: "Collision, vol, bris de glace". */
  coverage_text: { fr: string | null; en: string | null };
  /** What differs inside a formula: "franchise 300 €", "sans franchise", start date if not 1 January. */
  terms: { fr: string | null; en: string | null };
  /** What the contract covers, in plain words (api/i18n.py policy_description). */
  description: { fr: string | null; en: string | null };
}

export interface ClaimItem {
  claim_ref: string;
  label: string;
  /** Short incident title (one FR/EN table in api/i18n.py), never the outcome. */
  title: { fr: string; en: string };
  group: string;
  incident_date: string | null;
  declared_amount_eur: number | null;
}

export interface Current {
  decision: Decision;
  route: Route | 'human_decision' | 'documents_requested';
  by: 'system' | 'handler';
}

export interface QueueRow extends ClaimItem {
  claim_id: string;
  decision: Decision;
  route: Route;
  eligible_amount_eur: number | null;
  needs_human_decision: boolean;
  current: Current;
  incident_kind: string;
}

export type ClientStatus = 'covered' | 'not_covered' | 'documents_requested' | 'additional_check';

export interface ClientView {
  claim_id: string;
  status: ClientStatus;
  title: string;
  message: string;
  policy_clauses: string[];
  policy_description: string | null;
  /** "Contrat auto n° 1" (never the POL-* reference on client pages). */
  policy_name: string | null;
  payable_amount_eur: number | null;
  documents_needed: string[];
  next_steps: string[];
  steps: { label: string; state: 'complete' | 'current' | 'incomplete' }[];
  incident: { date: string | null; kind: string; declared_amount_eur: number | null };
  reviewed_by_a_person: boolean;
  photo_findings: string | null;
  letter_source: 'template' | 'ai';
  notice: string;
  letter: string;
}

export interface Attachment {
  name: string;
  kind: string;
  suffix: string;
  exists: boolean;
  readable: boolean;
  issue: string | null;
  text: string | null;
  size: number | null;
  binary: boolean;
  url: string;
}

export interface Check {
  label: string;
  status: 'pass' | 'fail' | 'warning' | 'unknown';
  detail: string;
}

export interface RiskIndicator {
  name: string;
  label: string;
  weight: number;
  weight_text: string;
  detail: string;
}

export interface AuditEntry {
  claim_id: string;
  claim_ref: string;
  who: string;
  when: string;
  action: 'approve' | 'override' | 'request_documents';
  previous_decision: Decision;
  pipeline_decision: { decision: Decision; route: Route };
  new_decision: Decision;
  reason: string;
}

export interface HandlerView {
  claim_id: string;
  claim_ref: string;
  summary: {
    who: string;
    what: string;
    when: string | null;
    declared_amount_eur: number | null;
    estimate_amount_eur: number | null;
    deductible_eur: number | null;
    policy: string | null;
    /** The display number the client sees for this policy ("n° 1"). */
    policy_number: number | null;
    policy_period: string | null;
    description: string | null;
  };
  attachments: Attachment[];
  photo_model: string | null;
  evidences: { source: string; text: string; confidence: number; evidence_id: string }[];
  checks: Check[];
  voice?: VoiceStatement[];
  risk: {
    score: number;
    band: 'low' | 'medium' | 'high';
    thresholds: { medium: number; high: number };
    indicators: RiskIndicator[];
    note: string;
  };
  decision: {
    decision: Decision;
    decision_label: string;
    route: Route;
    route_label: string;
    eligible_amount_eur: number | null;
    explanation: string;
    explanation_source: 'llm' | 'template';
    template_explanation: string;
    needs_human_decision: boolean;
  };
  current: Current;
  audit_log: AuditEntry[];
  technical: {
    rule_fired: string;
    citations: string[];
    error_states: string[];
    confidence: number;
  };
  /** "assistant" when filed through the chat, "form" for other web submissions, null for catalog claims. */
  channel: 'assistant' | 'form' | null;
  chat: ChatTranscript | null;
}

export interface ChatMessage {
  role: 'assistant' | 'client';
  kind: 'message' | 'edit' | 'upload';
  text: string;
  at: string;
  ai_used?: boolean;
  dictated?: boolean;
}

export interface ChatTranscript {
  channel: 'assistant';
  lang: 'fr' | 'en';
  started_at: string;
  submitted_at: string;
  ai_assisted: boolean;
  ai_fields_not_edited: string[];
  damaged_parts: string[];
  transcript: ChatMessage[];
}

export type ChatField =
  | 'policy_id'
  | 'incident_date'
  | 'description'
  | 'incident_type'
  | 'damaged_parts'
  | 'declared_amount'
  | 'photos'
  | 'quote';

export interface ChatDraft {
  policy_id: string | null;
  incident_date: string | null;
  description: string | null;
  incident_type: string | null;
  damaged_parts: string[];
  declared_amount: number | null;
  photos: string[];
  quote: string | null;
}

/** Every /api/chat/* call returns the whole state: the UI just renders it. */
export interface ChatState {
  session_id: string;
  lang: 'fr' | 'en';
  reply: string;
  ai_used: boolean;
  quick_replies: string[];
  draft: ChatDraft;
  missing_fields: ChatField[];
  ai_fields: ChatField[];
  slot: ChatField | 'confirm';
  ready: boolean;
  error: string | null;
  transcript: ChatMessage[];
}

export interface Evidence {
  evidence_id: string;
  source_type: 'form' | 'pdf' | 'image' | 'audio' | 'contract';
  source_ref: string;
  claim: string;
  confidence: number;
  attributes: Record<string, unknown>;
}

export interface Store {
  claim_id: string;
  evidences: Evidence[];
  consistency: { score: number; issues: string[] };
  errors: { stage?: string; detail?: string; [k: string]: unknown }[];
  [k: string]: unknown;
}

export interface PipelineDecision {
  claim_id: string;
  decision: Decision;
  route: Route;
  rule_fired: string;
  citations: string[];
  explanation: string;
  eligible_amount_eur: number | null;
  fraud_score: number;
  fraud_signals: unknown[];
  confidence: number;
  error_states: string[];
  [k: string]: unknown;
}

export interface Clause {
  clause_id: string;
  title: string;
  text: string;
  [k: string]: unknown;
}

export interface RunResult {
  key: string;
  claim_ref: string;
  options: string[];
  degradations: string[];
  label: string;
  group: string;
  expected: Record<string, unknown> | null;
  record: Record<string, unknown> | null;
  attachments: Attachment[];
  decision: PipelineDecision;
  store: Store;
  trace: Record<string, unknown>;
  letter: string | null;
  writer: Record<string, unknown> | null;
  explanation_natural: string | null;
  letter_natural: string | null;
  schema_valid: boolean;
  schema_error: string | null;
  clauses: Record<string, Clause> | Clause[];
  citation_support: {
    supported: boolean;
    rule: string;
    unsupported_citations: string[];
    missing_required: string[];
  };
  agents: { agent: string; method: string }[];
  fraud_thresholds: { medium: number; high: number };
  /** What each degradation must do to this claim (eval/perturb.py expectations); null: does not apply. */
  degradation_expectations: Record<string, DegradationExpectation | null>;
  /** "label": from the claim's label; "pipeline": from its undegraded decision (a submitted claim). */
  degradation_basis: 'label' | 'pipeline';
  /** For each active degradation: did this run meet its expectation? */
  degradation_check: Record<string, { met: boolean; reasons: string[] }>;
  degradation_help: Record<string, string>;
  /** What each active degradation changed in the copy ("Declared amount 1200 -> 3600 EUR."). */
  degradation_notes: Record<string, string>;
  degradation_labels: Record<string, string>;
}

export interface DegradationExpectation {
  routes?: Route[];
  decision?: string;
  citation?: string;
  error_state?: string;
  signal?: string;
  note?: string;
}

export interface BlindProof {
  identical: boolean;
  [k: string]: unknown;
}

export interface Capabilities {
  voice: boolean;
  llm: boolean;
  /** A local Ollama server answers (the audit page's "LLM (local)" writer). */
  ollama?: boolean;
  /** Speech model and device in use, e.g. "small" on "cpu" or "medium" on "cuda". */
  voice_model?: string;
  voice_device?: string;
}

export interface VoiceSegment {
  start: number;
  end: number;
  text: string;
  avg_logprob: number;
}

export interface VoiceStatement {
  file: string;
  transcript: string | null;
  language: string | null;
  duration_s: number | null;
  quality: 'ok' | 'low' | 'unavailable';
  segments: VoiceSegment[];
  method: string | null;
  note: string | null;
}
