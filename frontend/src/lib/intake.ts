// Pure helpers for the claim intake portal. Limits mirror backend/claimshield/intake.py,
// which remains the authority: it validates every file again before storage.

export const MAX_FILE_BYTES = 8 * 1024 * 1024;
export const MAX_REQUEST_BYTES = 32 * 1024 * 1024;
export const MAX_FILES = 10;
export const MAX_RECORDING_SECONDS = 120; // the audio agent accepts 1–300 s

// Media types the intake endpoint accepts, by evidence source.
export const ACCEPTED_MEDIA: Record<string, "pdf" | "image" | "audio"> = {
  "application/pdf": "pdf",
  "text/plain": "pdf",
  "image/jpeg": "image",
  "image/png": "image",
  "image/webp": "image",
  "audio/wav": "audio",
  "audio/x-wav": "audio",
  "audio/mpeg": "audio",
  "audio/mp4": "audio",
  "audio/ogg": "audio",
  "audio/webm": "audio",
};
export const ACCEPT_ATTRIBUTE = [...Object.keys(ACCEPTED_MEDIA), ".txt", ".pdf"].join(",");

export const INCIDENT_TYPES = [
  { value: "collision", label: "Collision" },
  { value: "mechanical_failure", label: "Mechanical failure" },
  { value: "theft", label: "Theft" },
  { value: "glass", label: "Glass breakage" },
  { value: "other", label: "Other" },
] as const;

const CLAIM_ID = /^[A-Za-z0-9_-]{1,128}$/;
const POLICY_ID = /^[A-Za-z0-9_-]{1,64}$/;
const MAX_TEXT = 1500;

export interface IntakeFields {
  claim_id: string; // optional: the backend generates one when empty
  policy_id: string;
  incident_date: string; // YYYY-MM-DD
  incident_type: string;
  incident_description: string; // kept in the customer's own language
  incident_location: string;
  estimated_amount_eur: string;
}

export interface FileInfo {
  name: string;
  type: string;
  size: number;
}

export function baseMedia(type: string): string {
  return type.split(";")[0].trim().toLowerCase();
}

// Browsers report an empty type for some extensions; fall back on the extension for text.
export function mediaOf(file: FileInfo): string {
  const media = baseMedia(file.type);
  if (media) return media;
  return file.name.toLowerCase().endsWith(".txt") ? "text/plain" : "";
}

export function checkFields(f: IntakeFields, today: string): Record<string, string> {
  const errors: Record<string, string> = {};
  if (f.claim_id && !CLAIM_ID.test(f.claim_id)) errors.claim_id = "Use letters, digits, hyphen or underscore (up to 128).";
  if (!POLICY_ID.test(f.policy_id)) errors.policy_id = "Enter the policy number (letters, digits, hyphen or underscore).";
  if (!/^\d{4}-\d{2}-\d{2}$/.test(f.incident_date) || Number.isNaN(Date.parse(f.incident_date))) {
    errors.incident_date = "Enter the incident date.";
  } else if (f.incident_date > today) {
    errors.incident_date = "The incident date cannot be in the future.";
  }
  if (!INCIDENT_TYPES.some((t) => t.value === f.incident_type)) errors.incident_type = "Choose the incident type.";
  const description = f.incident_description.trim();
  if (!description) errors.incident_description = "Describe what happened.";
  else if (description.length > MAX_TEXT) errors.incident_description = "Keep the description under 1,500 characters.";
  if (f.incident_location.trim().length > 200) errors.incident_location = "Keep the location under 200 characters.";
  if (f.estimated_amount_eur.trim()) {
    const n = Number(f.estimated_amount_eur);
    if (!Number.isFinite(n) || n < 0 || n > 1_000_000) errors.estimated_amount_eur = "Enter an amount in euros, or leave it empty.";
  }
  return errors;
}

export function checkFiles(files: FileInfo[]): string[] {
  const errors: string[] = [];
  if (files.length > MAX_FILES) errors.push(`Attach at most ${MAX_FILES} files.`);
  let total = 0;
  for (const file of files) {
    total += file.size;
    if (!ACCEPTED_MEDIA[mediaOf(file)]) errors.push(`${file.name}: unsupported file type.`);
    if (file.size === 0) errors.push(`${file.name}: the file is empty.`);
    if (file.size > MAX_FILE_BYTES) errors.push(`${file.name}: larger than 8 MB.`);
  }
  // Leave room for the generated claim form inside the request limit.
  if (total > MAX_REQUEST_BYTES - 64 * 1024) errors.push("All files together must stay under 32 MB.");
  return errors;
}

// The claim form uses the synthetic dataset layout read by the form agent
// (backend/extractors/form.py). Values are the declarant's own words, unmodified.
export function buildClaimForm(f: IntakeFields, claimId: string): Record<string, unknown> {
  const incident: Record<string, string> = {
    date: f.incident_date,
    type: f.incident_type,
    description: f.incident_description.trim(),
  };
  if (f.incident_location.trim()) incident.location = f.incident_location.trim();
  const form: Record<string, unknown> = {
    claim_id: claimId,
    policy_id: f.policy_id.trim(),
    incident,
    reported_by: "policyholder",
  };
  if (f.estimated_amount_eur.trim()) form.estimated_amount_eur = Number(f.estimated_amount_eur);
  return form;
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export const INTAKE_ERRORS: Record<string, string> = {
  claim_exists: "A claim with this ID already exists. Choose another ID or leave it empty.",
  read_only: "Mock mode is read-only. Connect a backend to submit claims.",
  forbidden: "The frontend server's credential cannot create claims (global reviewer scope is required).",
  unavailable: "The backend is unavailable. Try again later.",
  unsupported_media_type: "One of the files has an unsupported type.",
  attachment_too_large: "One of the files is larger than 8 MB.",
  request_too_large: "The files together are larger than 32 MB.",
  empty_attachment: "One of the files is empty.",
  invalid_filename: "One of the file names is not accepted. Rename it and try again.",
  invalid_attachment_content: "A file's content is not valid for its type (for example a corrupt PDF or image).",
  media_type_mismatch: "A file's extension does not match its content type.",
  processing_manifest_sealed: "This claim is already being processed.",
};

export function intakeError(reason: string): string {
  return INTAKE_ERRORS[reason] ?? `The backend rejected the claim (${reason}).`;
}
