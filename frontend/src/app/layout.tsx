import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import Link from "next/link";
import { ShieldCheck } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { dataMode } from "@/lib/api";

import "./globals.css";

const sans = Geist({ variable: "--font-sans", subsets: ["latin"] });
const mono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

// Read BACKEND_URL at request time, not at build time.
export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "ClaimShield AI",
  description: "Traceable multimodal auto claim review (synthetic data only).",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  const mode = dataMode();
  return (
    <html lang="en">
      <body className={`${sans.variable} ${mono.variable} min-h-screen bg-background font-sans antialiased`}>
        <header className="border-b print:hidden">
          <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-3">
            <Link href="/" className="flex items-center gap-2 font-semibold">
              <ShieldCheck className="size-5 text-primary" aria-hidden />
              ClaimShield AI
            </Link>
            <nav className="flex items-center gap-4 text-sm">
              <Link href="/" className="text-muted-foreground hover:text-foreground">Claims</Link>
              <Link href="/intake" className="text-muted-foreground hover:text-foreground">New claim</Link>
              <Link href="/analytics" className="text-muted-foreground hover:text-foreground">Analytics</Link>
              <Badge variant={mode === "mock" ? "secondary" : "default"}>
                {mode === "mock" ? "Mock data" : "Live backend"}
              </Badge>
            </nav>
          </div>
        </header>
        <main className="mx-auto max-w-6xl px-6 py-8 print:max-w-none print:p-0">{children}</main>
      </body>
    </html>
  );
}
