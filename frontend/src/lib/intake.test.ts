import { describe, expect, it } from "vitest";

import { MAX_FILE_BYTES, buildClaimForm, checkFields, checkFiles, intakeError, mediaOf, type IntakeFields } from "./intake";

const fields = (over: Partial<IntakeFields> = {}): IntakeFields => ({
  claim_id: "",
  policy_id: "POL-SYN-AUTO-001",
  incident_date: "2026-11-17",
  incident_type: "collision",
  incident_description: "  Choc latéral en se garant.  ",
  incident_location: "",
  estimated_amount_eur: "1850",
  ...over,
});
const TODAY = "2026-12-09";

describe("checkFields", () => {
  it("accepts a complete declaration", () => {
    expect(checkFields(fields(), TODAY)).toEqual({});
  });

  it("flags each invalid field", () => {
    const errors = checkFields(
      fields({
        claim_id: "../x",
        policy_id: "",
        incident_date: "2027-01-01",
        incident_type: "meteor",
        incident_description: " ",
        estimated_amount_eur: "-5",
      }),
      TODAY,
    );
    expect(Object.keys(errors).sort()).toEqual([
      "claim_id",
      "estimated_amount_eur",
      "incident_date",
      "incident_description",
      "incident_type",
      "policy_id",
    ]);
    expect(errors.incident_date).toMatch(/future/);
  });

  it("treats the amount as optional", () => {
    expect(checkFields(fields({ estimated_amount_eur: "" }), TODAY)).toEqual({});
  });
});

describe("checkFiles", () => {
  const file = (name: string, type: string, size = 1000) => ({ name, type, size });

  it("accepts photos, estimates and recordings", () => {
    expect(
      checkFiles([file("a.jpg", "image/jpeg"), file("e.pdf", "application/pdf"), file("v.webm", "audio/webm;codecs=opus")]),
    ).toEqual([]);
  });

  it("rejects unsupported, empty, oversize and too many files", () => {
    expect(checkFiles([file("x.exe", "application/x-msdownload")])).toEqual(["x.exe: unsupported file type."]);
    expect(checkFiles([file("e.pdf", "application/pdf", 0)])).toEqual(["e.pdf: the file is empty."]);
    expect(checkFiles([file("big.png", "image/png", MAX_FILE_BYTES + 1)])).toEqual(["big.png: larger than 8 MB."]);
    expect(checkFiles(Array.from({ length: 11 }, (_, i) => file(`${i}.png`, "image/png")))[0]).toMatch(/at most 10/);
    expect(checkFiles(Array.from({ length: 5 }, (_, i) => file(`${i}.png`, "image/png", MAX_FILE_BYTES)))).toContain(
      "All files together must stay under 32 MB.",
    );
  });

  it("falls back on the extension for text files without a type", () => {
    expect(mediaOf(file("estimate.txt", ""))).toBe("text/plain");
    expect(mediaOf(file("blob", ""))).toBe("");
  });
});

describe("buildClaimForm", () => {
  it("uses the layout read by the form agent and keeps the declarant's words", () => {
    expect(buildClaimForm(fields({ incident_location: " Rabat " }), "CLM-NEW-1")).toEqual({
      claim_id: "CLM-NEW-1",
      policy_id: "POL-SYN-AUTO-001",
      incident: { date: "2026-11-17", type: "collision", description: "Choc latéral en se garant.", location: "Rabat" },
      estimated_amount_eur: 1850,
      reported_by: "policyholder",
    });
  });

  it("omits empty optional fields", () => {
    const form = buildClaimForm(fields({ estimated_amount_eur: "" }), "c1");
    expect(form).not.toHaveProperty("estimated_amount_eur");
    expect(form.incident).not.toHaveProperty("location");
  });

  it("explains backend reasons", () => {
    expect(intakeError("claim_exists")).toMatch(/already exists/);
    expect(intakeError("new_reason")).toBe("The backend rejected the claim (new_reason).");
  });
});
