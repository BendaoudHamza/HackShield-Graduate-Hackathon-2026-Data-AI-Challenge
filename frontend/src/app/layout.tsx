import type { Metadata } from "next";
import { Commissioner, Fragment_Mono, Mona_Sans } from "next/font/google";
import { AppShell } from "@/components/app-shell";
import { Providers } from "@/components/providers";
import "./globals.css";

// Typographie du prototype Stitch : Mona Sans (titres), Commissioner (texte), Fragment Mono (références, montants, scores)
const mona = Mona_Sans({ variable: "--font-mona", subsets: ["latin"], weight: ["600", "700"] });
const commissioner = Commissioner({ variable: "--font-commissioner", subsets: ["latin"], weight: ["400", "500", "600", "700"] });
const fragmentMono = Fragment_Mono({ variable: "--font-fragment-mono", subsets: ["latin"], weight: "400" });

export const metadata: Metadata = {
  title: { default: "VeriClaim AI — DeepVision", template: "%s · VeriClaim AI" },
  description: "Instruction traçable des sinistres automobiles : chaque décision renvoie à ses preuves.",
  robots: { index: false, follow: false },
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="fr" className={`${mona.variable} ${commissioner.variable} ${fragmentMono.variable}`}>
      <body>
        <a
          href="#contenu"
          className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-md focus:bg-panel focus:px-3 focus:py-2"
        >
          Aller au contenu
        </a>
        <Providers>
          <AppShell>{children}</AppShell>
        </Providers>
      </body>
    </html>
  );
}
