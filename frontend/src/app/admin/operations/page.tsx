import { OperationsPage } from "@/admin/operations-page";

// The workspace renders in the browser only (see layout.tsx), so its pages cannot be checked as instant.
export const instant = false;

/** /admin/operations: how the agents are running, and the demo reset. */
export default function Operations() {
  return <OperationsPage />;
}
