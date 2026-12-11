import { PoliciesPage } from "@/admin/policies-page";

// The workspace renders in the browser only (see layout.tsx), so its pages cannot be checked as instant.
export const instant = false;

/** /admin/policies: the customers' policies. */
export default function Policies() {
  return <PoliciesPage />;
}
