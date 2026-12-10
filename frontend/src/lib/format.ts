/** French formatting and the labels of the backend's codes (display only). */

import type {
  ClaimTrace,
  ReportInfo,
  ConsistencyStatus,
  CoverageDecision,
  ErrorState,
  Evidence,
  FraudRisk,
  Route,
  SourceType,
} from "../api/types";

const integer = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 0 });
const decimal2 = new Intl.NumberFormat("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** `1550` -> `1 550 EUR`; cents shown only when present. */
export function formatEur(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  const formatter = Number.isInteger(value) ? integer : decimal2;
  return `${formatter.format(value)} EUR`;
}

/** `0.951` -> `95 %` (`digits` decimals). */
export function formatPct(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined) return "n/a";
  return `${new Intl.NumberFormat("fr-FR", { maximumFractionDigits: digits, minimumFractionDigits: digits }).format(value * 100)} %`;
}

/** Score in [0, 1] with two decimals: `0.73`. */
export function formatScore(value: number | null | undefined): string {
  return value === null || value === undefined ? "—" : value.toFixed(2);
}

/** `1234.5` -> `1 235 ms`. */
export function formatMs(value: number | null | undefined): string {
  return value === null || value === undefined ? "—" : `${integer.format(Math.round(value))} ms`;
}

/** ISO date or datetime -> `17/11/2026` (or with time). */
export function formatDate(iso: string | null | undefined, withTime = false): string {
  if (!iso) return "—";
  const date = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString("fr-FR", withTime ? { dateStyle: "short", timeStyle: "short" } : { dateStyle: "short" });
}

export function formatUsd(value: number): string {
  return `${value.toFixed(4)} USD`;
}

export const DECISION_LABEL: Record<CoverageDecision, string> = {
  covered: "Couvert",
  not_covered: "Non couvert",
  undetermined: "Indéterminé",
};

export const ROUTE_LABEL: Record<Route, string> = {
  automatic: "Automatique",
  human_review: "Revue humaine",
  fraud_review: "Revue fraude",
};

export const RISK_LABEL: Record<FraudRisk, string> = {
  low: "Faible",
  medium: "Moyen",
  high: "Élevé",
  unknown: "Inconnu",
};

export const CONSISTENCY_LABEL: Record<ConsistencyStatus, string> = {
  consistent: "Cohérent",
  ambiguous: "Ambigu",
  inconsistent: "Incohérent",
};

export const INCIDENT_LABEL: Record<string, string> = {
  collision: "Collision",
  theft: "Vol",
  glass: "Bris de glace",
  mechanical_failure: "Panne mécanique",
};

export const SOURCE_ICON: Record<SourceType, string> = {
  form: "assignment",
  pdf: "picture_as_pdf",
  image: "image",
  audio: "mic",
  contract: "description",
};

/** Plain-language explanation of each error state (tooltips). */
export const ERROR_STATE_HELP: Record<ErrorState, string> = {
  invalid_input: "Entrée invalide : champ manquant, fichier absent ou format non pris en charge.",
  low_quality: "Pièce de qualité insuffisante (image floue, illustration vectorielle, texte vide).",
  extraction_failed: "Un agent a échoué (erreur, délai dépassé ou sortie invalide) : aucun paiement automatique.",
  citation_invalid: "L'arbitre a cité une preuve inexistante après 2 régénérations : revue humaine.",
  needs_human_review: "Un garde-fou a renvoyé le dossier vers un gestionnaire.",
};

/** Guardrail codes -> French explanation. */
export const GUARDRAIL_LABEL: Record<string, string> = {
  fraud_review_on_contradictions: "Contradictions ou risque élevé : revue fraude",
  human_review_policy_missing: "Police introuvable : revue humaine",
  human_review_missing_evidence: "Paiement sans devis : revue humaine",
  human_review_ambiguous: "Incohérences mineures : revue humaine",
  human_review_no_clause: "Aucune clause ne justifie la couverture",
  human_review_low_confidence: "Confiance insuffisante",
  human_review_pipeline_error: "Un agent a échoué : pas de paiement automatique",
  human_review_disagreement: "Désaccord entre l'arbitre LLM et les règles",
};

/** The 10 agents in pipeline order, with the evidence prefixes each one produces. */
export const AGENTS: { step: string; name: string; prefixes: string[] }[] = [
  { step: "agent.intake", name: "intake", prefixes: [] },
  { step: "agent.classifier", name: "classifier", prefixes: ["ev-form-attachment-", "ev-form-missing-"] },
  { step: "agent.form", name: "form", prefixes: ["ev-form-incident-", "ev-form-declared-", "ev-policy-"] },
  { step: "agent.document", name: "document", prefixes: ["ev-pdf-"] },
  { step: "agent.image", name: "image", prefixes: ["ev-image-"] },
  { step: "agent.consistency", name: "consistency", prefixes: [] },
  { step: "agent.fraud", name: "fraud", prefixes: [] },
  { step: "agent.contract", name: "contract", prefixes: ["ev-contract-"] },
  { step: "agent.arbiter", name: "arbiter", prefixes: [] },
  { step: "agent.writer", name: "writer", prefixes: [] },
];

export function countEvidences(evidences: Evidence[], prefixes: string[]): number {
  return evidences.filter((e) => prefixes.some((p) => e.evidence_id.startsWith(p))).length;
}

/** Wall-clock duration of a trace in ms. */
export function traceDuration(trace: ClaimTrace): number | null {
  if (!trace.finished_at) return null;
  return new Date(trace.finished_at).getTime() - new Date(trace.started_at).getTime();
}

export function traceCost(trace: ClaimTrace): number {
  return trace.steps.reduce((sum, s) => sum + (s.usage?.cost_usd ?? 0), 0);
}

export function traceTokens(trace: ClaimTrace): number {
  return trace.steps.reduce((sum, s) => sum + (s.usage ? s.usage.prompt_tokens + s.usage.completion_tokens : 0), 0);
}

/** Number attribute of an evidence, if present. */
export function numberAttr(evidence: Evidence | undefined, key: string): number | null {
  const value = evidence?.attributes[key];
  return typeof value === "number" ? value : null;
}

export function stringAttr(evidence: Evidence | undefined, key: string): string | null {
  const value = evidence?.attributes[key];
  return typeof value === "string" ? value : null;
}

/**
 * Default evaluation report: the official frozen blind run (hidden split, no fault, rules mode),
 * else any blind hidden run, else the first one (D54).
 */
export function pickDefaultReport(reports: ReportInfo[]): string | null {
  const blindHidden = reports.filter((r) => r.blind && r.split === "hidden");
  const official = blindHidden.find((r) => r.fault === "none" && r.mode === "rules");
  return (official ?? blindHidden[0] ?? reports[0])?.name ?? null;
}
