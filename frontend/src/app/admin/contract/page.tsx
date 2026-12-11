import { ContractPage } from "@/admin/contract-page";

// The workspace renders in the browser only (see layout.tsx), so its pages cannot be checked as instant.
export const instant = false;

/** /admin/contract: the general conditions, version by version. */
export default function Contract() {
  return <ContractPage />;
}
