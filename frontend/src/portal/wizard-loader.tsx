"use client";

import dynamic from "next/dynamic";

// The wizard reads the saved draft from localStorage on its first render, so it only runs in the browser.
const ClaimWizard = dynamic(() => import("./wizard"), {
  ssr: false,
  loading: () => <div className="min-h-screen bg-[#f7f8fa]" />,
});

/**
 * Show the portal. It is loaded only in the browser, because it reads the saved draft on its first render.
 */
export function WizardLoader() {
  return <ClaimWizard />;
}
