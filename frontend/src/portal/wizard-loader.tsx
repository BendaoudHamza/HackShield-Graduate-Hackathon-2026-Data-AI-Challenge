"use client";

import dynamic from "next/dynamic";

// The portal reads the saved draft (and the tracking page the ?ref= of its link) on the first render, so both
// only run in the browser.
const ClaimWizard = dynamic(() => import("./wizard"), {
  ssr: false,
  loading: () => <div className="min-h-screen bg-paper" />,
});
const HomePage = dynamic(() => import("./home"), {
  ssr: false,
  loading: () => <div className="min-h-screen bg-paper" />,
});
const TrackPage = dynamic(() => import("./track"), {
  ssr: false,
  loading: () => <div className="min-h-screen bg-paper" />,
});

/** Show the portal. It is loaded only in the browser, because it reads the saved draft on its first render. */
export function WizardLoader() {
  return <ClaimWizard />;
}

/** Show the home page, in the browser only (it reads the saved language). */
export function HomeLoader() {
  return <HomePage />;
}

/** Show the 'Track my claim' page, in the browser only. */
export function TrackLoader() {
  return <TrackPage />;
}
