import { describe, expect, it } from "vitest";

import { abstained, chatError, clauseText, direction, modeLabel } from "./chat";

describe("chat helpers", () => {
  it("renders Arabic right to left and other languages left to right", () => {
    expect(direction("ar")).toBe("rtl");
    expect(direction("fr")).toBe("ltr");
    expect(direction("en")).toBe("ltr");
  });

  it("detects an abstention from the topic or the absence of citations", () => {
    expect(abstained({ topic: "unsupported", citations: [] })).toBe(true);
    expect(abstained({ topic: "financials", citations: [] })).toBe(true);
    expect(abstained({ topic: "financials", citations: ["ev-1"] })).toBe(false);
  });

  it("drops Markdown heading markers from clause quotes but keeps the wording", () => {
    expect(clauseText("## Clause C-01 - Collision damage\nCollision damage is covered.")).toBe(
      "Clause C-01 - Collision damage\nCollision damage is covered.",
    );
    expect(clauseText("Fees # 2 apply")).toBe("Fees # 2 apply");
  });

  it("labels generation modes and explains errors", () => {
    expect(modeLabel("provider_fallback")).toMatch(/fallback/);
    expect(modeLabel("custom")).toBe("custom");
    expect(chatError("question_length")).toMatch(/1,000/);
    expect(chatError("x")).toBe("The question was not answered (x).");
  });
});
