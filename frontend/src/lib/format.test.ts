import type { ClaimTrace, Evidence, ReportInfo } from "../api/types";
import {
  countEvidences,
  formatDate,
  formatEur,
  formatPct,
  pickDefaultReport,
  traceCost,
  traceDuration,
  traceTokens,
} from "./format";

// Intl uses a narrow no-break space as the French thousands separator.
const norm = (s: string) => s.replace(/[  ]/g, " ");

describe("format", () => {
  it("formats euros the French way", () => {
    expect(norm(formatEur(1550))).toBe("1 550 EUR");
    expect(norm(formatEur(12.5))).toBe("12,50 EUR");
    expect(formatEur(null)).toBe("—");
  });

  it("formats percentages", () => {
    expect(norm(formatPct(0.925, 1))).toBe("92,5 %");
    expect(norm(formatPct(1))).toBe("100 %");
    expect(formatPct(null)).toBe("n/a");
  });

  it("formats ISO dates without a timezone shift", () => {
    expect(formatDate("2026-11-17")).toBe("17/11/2026");
    expect(formatDate(null)).toBe("—");
  });

  it("counts evidences by agent prefix", () => {
    const ev = (id: string): Evidence => ({ evidence_id: id, source_type: "form", claim: "", confidence: 1, attributes: {} });
    const list = [ev("ev-pdf-estimate-amount"), ev("ev-pdf-estimate-date"), ev("ev-form-incident-date")];
    expect(countEvidences(list, ["ev-pdf-"])).toBe(2);
    expect(countEvidences(list, [])).toBe(0);
  });

  it("sums trace totals", () => {
    const step = { status: "ok" as const, started_at: "", latency_ms: 1, attempts: 1, used_fallback: false, error_state: null, message: null };
    const trace: ClaimTrace = {
      trace_id: "t",
      claim_id: "c",
      started_at: "2026-12-10T10:00:00.000Z",
      finished_at: "2026-12-10T10:00:01.250Z",
      steps: [
        { ...step, name: "agent.arbiter", usage: { model: "m", prompt_tokens: 100, completion_tokens: 20, cost_usd: 0.001 } },
        { ...step, name: "agent.writer", usage: { model: "m", prompt_tokens: 50, completion_tokens: 30, cost_usd: 0.002 } },
        { ...step, name: "agent.form", usage: null },
      ],
    };
    expect(traceDuration(trace)).toBe(1250);
    expect(traceTokens(trace)).toBe(200);
    expect(traceCost(trace)).toBeCloseTo(0.003);
  });
});

describe("pickDefaultReport", () => {
  const report = (name: string, over: Partial<ReportInfo>): ReportInfo => ({
    name, split: "hidden", mode: "rules", fault: "none", blind: false, cases: 40,
    decision_accuracy: 1, routing_accuracy: 1, exact_match: 1, unsafe_payments: 0, ...over,
  });

  it("opens the official blind run, not a blind fault run listed first", () => {
    const reports = [
      report("blind-eval-hidden-llm-llm_down", { blind: true, mode: "llm", fault: "llm_down" }),
      report("blind-eval-hidden-rules", { blind: true }),
      report("eval-hidden-rules", {}),
    ];
    expect(pickDefaultReport(reports)).toBe("blind-eval-hidden-rules");
  });

  it("falls back to the first report, or null when there is none", () => {
    expect(pickDefaultReport([report("eval-dev-rules", { split: "dev" })])).toBe("eval-dev-rules");
    expect(pickDefaultReport([])).toBeNull();
  });
});
