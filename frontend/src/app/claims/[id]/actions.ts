"use server";

// Runs on the Next.js server. The investigator credential is added in lib/api.ts
// and never reaches the browser.
import { revalidatePath } from "next/cache";

import { submitReview } from "@/lib/api";
import { parseReview, reviewError } from "@/lib/review";

export interface ReviewFormState {
  status: "idle" | "error" | "submitted";
  message: string;
  version?: number;
}

export async function reviewClaim(claimId: string, _prev: ReviewFormState, form: FormData): Promise<ReviewFormState> {
  const parsed = parseReview({
    expected_version: form.get("expected_version"),
    action: form.get("action"),
    justification: form.get("justification"),
    citations: form.getAll("citations"),
    requested_fields: form.getAll("requested_fields"),
  });
  if (!parsed.ok) return { status: "error", message: reviewError(parsed.error) };

  const result = await submitReview(claimId, parsed.value);
  // Reload on success, and on a version conflict so the intervening action is shown.
  if (result.ok || result.reason === "decision_version_conflict") {
    revalidatePath(`/claims/${encodeURIComponent(claimId)}`);
  }
  if (!result.ok) return { status: "error", message: reviewError(result.reason) };
  return {
    status: "submitted",
    message: `Recorded as version ${result.data.version} by ${result.data.actor ?? "reviewer"}.`,
    version: result.data.version,
  };
}
