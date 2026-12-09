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

export interface ClaimSummary {
  claim_id: string;
  origin: "mock" | "live";
  label: string;
}
