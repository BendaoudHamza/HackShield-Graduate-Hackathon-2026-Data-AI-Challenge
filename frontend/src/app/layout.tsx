import type { Metadata } from "next";
import { Fragment_Mono, Source_Sans_3, Source_Serif_4 } from "next/font/google";
import { AppShell } from "@/components/app-shell";
import { Providers } from "@/components/providers";
import { THEME_INIT_SCRIPT } from "@/components/theme-toggle";
import "./globals.css";

// Codes typographiques d'axa.ma : titres serif (Publico → Source Serif 4), texte Source Sans ; Fragment Mono pour la télémétrie
const sourceSerif = Source_Serif_4({ variable: "--font-source-serif", subsets: ["latin"], weight: ["400", "600", "700"] });
const sourceSans = Source_Sans_3({ variable: "--font-source-sans", subsets: ["latin"], weight: ["400", "500", "600", "700"] });
const fragmentMono = Fragment_Mono({ variable: "--font-fragment-mono", subsets: ["latin"], weight: "400" });

export const metadata: Metadata = {
  title: { default: "VeriClaim AI — DeepVision", template: "%s · VeriClaim AI" },
  description: "Instruction traçable des sinistres automobiles : chaque décision renvoie à ses preuves.",
  robots: { index: false, follow: false },
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="fr" className={`${sourceSerif.variable} ${sourceSans.variable} ${fragmentMono.variable}`} suppressHydrationWarning>
      <head>
        {/* applies the saved theme before the first paint */}
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} />
      </head>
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
