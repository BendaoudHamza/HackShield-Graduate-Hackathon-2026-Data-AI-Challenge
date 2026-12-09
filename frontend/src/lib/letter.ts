// Customer letter and additional-evidence helpers. Pure and unit-tested.
import { INTAKE_ERRORS } from "./intake";
import type { ChatLanguage } from "./types";

export const LETTER_LANGUAGES: { value: ChatLanguage; label: string }[] = [
  { value: "en", label: "English" },
  { value: "fr", label: "Français" },
  { value: "ar", label: "العربية" },
];

export const CATEGORY_LABELS: Record<string, string> = {
  covered: "Approval",
  not_covered: "Decline",
  missing: "Request for documents",
  investigation: "Under investigation",
};

export function isLanguage(v: unknown): v is ChatLanguage {
  return v === "en" || v === "fr" || v === "ar";
}

export function letterFilename(claimId: string, version: number, language: ChatLanguage): string {
  return `${claimId.replace(/[^A-Za-z0-9_-]/g, "_")}-v${version}-${language}.txt`;
}

const ERRORS: Record<string, string> = {
  read_only: "Mock mode has a recorded English letter only. Connect a backend for other languages.",
  not_assessed: "Mock mode has a recorded English letter only. Connect a backend for other languages.",
  decision_version_missing: "This claim has no decision yet.",
  forbidden: "The frontend server's credential cannot read this claim.",
  unavailable: "The letter service is unavailable. Try again later.",
  invalid: "Invalid request.",
  // Additional evidence (POST /reprocess)
  no_files: "Attach at least one file.",
  decision_version_conflict: "The claim changed since this page loaded. Reload it, then add the files again.",
  processing_in_progress: "The claim is already being processed. Wait for it to finish.",
  reviewer_permission_required: "Your credential cannot add evidence to this claim.",
};

export function letterError(reason: string): string {
  // File rejections share their wording with the intake portal.
  return ERRORS[reason] ?? INTAKE_ERRORS[reason] ?? `The request was rejected (${reason}).`;
}
