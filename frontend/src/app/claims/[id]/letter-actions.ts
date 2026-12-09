"use server";

// Server-side only: the credential is added in lib/api.ts.
import { redirect } from "next/navigation";

import { getLetter, reprocessClaim } from "@/lib/api";
import { checkFiles } from "@/lib/intake";
import { isLanguage, letterError } from "@/lib/letter";
import type { CustomerLetter } from "@/lib/types";

export type LetterResult = { ok: true; letter: CustomerLetter } | { ok: false; message: string };

export async function renderLetter(claimId: string, language: string): Promise<LetterResult> {
  if (!isLanguage(language)) return { ok: false, message: letterError("invalid") };
  const res = await getLetter(claimId, language);
  return res.ok ? { ok: true, letter: res.data } : { ok: false, message: letterError(res.reason) };
}

export interface EvidenceState {
  status: "idle" | "error";
  message: string;
}

export async function addEvidence(claimId: string, _prev: EvidenceState, form: FormData): Promise<EvidenceState> {
  const version = Number(form.get("expected_version"));
  const files = form.getAll("files").filter((f): f is File => f instanceof File && f.size > 0 && f.name !== "");
  if (files.length === 0) return { status: "error", message: letterError("no_files") };
  const problems = checkFiles(files);
  if (problems.length) return { status: "error", message: problems.join(" ") };
  const res = await reprocessClaim(claimId, version, files);
  if (!res.ok) return { status: "error", message: letterError(res.reason) };
  redirect(`/claims/${encodeURIComponent(claimId)}?tab=timeline`);
}
