import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { buildScenario, compareCalculations, simulatorError, verificationOptions, type ScenarioInput } from "./simulator";
import type { CounterfactualResult, Evidence } from "./types";

const recorded = (
  JSON.parse(readFileSync(path.resolve(__dirname, "../../../fixtures/phase5/investigation.json"), "utf-8")) as {
    counterfactual: CounterfactualResult;
  }
).counterfactual;

const input = (over: Partial<ScenarioInput> = {}): ScenarioInput => ({
  incident_date: "",
  incident_type: "",
  repair_amount_eur: "",
  deductible_eur: "",
  evidence_complete: "",
  verify: {},
  ...over,
});

describe("buildScenario", () => {
  it("sends only changed fields, with numbers for amounts", () => {
    expect(buildScenario(input({ deductible_eur: "500" }))).toEqual({ ok: true, body: { deductible_eur: 500 } });
    expect(buildScenario(input({ incident_date: "2026-11-17", evidence_complete: "false" }))).toEqual({
      ok: true,
      body: { incident_date: "2026-11-17", evidence_complete: false },
    });
  });

  it("attaches verifying evidence per field", () => {
    const r = buildScenario(input({ repair_amount_eur: "1850", verify: { repair_amount_eur: "ev-pdf-1-repair-amount-eur" } }));
    expect(r).toEqual({
      ok: true,
      body: { repair_amount_eur: 1850, verification_sources: { repair_amount_eur: ["ev-pdf-1-repair-amount-eur"] } },
    });
  });

  it("rejects empty, invalid or unpaired input", () => {
    expect(buildScenario(input())).toEqual({ ok: false, error: "no_change" });
    expect(buildScenario(input({ deductible_eur: "-1" }))).toEqual({ ok: false, error: "invalid_amount" });
    expect(buildScenario(input({ incident_date: "17/11/2026" }))).toEqual({ ok: false, error: "invalid_date" });
    expect(buildScenario(input({ verify: { deductible_eur: "ev-x" } }))).toEqual({ ok: false, error: "correction_value_required" });
    expect(buildScenario(input({ deductible_eur: "1", verify: { deductible_eur: "<script>" } }))).toEqual({
      ok: false,
      error: "citation_invalid",
    });
  });
});

describe("compareCalculations", () => {
  it("lines up the recorded and hypothetical amounts with the change", () => {
    const rows = compareCalculations(recorded.baseline.calculation, recorded.hypothetical_coverage.calculation);
    expect(rows.map((r) => r.key)).toEqual(["repair_amount_eur", "deductible_eur", "after_deductible_eur", "limit_eur", "eligible_amount_eur"]);
    const eligible = rows.find((r) => r.key === "eligible_amount_eur")!;
    expect([eligible.baseline, eligible.hypothetical, eligible.delta]).toEqual([1550, 1350, -200]);
    expect(rows.find((r) => r.key === "limit_eur")!.delta).toBeNull();
  });
});

describe("verificationOptions", () => {
  const ev = (id: string, source_type: Evidence["source_type"], field: string): Evidence => ({
    evidence_id: id,
    source_type,
    claim: id,
    confidence: 1,
    attributes: { field },
  });
  const all = [
    ev("pdf-amount", "pdf", "repair_amount_eur"),
    ev("form-amount", "form", "estimated_amount_eur"),
    ev("schedule", "contract", "coverage"),
    ev("form-date", "form", "incident_date"),
    ev("audio-type", "audio", "incident_type"),
  ];

  it("offers only the source types the backend accepts for each field", () => {
    expect(verificationOptions(all, "repair_amount_eur").map((e) => e.evidence_id)).toEqual(["pdf-amount"]);
    expect(verificationOptions(all, "deductible_eur").map((e) => e.evidence_id)).toEqual(["schedule"]);
    expect(verificationOptions(all, "incident_date").map((e) => e.evidence_id)).toEqual(["form-date"]);
    expect(verificationOptions(all, "incident_type").map((e) => e.evidence_id)).toEqual(["audio-type"]);
  });

  it("explains backend reasons", () => {
    expect(simulatorError("correction_not_supported_by_citation")).toMatch(/does not state that value/);
  });
});
