import { ClaimsList } from "@/admin/claims-list";

// The workspace renders in the browser only (see layout.tsx), so its pages cannot be checked as instant.
export const instant = false;

/** /admin/claims: every claim. */
export default function ClaimsPage() {
  return <ClaimsList />;
}
