"use client";

import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { AudioLines, FileSearch, FilePlus2, FlaskConical, Gauge, ImageIcon, ListChecks, Menu, RadioTower, ScanEye, ShieldAlert, UserCheck, X, type LucideIcon } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { Status } from "@/components/status";
import { ThemeToggle } from "@/components/theme-toggle";
import { api, multimodal } from "@/lib/api/client";

type CountKey = "claims" | "reviews";
type NavItem = { href: string; label: string; icon: LucideIcon; count?: CountKey };

const NAV: { group: string; items: NavItem[] }[] = [
  {
    group: "Dossiers",
    items: [
      { href: "/", label: "Vue d'ensemble", icon: Gauge },
      { href: "/claims", label: "Tous les dossiers", icon: ListChecks, count: "claims" },
      { href: "/claims/new", label: "Déclarer un sinistre", icon: FilePlus2 },
    ],
  },
  {
    group: "Laboratoires IA",
    items: [
      { href: "/lab/vision", label: "Analyse visuelle", icon: ImageIcon },
      { href: "/lab/document", label: "Analyse documentaire", icon: FileSearch },
      { href: "/lab/audio", label: "Analyse vocale", icon: AudioLines },
    ],
  },
  {
    group: "Expertise et contrôle",
    items: [
      { href: "/review", label: "Revue humaine", icon: UserCheck, count: "reviews" },
      { href: "/fraud", label: "Signaux de risque", icon: ShieldAlert },
      { href: "/command", label: "Centre de contrôle", icon: RadioTower },
      { href: "/lab/evaluation", label: "Évaluation", icon: FlaskConical },
    ],
  },
];

function isActive(pathname: string, href: string) {
  if (href === "/") return pathname === "/";
  if (href === "/claims") return pathname === "/claims" || (pathname.startsWith("/claims/") && pathname !== "/claims/new");
  return pathname.startsWith(href);
}

/** Same query keys as the dashboard: one shared cache, no extra requests. Counts only when the API answers. */
function useShellData() {
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, refetchInterval: 15_000, retry: false });
  const caps = useQuery({ queryKey: ["mm-caps"], queryFn: multimodal.capabilities, retry: false });
  const claims = useQuery({ queryKey: ["claims"], queryFn: api.listClaims, retry: false, enabled: health.isSuccess });
  const reviews = useQuery({ queryKey: ["reviews"], queryFn: api.pendingReviews, retry: false, enabled: health.isSuccess });
  const counts: Record<CountKey, number | undefined> = { claims: claims.data?.length, reviews: reviews.data?.length };
  return { health, caps, counts };
}

type ShellData = ReturnType<typeof useShellData>;

function SystemStatus({ d }: { d: ShellData }) {
  const rows: [string, { isPending: boolean; isSuccess: boolean }][] = [
    ["API de décision", d.health],
    ["Analyse multimodale", d.caps],
  ];
  return (
    <section aria-label="État du système" className="rounded-[var(--radius-panel)] border border-line-strong/60 bg-paper p-3">
      <p className="mb-2 font-mono text-[0.65rem] uppercase tracking-[0.12em] text-ink-faint">État des moteurs IA</p>
      <ul className="space-y-2">
        {rows.map(([label, q]) => (
          <li key={label} className="flex items-center justify-between gap-2 text-xs text-ink-soft">
            <span className="truncate">{label}</span>
            <Status variant={q.isPending ? "checking" : q.isSuccess ? "live" : "down"} className="px-2 py-0.5 text-[0.68rem]">
              {q.isPending ? "…" : q.isSuccess ? "en ligne" : "hors ligne"}
            </Status>
          </li>
        ))}
      </ul>
    </section>
  );
}

function NavLinks({ pathname, counts, onNavigate }: { pathname: string; counts: Record<CountKey, number | undefined>; onNavigate: () => void }) {
  return (
    <nav aria-label="Navigation principale" className="flex flex-col gap-5">
      {NAV.map((g) => (
        <div key={g.group}>
          <p className="mb-1.5 px-3 font-mono text-[0.65rem] uppercase tracking-[0.12em] text-ink-faint">{g.group}</p>
          <ul className="space-y-0.5">
            {g.items.map(({ href, label, icon: Icon, count }) => {
              const active = isActive(pathname, href);
              const n = count ? counts[count] : undefined;
              return (
                <li key={href}>
                  <Link
                    href={href}
                    onClick={onNavigate}
                    aria-current={active ? "page" : undefined}
                    className={clsx(
                      "group relative flex items-center gap-3 rounded-[10px] border px-2.5 py-2 text-[0.84rem] font-medium transition-colors duration-150",
                      active
                        ? "border-evidence/35 bg-evidence-tint text-ink shadow-[0_0_20px_-8px_rgb(34_211_238/60%)]"
                        : "border-transparent text-ink-soft hover:bg-paper hover:text-axa",
                    )}
                  >
                    <span
                      aria-hidden
                      className={clsx(
                        "absolute inset-y-1.5 left-0 w-[3px] rounded-full",
                        active ? "bg-evidence shadow-[0_0_10px_rgb(34_211_238/80%)]" : "bg-transparent",
                      )}
                    />
                    <span
                      aria-hidden
                      className={clsx(
                        "grid size-7 shrink-0 place-items-center rounded-md border transition-colors",
                        active
                          ? "border-evidence/40 bg-night text-evidence"
                          : "border-line bg-paper text-ink-faint group-hover:text-ink",
                      )}
                    >
                      <Icon className="size-[15px]" />
                    </span>
                    <span className="min-w-0 flex-1 truncate">{label}</span>
                    {n !== undefined && n > 0 && (
                      <span
                        className={clsx(
                          "rounded-full px-1.5 py-px font-mono text-[0.68rem] tabular-nums",
                          count === "reviews" ? "bg-axa-red text-white" : "bg-paper text-ink-soft",
                        )}
                      >
                        {n}
                        <span className="sr-only">{count === "reviews" ? " en attente" : " dossiers"}</span>
                      </span>
                    )}
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </nav>
  );
}

function Brand() {
  return (
    <Link href="/" className="flex items-center gap-3 rounded-lg px-2 py-1">
      <span
        aria-hidden
        className="relative grid size-10 shrink-0 place-items-center overflow-hidden rounded-[10px] border border-evidence/30 bg-axa shadow-[0_0_20px_-6px_rgb(34_211_238/70%)]"
      >
        <ScanEye className="size-[18px] text-white" />
        <span className="absolute right-0 top-0 size-2.5 bg-axa-red" />
      </span>
      <span className="min-w-0">
        <span className="block font-[family-name:var(--font-display)] text-[1.05rem] font-semibold leading-tight text-ink">VeriClaim AI</span>
        <span className="block font-mono text-[0.66rem] uppercase tracking-[0.12em] text-evidence">DeepVision</span>
      </span>
    </Link>
  );
}

/** Context of the project, not product branding: this is a hackathon prototype. */
function HackathonCredit() {
  return (
    <div className="flex items-center gap-3 rounded-[var(--radius-panel)] border border-line-strong/60 bg-paper p-3">
      <Image src="/axa-logo.png" alt="AXA" width={30} height={30} className="shrink-0 rounded-[4px]" />
      <p className="text-[0.7rem] leading-snug text-ink-soft">
        Prototype AXA HackShield
        <br />
        Graduate Hackathon 2026
      </p>
    </div>
  );
}

/** Bandeau du prototype Stitch, sans persona ni dossier inventés : seulement le contexte réel. */
function TopBar() {
  return (
    <div className="mx-auto hidden w-full max-w-6xl items-center gap-3 px-10 pt-6 lg:flex">
      <span className="inline-flex items-center gap-2 rounded-full border border-line-strong/60 bg-panel px-3 py-1 font-mono text-[0.68rem] uppercase tracking-[0.1em] text-axa shadow-sm">
        <span aria-hidden className="size-2 rounded-full bg-evidence" />
        Centre de contrôle · sinistres auto
      </span>
      <span className="chip-demo inline-flex items-center rounded-full px-3 py-1 font-mono text-[0.68rem] uppercase tracking-[0.1em]">
        Données synthétiques de démonstration
      </span>
      <ThemeToggle className="ml-auto" />
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const d = useShellData();

  return (
    <div className="app-backdrop min-h-screen lg:grid lg:grid-cols-[16.5rem_1fr]">
      <aside className="sidebar-surface relative hidden flex-col border-r border-line px-3 pb-5 pt-6 lg:sticky lg:top-0 lg:flex lg:h-screen">
        <span aria-hidden className="absolute inset-x-0 top-0 h-[3px] bg-axa" />
        <span aria-hidden className="absolute right-0 top-0 h-[3px] w-16 bg-axa-red" />
        <Brand />
        <div className="my-5 h-px bg-line" />
        <div className="min-h-0 flex-1 overflow-y-auto pr-1">
          <NavLinks pathname={pathname} counts={d.counts} onNavigate={() => setOpen(false)} />
        </div>
        <div className="mt-4 space-y-3">
          <SystemStatus d={d} />
          <HackathonCredit />
        </div>
      </aside>

      <div className="sticky top-0 z-20 flex items-center justify-between border-b border-line-strong/60 bg-night/90 px-3 py-2.5 backdrop-blur lg:hidden">
        <Brand />
        <ThemeToggle className="ml-auto mr-2" />
        <button
          onClick={() => setOpen((o) => !o)}
          className="grid size-10 place-items-center rounded-lg border border-line-strong text-axa hover:bg-paper"
          aria-expanded={open}
          aria-controls="menu-mobile"
          aria-label={open ? "Fermer le menu" : "Ouvrir le menu"}
        >
          {open ? <X className="size-5" /> : <Menu className="size-5" />}
        </button>
      </div>
      {open && (
        <div id="menu-mobile" className="space-y-4 border-b border-line bg-night px-3 pb-5 pt-3 lg:hidden">
          <NavLinks pathname={pathname} counts={d.counts} onNavigate={() => setOpen(false)} />
          <SystemStatus d={d} />
        </div>
      )}

      <div className="min-w-0">
        <TopBar />
        <main id="contenu" className="mx-auto w-full max-w-6xl px-5 py-8 lg:px-10 lg:py-8">
          {children}
        </main>
      </div>
    </div>
  );
}
