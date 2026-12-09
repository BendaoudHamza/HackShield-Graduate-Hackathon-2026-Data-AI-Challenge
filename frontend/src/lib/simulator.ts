// Coverage simulator helpers (counterfactuals). Pure and unit-tested.
import type { CoverageAssessment, Evidence } from "./types";

export const CORRECTABLE = ["incident_date", "incident_type", "repair_amount_eur", "deductible_eur"] as const;
export type Correctable = (typeof CORRECTABLE)[number];

export const FIELD_LABELS: Record<Correctable | "evidence_complete", string> = {
  incident_date: "Incident date",
  incident_type: "Incident type",
  repair_amount_eur: "Repair amount (EUR)",
  deductible_eur: "Deductible (EUR)",
  evidence_complete: "Evidence complete",
};

// Source types the backend accepts as verification for each field
// (backend/claimshield/investigation/simulation.py).
const SOURCES: Record<Correctable, string[]> = {
  deductible_eur: ["contract"],
  repair_amount_eur: ["pdf"],
  incident_date: ["form", "pdf", "audio"],
  incident_type: ["form", "audio"],
};

// Evidence that could verify a corrected value: right field and source type.
// The backend still checks that its value equals the proposed one.
export function verificationOptions(evidences: Evidence[], field: Correctable): Evidence[] {
  return evidences.filter((e) => {
    if (!SOURCES[field].includes(e.source_type)) return false;
    const f = e.attributes?.field;
    return f === field || (field === "deductible_eur" && f === "coverage");
  });
}

export interface ScenarioInput {
  incident_date: string;
  incident_type: string;
  repair_amount_eur: string;
  deductible_eur: string;
  evidence_complete: "" | "true" | "false";
  verify: Partial<Record<Correctable, string>>; // evidence ID per field, optional
}

export type ScenarioBody = Partial<Record<Correctable, string | number>> & {
  evidence_complete?: boolean;
  verification_sources?: Partial<Record<Correctable, string[]>>;
};

// Only changed fields are sent; an empty input keeps the recorded value.
export function buildScenario(input: ScenarioInput): { ok: true; body: ScenarioBody } | { ok: false; error: string } {
  const body: ScenarioBody = {};
  if (input.incident_date) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(input.incident_date)) return { ok: false, error: "invalid_date" };
    body.incident_date = input.incident_date;
  }
  if (input.incident_type.trim()) body.incident_type = input.incident_type.trim();
  for (const key of ["repair_amount_eur", "deductible_eur"] as const) {
    const raw = input[key].trim();
    if (!raw) continue;
    const n = Number(raw);
    if (!Number.isFinite(n) || n < 0 || n > 10_000_000) return { ok: false, error: "invalid_amount" };
    body[key] = n;
  }
  if (input.evidence_complete) body.evidence_complete = input.evidence_complete === "true";
  const sources: Partial<Record<Correctable, string[]>> = {};
  for (const field of CORRECTABLE) {
    const id: unknown = input.verify[field];
    if (!id) continue;
    if (typeof id !== "string" || !/^[A-Za-z0-9_.:-]{1,200}$/.test(id)) return { ok: false, error: "citation_invalid" };
    if (body[field] === undefined) return { ok: false, error: "correction_value_required" };
    sources[field] = [id];
  }
  if (Object.keys(sources).length) body.verification_sources = sources;
  if (Object.keys(body).length === 0) return { ok: false, error: "no_change" };
  return { ok: true, body };
}

export interface CalcRow {
  key: string;
  label: string;
  baseline: number | null;
  hypothetical: number | null;
  delta: number | null;
}

const CALC_LABELS: Record<string, string> = {
  repair_amount_eur: "Repair amount",
  deductible_eur: "Deductible",
  after_deductible_eur: "After deductible",
  limit_eur: "Limit",
  eligible_amount_eur: "Eligible amount",
};
const CALC_ORDER = ["repair_amount_eur", "deductible_eur", "after_deductible_eur", "limit_eur", "eligible_amount_eur"];

const num = (v: unknown): number | null => {
  if (v === null || v === undefined || v === "") return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
};

export function compareCalculations(a: CoverageAssessment["calculation"], b: CoverageAssessment["calculation"]): CalcRow[] {
  const keys = [...new Set([...Object.keys(a), ...Object.keys(b)])].sort(
    (x, y) => (CALC_ORDER.indexOf(x) + 1 || 99) - (CALC_ORDER.indexOf(y) + 1 || 99) || x.localeCompare(y),
  );
  return keys.map((key) => {
    const baseline = num(a[key]);
    const hypothetical = num(b[key]);
    return {
      key,
      label: CALC_LABELS[key] ?? key.replace(/_eur$/, "").replace(/_/g, " "),
      baseline,
      hypothetical,
      delta: baseline !== null && hypothetical !== null ? Math.round((hypothetical - baseline) * 100) / 100 : null,
    };
  });
}

const ERRORS: Record<string, string> = {
  no_change: "Change at least one input.",
  invalid_date: "Enter a valid date.",
  invalid_amount: "Enter a non-negative amount in euros.",
  correction_value_required: "A verifying source needs a proposed value for the same field.",
  citation_invalid: "The verifying evidence does not belong to this decision version.",
  correction_not_supported_by_citation: "The selected evidence does not state that value. Remove it to evaluate the change as an assumption.",
  decision_version_conflict: "The claim changed. Reload it and try again.",
  processing_in_progress: "The claim is being processed. Try again when processing ends.",
  read_only: "Mock mode shows a recorded simulation. Connect a backend to run new ones.",
  forbidden: "The frontend server's credential cannot read this claim.",
  schema_invalid: "The backend rejected the scenario format.",
  unavailable: "The simulator is unavailable. Try again later.",
};

export function simulatorError(reason: string): string {
  return ERRORS[reason] ?? `The simulation was rejected (${reason}).`;
}
