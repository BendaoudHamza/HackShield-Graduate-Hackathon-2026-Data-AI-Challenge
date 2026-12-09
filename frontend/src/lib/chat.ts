// Presentation helpers for the investigator chat. Pure and unit-tested.
import type { ChatLanguage, ChatResponse } from "./types";

export const CHAT_LANGUAGES: { value: "" | ChatLanguage; label: string }[] = [
  { value: "", label: "Detect" },
  { value: "en", label: "English" },
  { value: "fr", label: "Français" },
  { value: "ar", label: "العربية" },
];

export const MODE_LABELS: Record<string, string> = {
  offline: "Offline router",
  gemini: "Gemini topic selection",
  provider_fallback: "Offline fallback (Gemini unavailable)",
  model_output_rejected: "Model answer rejected by citation check",
};

export function modeLabel(mode: string): string {
  return MODE_LABELS[mode] ?? mode;
}

export function direction(language: ChatLanguage | string): "rtl" | "ltr" {
  return language === "ar" ? "rtl" : "ltr";
}

// An unsupported topic carries no citation: the assistant abstained.
export function abstained(r: Pick<ChatResponse, "topic" | "citations">): boolean {
  return r.topic === "unsupported" || r.citations.length === 0;
}

const CHAT_ERRORS: Record<string, string> = {
  question_length: "Ask a question of 1 to 1,000 characters.",
  read_only: "Mock mode shows a recorded exchange. Connect a backend to ask questions.",
  forbidden: "The frontend server's credential cannot read this claim.",
  claim_unavailable: "This claim is outside your access scope.",
  decision_version_missing: "This claim has no decision yet. Ask again after processing.",
  unavailable: "The assistant is unavailable. Try again later.",
};

export function chatError(reason: string): string {
  return CHAT_ERRORS[reason] ?? `The question was not answered (${reason}).`;
}

// Clause excerpts are quoted from the Markdown contract. Drop the heading markers
// only; the wording itself is shown unchanged.
export function clauseText(text: string): string {
  return text.replace(/^\s*#{1,6}\s+/gm, "");
}
