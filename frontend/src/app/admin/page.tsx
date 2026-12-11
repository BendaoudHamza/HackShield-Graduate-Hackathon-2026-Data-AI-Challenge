import { RolePicker } from "@/admin/role-picker";

// The workspace renders in the browser only (see layout.tsx), so its pages cannot be checked as instant.
export const instant = false;

/** /admin: choose a role. */
export default function AdminHome() {
  return <RolePicker />;
}
