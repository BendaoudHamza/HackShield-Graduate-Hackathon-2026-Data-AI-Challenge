import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { auditLabel, auditSummary, evidenceRows, formatUtc } from "./report";
import type { AuditEvent, EvidenceStore } from "./types";

const store = JSON.parse(
  readFileSync(path.resolve(__dirname, "../../../fixtures/fraud/example-evidence.json"), "utf-8"),
) as EvidenceStore;

describe("evidenceRows", () => {
  it("orders by modality and keeps one row per evidence item", () => {
    const rows = evidenceRows(store.evidences);
    expect(rows).toHaveLength(store.evidences.length);
    const order = ["Claim form", "Document", "Image", "Audio", "Contract"];
    const ranks = rows.map((r) => order.indexOf(r.source));
    expect([...ranks].sort((a, b) => a - b)).toEqual(ranks);
    expect(rows.every((r) => /^\d+%$/.test(r.confidence))).toBe(true);
  });

  it("truncates long values and shows a dash for missing locations", () => {
    const [row] = evidenceRows([
      { evidence_id: "ev-x", source_type: "form", claim: "c", confidence: 0.5, attributes: { field: "note", value: "x".repeat(300) } },
    ]);
    expect(row.value.length).toBe(161);
    expect(row.location).toBe("—");
    expect(row.field).toBe("note");
  });
});

describe("audit helpers", () => {
  const event = (kind: string, detail: AuditEvent["detail"]): AuditEvent => ({ id: 1, version: 2, actor: "a", at: "2026-12-09T05:10:00+00:00", kind, detail });

  it("labels kinds and summarizes printable details only", () => {
    expect(auditLabel("review")).toBe("Reviewer action");
    expect(auditLabel("something_new")).toBe("something new");
    expect(auditSummary(event("review", { action: "request_evidence", citations: ["a", "b"] }))).toBe("request evidence · 2 citations");
    expect(auditSummary(event("new_evidence", { assets: ["x"] }))).toBe("1 file");
    expect(auditSummary(event("chat", { validation: "validated", question: "secret" }))).toBe("validated");
  });

  it("formats times in UTC", () => {
    expect(formatUtc("2026-12-09T06:10:00+01:00")).toBe("2026-12-09 05:10 UTC");
    expect(formatUtc(null)).toBe("—");
  });
});
