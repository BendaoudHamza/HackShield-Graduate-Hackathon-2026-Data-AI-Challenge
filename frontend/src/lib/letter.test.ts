import { describe, expect, it } from "vitest";

import { isLanguage, letterError, letterFilename } from "./letter";

describe("letter helpers", () => {
  it("accepts only the supported letter languages", () => {
    expect(["en", "fr", "ar"].every(isLanguage)).toBe(true);
    expect(isLanguage("es")).toBe(false);
    expect(isLanguage(undefined)).toBe(false);
  });

  it("builds a safe download name with the decision version", () => {
    expect(letterFilename("CLM-SYN-001", 2, "fr")).toBe("CLM-SYN-001-v2-fr.txt");
    expect(letterFilename("a/b\\c", 1, "en")).toBe("a_b_c-v1-en.txt");
  });

  it("explains reprocessing and file errors", () => {
    expect(letterError("decision_version_conflict")).toMatch(/Reload/);
    expect(letterError("attachment_too_large")).toMatch(/8 MB/);
    expect(letterError("x")).toBe("The request was rejected (x).");
  });
});
