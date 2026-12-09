"use server";

// Runs on the Next.js server; the credential and the backend URL never reach the browser.
import { askChat } from "@/lib/api";
import type { ChatLanguage, ChatResponse } from "@/lib/types";

const LANGUAGES: ChatLanguage[] = ["en", "fr", "ar"];
const MAX_QUESTION = 1000;

export type AskResult = { ok: true; response: ChatResponse } | { ok: false; reason: string };

export async function askQuestion(claimId: string, question: string, language: string): Promise<AskResult> {
  const q = typeof question === "string" ? question.trim() : "";
  if (!q || q.length > MAX_QUESTION) return { ok: false, reason: "question_length" };
  const lang = LANGUAGES.find((l) => l === language) ?? null; // anything else: let the backend detect it
  const res = await askChat(claimId, q, lang);
  return res.ok ? { ok: true, response: res.data } : { ok: false, reason: res.reason };
}
