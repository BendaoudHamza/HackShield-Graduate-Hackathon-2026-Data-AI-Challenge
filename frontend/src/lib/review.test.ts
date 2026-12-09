import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { describeSignals, dispositionOf, formatEur, parseReview, reviewError } from "./review";
import type { Decision } from "./types";

const recorded = JSON.parse(
  readFileSync(path.resolve(__dirname, "../../../fixtures/phase4/processing.json"), "utf-8"),
) as { decision: Decision };

const base = recorded.decision;
const form = (over: Partial<Record<string, unknown>> = {}) => ({
  expected_version: "1",
  action: "escalate",
  justification: "  Second investigator requested.  ",
  citations: ["ev-processing-intake"],
  requested_fields: [],
  ...over,
});

describe("dispositionOf", () => {
  it("uses the reviewer action when there is one", () => {
    expect(dispositionOf("approve", base)).toBe("covered");
    expect(dispositionOf("decline", base)).toBe("not_covered");
    expect(dispositionOf("request_evidence", base)).toBe("missing");
    expect(dispositionOf("escalate", base)).toBe("investigation");
  });

  it("keeps a determined automated decision", () => {
    expect(dispositionOf("automated", base)).toBe("covered");
  });

  it("maps an undetermined decision to missing documents or investigation", () => {
    const undetermined = { ...base, decision: "undetermined" as const, route: "human_review" as const };
    expect(dispositionOf("automated", { ...undetermined, missing_documents: ["repair_amount_eur"] })).toBe("missing");
    expect(dispositionOf("automated", { ...undetermined, missing_documents: [] })).toBe("investigation");
    expect(
      dispositionOf("automated", { ...undetermined, route: "fraud_review", missing_documents: ["repair_amount_eur"] }),
    ).toBe("investigation");
  });
});

describe("parseReview", () => {
  it("accepts a valid escalation and trims the justification", () => {
    const r = parseReview(form());
    expect(r).toEqual({
      ok: true,
      value: {
        expected_version: 1,
        action: "escalate",
        justification: "Second investigator requested.",
        citations: ["ev-processing-intake"],
        requested_fields: [],
      },
    });
  });

  it("deduplicates citations and drops empty values", () => {
    const r = parseReview(form({ citations: ["a", "", "a", "b"] }));
    expect(r.ok && r.value.citations).toEqual(["a", "b"]);
  });

  it("rejects a missing version, action, justification or citation", () => {
    expect(parseReview(form({ expected_version: "0" }))).toEqual({ ok: false, error: "invalid_version" });
    expect(parseReview(form({ expected_version: "1.5" }))).toEqual({ ok: false, error: "invalid_version" });
    expect(parseReview(form({ action: "settle" }))).toEqual({ ok: false, error: "invalid_action" });
    expect(parseReview(form({ justification: "   " }))).toEqual({ ok: false, error: "justification_required" });
    expect(parseReview(form({ justification: "x".repeat(1501) }))).toEqual({ ok: false, error: "justification_required" });
    expect(parseReview(form({ citations: [] }))).toEqual({ ok: false, error: "citations_required" });
  });

  it("requires requested fields for an evidence request and ignores unknown ones", () => {
    expect(parseReview(form({ action: "request_evidence", requested_fields: ["passport"] }))).toEqual({
      ok: false,
      error: "requested_fields_required",
    });
    const r = parseReview(form({ action: "request_evidence", requested_fields: ["repair_amount_eur", "passport"] }));
    expect(r.ok && r.value.requested_fields).toEqual(["repair_amount_eur"]);
  });

  it("does not send requested fields with other actions", () => {
    const r = parseReview(form({ action: "escalate", requested_fields: ["repair_amount_eur"] }));
    expect(r.ok && r.value.requested_fields).toEqual([]);
  });
});

describe("messages and amounts", () => {
  it("explains known backend reasons and names unknown ones", () => {
    expect(reviewError("decision_version_conflict")).toMatch(/latest version/);
    expect(reviewError("something_new")).toBe("The review was rejected (something_new).");
  });

  it("formats euro amounts from numbers and decimal strings", () => {
    expect(formatEur(1550)).toBe("€1,550.00");
    expect(formatEur("1350")).toBe("€1,350.00");
    expect(formatEur(null)).toBe("—");
  });
});

describe("describeSignals", () => {
  const detail = {
    signal_id: "sig-1",
    type: "amount_mismatch",
    severity: "medium" as const,
    score_contribution: 0.55,
    description: "Declared EUR 1850 and documented EUR 4850 differ.",
    evidence_ids: [],
  };

  it("describes known indicators and keeps unknown IDs visible", () => {
    expect(describeSignals(["sig-1", "sig-2"], [detail])).toEqual([
      "Declared EUR 1850 and documented EUR 4850 differ. (amount mismatch, medium)",
      "sig-2",
    ]);
  });

  it("falls back to IDs without a risk report", () => {
    expect(describeSignals(["sig-1"], undefined)).toEqual(["sig-1"]);
  });
});
