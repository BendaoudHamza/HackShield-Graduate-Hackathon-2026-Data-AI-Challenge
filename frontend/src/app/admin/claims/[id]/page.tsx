import { ClaimPage } from "@/admin/claim-page";

// The workspace renders in the browser only (see layout.tsx), so its pages cannot be checked as instant.
export const instant = false;

/** /admin/claims/<claim id>: one claim and everything found about it. The id is read in the browser. */
export default function OneClaimPage() {
  return <ClaimPage />;
}
