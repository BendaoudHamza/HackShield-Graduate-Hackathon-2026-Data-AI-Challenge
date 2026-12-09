"use server";

// Runs on the Next.js server: the bearer credential is added in lib/api.ts.
import { redirect } from "next/navigation";

import { createClaim, dataMode, startProcessing, uploadAttachments } from "@/lib/api";
import { buildClaimForm, checkFields, checkFiles, intakeError, type IntakeFields } from "@/lib/intake";

export interface IntakeState {
  status: "idle" | "error";
  message: string;
  fieldErrors?: Record<string, string>;
  claimId?: string; // set when the claim exists but a later step failed
}

const text = (form: FormData, key: string) => {
  const v = form.get(key);
  return typeof v === "string" ? v : "";
};

export async function submitIntake(_prev: IntakeState, form: FormData): Promise<IntakeState> {
  if (dataMode() === "mock") return { status: "error", message: intakeError("read_only") };

  const fields: IntakeFields = {
    claim_id: text(form, "claim_id").trim(),
    policy_id: text(form, "policy_id").trim(),
    incident_date: text(form, "incident_date"),
    incident_type: text(form, "incident_type"),
    incident_description: text(form, "incident_description"),
    incident_location: text(form, "incident_location"),
    estimated_amount_eur: text(form, "estimated_amount_eur"),
  };
  const fieldErrors = checkFields(fields, new Date().toISOString().slice(0, 10));
  // An empty file input still submits one nameless, empty entry.
  const files = form.getAll("files").filter((f): f is File => f instanceof File && f.size > 0 && f.name !== "");
  const fileErrors = checkFiles(files);
  if (Object.keys(fieldErrors).length || fileErrors.length) {
    return { status: "error", message: fileErrors.join(" ") || "Check the highlighted fields.", fieldErrors };
  }

  const created = await createClaim(fields.claim_id || null);
  if (!created.ok) return { status: "error", message: intakeError(created.reason) };
  const claimId = created.data.claim_id;

  const claimForm = new File([JSON.stringify(buildClaimForm(fields, claimId), null, 2)], "claim.json", {
    type: "application/json",
  });
  const uploaded = await uploadAttachments(claimId, [claimForm, ...files]);
  if (!uploaded.ok) {
    return {
      status: "error",
      message: `Claim ${claimId} was created, but its files were rejected: ${intakeError(uploaded.reason)}`,
      claimId,
    };
  }

  const job = await startProcessing(claimId);
  if (!job.ok) {
    return {
      status: "error",
      message: `Claim ${claimId} and its files were saved, but processing did not start: ${intakeError(job.reason)}`,
      claimId,
    };
  }
  redirect(`/claims/${encodeURIComponent(claimId)}?tab=timeline`);
}
