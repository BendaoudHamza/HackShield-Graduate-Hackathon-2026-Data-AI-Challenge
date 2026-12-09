import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import {
  formatMs,
  formatPercent,
  formatUsd,
  labelOf,
  openReviews,
  plural,
  sumTokens,
  toBars,
  usageCost,
  usageRows,
} from "./analytics";
import type { Analytics } from "./types";

const recorded = JSON.parse(
  readFileSync(path.resolve(__dirname, "../../../fixtures/phase6/analytics.json"), "utf-8"),
) as Analytics;

describe("toBars", () => {
  it("keeps a fixed category order and scales to the largest value", () => {
    const bars = toBars(recorded.decision_distribution);
    expect(bars.map((b) => b.key)).toEqual(["covered", "not_covered", "undetermined"]);
    expect(bars.map((b) => b.value)).toEqual([1, 1, 2]);
    expect(bars.map((b) => b.share)).toEqual([0.5, 0.5, 1]);
  });

  it("puts unknown keys after known ones and drops null rates", () => {
    const bars = toBars({ zeta: 1, high: 2, alpha: 3, low: null });
    expect(bars.map((b) => b.key)).toEqual(["high", "alpha", "zeta"]);
  });

  it("sorts dates by key and handles empty or all-zero input", () => {
    expect(toBars({ "2026-12-10": 1, "2026-12-09": 4 }, "key").map((b) => b.key)).toEqual(["2026-12-09", "2026-12-10"]);
    expect(toBars({})).toEqual([]);
    expect(toBars({ low: 0 })[0].share).toBe(0);
  });
});

describe("usageRows", () => {
  it("flattens scope, model and operation, busiest first", () => {
    const rows = usageRows(recorded.model_usage);
    expect(rows).toHaveLength(8);
    expect(rows[0]).toMatchObject({ scope: "/api/v1/policies", model: "gemini-embedding-2", operation: "embedding", invocations: 5 });
    expect(sumTokens(rows)).toEqual({ input: 7941 + 418, output: 1469 + 763 });
  });
});

describe("formatting", () => {
  it("treats a null cost as unknown, not zero", () => {
    expect(formatUsd(recorded.estimated_processing_usd)).toBe("Unknown");
    expect(formatUsd("0")).toBe("$0");
    expect(formatUsd("0.0004")).toBe("$0.000400");
    expect(formatUsd("1.5")).toBe("$1.50");
  });

  it("formats durations, rates and labels", () => {
    expect(formatMs(recorded.average_processing_ms)).toBe("1.75 s");
    expect(formatMs(250.4)).toBe("250 ms");
    expect(formatMs(null)).toBe("—");
    expect(formatPercent(0.25)).toBe("25%");
    expect(formatPercent(null)).toBe("—");
    expect(labelOf("fraud_review")).toBe("Fraud review");
    expect(labelOf("policy_keyword")).toBe("Policy keyword");
  });

  it("counts open reviews across priorities", () => {
    expect(openReviews(recorded.review_workload)).toBe(3);
    expect(openReviews({})).toBe(0);
  });
});

describe("usageCost and plural", () => {
  it("reports an all-unpriced row as unknown, never as zero", () => {
    expect(usageCost({ estimated_known_usd: "0", unpriced_calls: 5, invocations: 5 })).toBe("Unknown");
    expect(usageCost({ estimated_known_usd: "0.02", unpriced_calls: 1, invocations: 3 })).toBe("$0.02 + 1 unpriced");
    expect(usageCost({ estimated_known_usd: "0", unpriced_calls: 0, invocations: 1 })).toBe("$0");
  });

  it("pluralizes units", () => {
    expect(plural(1, "claim")).toBe("1 claim");
    expect(plural(2, "claim")).toBe("2 claims");
    expect(plural(0, "event")).toBe("0 events");
  });
});
