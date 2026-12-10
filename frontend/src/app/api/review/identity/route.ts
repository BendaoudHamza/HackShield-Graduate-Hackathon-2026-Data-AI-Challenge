import { REVIEWER_ID } from "@/lib/review-identity";

/** Tells the browser under which identity the server records review actions. Never returns the token. */
export async function GET() {
  return Response.json(
    { reviewer_id: REVIEWER_ID, configured: Boolean(process.env.REVIEW_API_TOKEN) },
    { headers: { "cache-control": "no-store" } },
  );
}
