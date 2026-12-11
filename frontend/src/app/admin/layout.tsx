import type { Metadata } from "next";
import { Suspense } from "react";

import { AdminShell } from "@/admin/shell";

// Next.js checks in development that a navigation can show its page at once from the server. The workspace waits
// for the browser to confirm the session with the API, so the layout and every page opt out.
export const instant = false;

export const metadata: Metadata = {
  title: "VeriClaim · Insurer workspace",
  description: "Claims, evidence, policies and general conditions, for the insurer's staff.",
};

/** Every /admin page: the workspace frame, rendered in the browser once the API confirms the session. */
export default function AdminLayout({ children }: LayoutProps<"/admin">) {
  return (
    <div className="admin min-h-screen">
      <Suspense fallback={<div className="min-h-screen bg-paper" />}>
        <AdminShell>{children}</AdminShell>
      </Suspense>
    </div>
  );
}
