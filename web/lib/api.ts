// Contract with the FastAPI server. Adjust these names if the agreed contract differs.
export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
export const CLAIMS_PATH = "/claims";

export type SubmitResponse = {
  claim_id: string;
  status: string;
  message?: string;
};

export type SubmitInput = {
  claimId: string;
  claimForm: File;
  images: File[];
  documents: File[];
};

export async function submitClaim(input: SubmitInput): Promise<SubmitResponse> {
  const body = new FormData();
  body.append("claim_id", input.claimId);
  body.append("claim_form", input.claimForm);
  for (const file of input.images) body.append("images", file);
  for (const file of input.documents) body.append("documents", file);

  const res = await fetch(`${API_URL}${CLAIMS_PATH}`, { method: "POST", body });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(`Server returned ${res.status}${text ? `: ${text}` : ""}`);
  }
  return (await res.json()) as SubmitResponse;
}
