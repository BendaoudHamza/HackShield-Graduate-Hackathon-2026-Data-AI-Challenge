import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import {
  confidenceLevel,
  formatValue,
  groupBySource,
  highlightSegments,
  parseSourceRef,
  readDamage,
  readObservation,
} from "./evidence";
import type { Evidence, EvidenceStore } from "./types";

const ROOT = path.resolve(__dirname, "../../..");
const load = (file: string) => JSON.parse(readFileSync(path.join(ROOT, file), "utf-8")) as EvidenceStore;

describe("parseSourceRef", () => {
  it("reads the locators produced by the extraction agents", () => {
    expect(parseSourceRef("claim.json#/incident/date")).toEqual({
      file: "claim.json",
      locator: { kind: "pointer", value: "/incident/date" },
    });
    expect(parseSourceRef("repair-estimate.txt#line=5")?.locator).toEqual({ kind: "line", line: 5 });
    expect(parseSourceRef("repair-estimate.pdf#page=2")?.locator).toEqual({ kind: "page", page: 2 });
  });

  it("keeps other fragments and bare files", () => {
    expect(parseSourceRef("damage-left-side.svg#left-door")?.locator).toEqual({
      kind: "fragment",
      value: "left-door",
    });
    expect(parseSourceRef("damage.jpg")).toEqual({ file: "damage.jpg", locator: null });
    expect(parseSourceRef(undefined)).toBeNull();
  });
});

describe("highlightSegments", () => {
  it("highlights the literal value when present", () => {
    expect(highlightSegments("Montant total TTC: 1850 EUR", 1850)).toEqual([
      { text: "Montant total TTC: ", match: false },
      { text: "1850", match: true },
      { text: " EUR", match: false },
    ]);
  });

  it("falls back to the text after the label when the value was normalized", () => {
    expect(highlightSegments("Montant total TTC: 1 850,00 €", 1850)).toEqual([
      { text: "Montant total TTC: ", match: false },
      { text: "1 850,00 €", match: true },
    ]);
  });

  it("highlights the whole line otherwise", () => {
    expect(highlightSegments("DEVIS DE REPARATION", "repair_estimate")).toEqual([
      { text: "DEVIS DE REPARATION", match: true },
    ]);
    expect(highlightSegments("", 1)).toEqual([]);
  });
});

describe("observations", () => {
  it("reads v1 attributes and keeps unknown keys as extras", () => {
    const ev: Evidence = {
      evidence_id: "ev-pdf-a-repair-amount-eur",
      source_type: "pdf",
      claim: "x",
      confidence: 0.95,
      attributes: { field: "repair_amount_eur", value: 1850, extraction_method: "pymupdf", page: 2, source_text: "T: 1850 EUR" },
    };
    expect(readObservation(ev)).toMatchObject({ field: "repair_amount_eur", value: 1850, method: "pymupdf", page: 2, extra: [] });
  });

  it("handles legacy attributes from the organizer sample", () => {
    const store = load("data/sample-claim/expected-evidence-store.json");
    const obs = readObservation(store.evidences[0]);
    expect(obs.field).toBeNull();
    expect(obs.extra).toEqual([["incident_date", "2026-11-17"]]);
  });

  it("formats unknown and structured values without inventing data", () => {
    expect(formatValue(null)).toBe("unknown");
    expect(formatValue(undefined)).toBe("—");
    expect(formatValue({ severity: "moderate" })).toBe('{"severity":"moderate"}');
  });
});

describe("readDamage", () => {
  it("reads the damage box from the shared fixture", () => {
    const store = load("fixtures/phase1-store.json");
    const ev = store.evidences.find((e) => e.source_type === "image")!;
    const obs = readObservation(ev);
    expect(readDamage(obs.field, obs.value)).toEqual({
      bbox: [0.12, 0.25, 0.48, 0.68],
      label: "moderate · dent · front left door",
    });
  });

  it("ignores other fields, negative observations and invalid boxes", () => {
    expect(readDamage("image_quality", { bbox: [0, 0, 1, 1] })).toBeNull();
    expect(readDamage("vehicle_damage", { damage_detected: false })).toBeNull();
    expect(readDamage("vehicle_damage", { bbox: [0.5, 0.1, 0.2, 0.9] })).toBeNull();
    expect(readDamage("vehicle_damage", { bbox: [0, 0, 2, 1] })).toBeNull();
  });
});

describe("grouping and confidence", () => {
  it("groups the shared fixture by modality in a stable order", () => {
    const store = load("fixtures/phase1-store.json");
    expect(groupBySource(store.evidences).map(([s, list]) => [s, list.length])).toEqual([
      ["form", 1],
      ["pdf", 1],
      ["image", 1],
    ]);
  });

  it("maps confidence to display bands", () => {
    expect(confidenceLevel(0.95)).toBe("high");
    expect(confidenceLevel(0.8)).toBe("medium");
    expect(confidenceLevel(0.2)).toBe("low");
  });
});
