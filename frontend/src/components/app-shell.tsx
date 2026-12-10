"use client";

import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { AudioLines, FileSearch, FilePlus2, FlaskConical, Gauge, ImageIcon, ListChecks, Menu, RadioTower, ScanEye, ShieldAlert, UserCheck, X, type LucideIcon } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { Status } from "@/components/status";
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
    group: "Gestionnaire",
    items: [
      { href: "/review", label: "Revue humaine", icon: UserCheck, count: "reviews" },
      { href: "/fraud", label: "Signaux de risque", icon: ShieldAlert },
      { href: "/command", label: "Centre de contrôle", icon: RadioTower },
    ],
  },
  {
    group: "Analyse des pièces",
    items: [
      { href: "/lab/vision", label: "Analyse visuelle", icon: ImageIcon },
      { href: "/lab/document", label: "Analyse documentaire", icon: FileSearch },
      { href: "/lab/audio", label: "Analyse vocale", icon: AudioLines },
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
    <section aria-label="État du système" className="rounded-xl border border-white/10 bg-white/[0.03] p-3">
      <p className="mb-2 font-mono text-[0.65rem] uppercase tracking-[0.16em] text-white/45">État du système</p>
      <ul className="space-y-2">
        {rows.map(([label, q]) => (
          <li key={label} className="flex items-center justify-between gap-2 text-xs text-white/80">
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
          <p className="mb-1.5 px-3 font-mono text-[0.65rem] uppercase tracking-[0.16em] text-white/40">{g.group}</p>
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
                      "group relative flex items-center gap-3 rounded-lg px-2.5 py-2 text-sm transition-colors",
                      active
                        ? "bg-[linear-gradient(90deg,rgb(58_214_238/16%),rgb(58_214_238/2%))] text-white"
                        : "text-white/70 hover:bg-white/[0.05] hover:text-white",
                    )}
                  >
                    <span
                      aria-hidden
                      className={clsx(
                        "absolute inset-y-1.5 left-0 w-[3px] rounded-full",
                        active ? "bg-evidence shadow-[0_0_10px_rgb(58_214_238/70%)]" : "bg-transparent",
                      )}
                    />
                    <span
                      aria-hidden
                      className={clsx(
                        "grid size-7 shrink-0 place-items-center rounded-md border transition-colors",
                        active
                          ? "border-evidence/40 bg-evidence/10 text-evidence"
                          : "border-white/10 bg-white/[0.03] text-white/60 group-hover:text-white",
                      )}
                    >
                      <Icon className="size-[15px]" />
                    </span>
                    <span className="min-w-0 flex-1 truncate">{label}</span>
                    {n !== undefined && n > 0 && (
                      <span
                        className={clsx(
                          "rounded-full px-1.5 py-px font-mono text-[0.68rem] tabular-nums",
                          count === "reviews" ? "bg-alert/15 text-alert" : "bg-white/10 text-white/75",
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
        className="grid size-9 shrink-0 place-items-center rounded-[10px] border border-evidence/40 bg-[radial-gradient(circle_at_30%_25%,rgb(58_214_238/35%),rgb(0_0_143/80%))]"
      >
        <ScanEye className="size-[18px] text-white" />
      </span>
      <span className="min-w-0">
        <span className="block text-[1rem] font-semibold leading-tight tracking-tight text-white">VeriClaim AI</span>
        <span className="block font-mono text-[0.66rem] uppercase tracking-[0.14em] text-white/50">DeepVision</span>
      </span>
    </Link>
  );
}

/** Context of the project, not product branding: this is a hackathon prototype. */
function HackathonCredit() {
  return (
    <div className="flex items-center gap-3 rounded-xl border border-white/10 bg-white/[0.03] p-3">
      <Image src="/axa-logo.png" alt="AXA" width={30} height={30} className="shrink-0 rounded-[4px]" />
      <p className="text-[0.7rem] leading-snug text-white/60">
        Prototype AXA HackShield
        <br />
        Graduate Hackathon 2026
      </p>
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const d = useShellData();

  return (
    <div className="app-backdrop min-h-screen lg:grid lg:grid-cols-[16.5rem_1fr]">
      <aside className="relative hidden flex-col border-r border-line bg-[linear-gradient(180deg,rgb(0_0_143/50%),var(--color-night)_50%)] px-3 pb-5 pt-6 lg:sticky lg:top-0 lg:flex lg:h-screen">
        <span aria-hidden className="absolute inset-x-0 top-0 h-[3px] bg-[linear-gradient(90deg,var(--color-axa-red)_60%,transparent)]" />
        <Brand />
        <div className="my-5 h-px bg-white/10" />
        <div className="min-h-0 flex-1 overflow-y-auto pr-1">
          <NavLinks pathname={pathname} counts={d.counts} onNavigate={() => setOpen(false)} />
        </div>
        <div className="mt-4 space-y-3">
          <SystemStatus d={d} />
          <HackathonCredit />
        </div>
      </aside>

      <div className="sticky top-0 z-20 flex items-center justify-between border-b border-line bg-night/90 px-3 py-2.5 backdrop-blur lg:hidden">
        <Brand />
        <button
          onClick={() => setOpen((o) => !o)}
          className="grid size-10 place-items-center rounded-lg border border-white/10 text-white hover:bg-white/5"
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

      <main id="contenu" className="mx-auto w-full max-w-6xl px-5 py-8 lg:px-10 lg:py-10">
        {children}
      </main>
    </div>
  );
}
