import type { Metadata } from "next";
import { Inter, Source_Serif_4 } from "next/font/google";

import "./globals.css";

// Source Serif for the big headings, Inter for everything else (body, labels, inputs, buttons).
const body = Inter({ variable: "--font-body", subsets: ["latin"], display: "swap" });
const display = Source_Serif_4({ variable: "--font-display", subsets: ["latin"], display: "swap", weight: ["500", "600"] });

export const metadata: Metadata = {
  title: "VeriClaim · Declare a car claim",
  description: "Declare a car claim in a few minutes: your policy, what happened, photos and documents.",
};

/** The HTML page around every screen: the two fonts and the global styles. */
export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${body.variable} ${display.variable} h-full antialiased`}>
      <body className="min-h-full font-sans text-[16px] leading-normal">{children}</body>
    </html>
  );
}
