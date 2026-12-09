import { redirect } from "next/navigation";

// Target of the "Open a claim" form: /claims?id=XYZ -> /claims/XYZ
export default async function OpenClaim({ searchParams }: { searchParams: Promise<{ id?: string }> }) {
  const { id } = await searchParams;
  const claimId = id?.trim();
  redirect(claimId ? `/claims/${encodeURIComponent(claimId)}` : "/");
}
