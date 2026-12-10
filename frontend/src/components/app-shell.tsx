"use client";

import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { FileSearch, FilePlus2, Gauge, ImageIcon, ListChecks, Menu, UserCheck, X } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api/client";

const NAV = [
  {
    group: "Dossiers",
    items: [
      { href: "/", label: "Vue d'ensemble", icon: Gauge },
      { href: "/claims", label: "Tous les dossiers", icon: ListChecks },
      { href: "/claims/new", label: "Déclarer un sinistre", icon: FilePlus2 },
    ],
  },
  { group: "Gestionnaire", items: [{ href: "/review", label: "Revue humaine", icon: UserCheck }] },
  {
    group: "Analyse des pièces",
    items: [
      { href: "/lab/vision", label: "Analyse visuelle", icon: ImageIcon },
      { href: "/lab/document", label: "Analyse documentaire", icon: FileSearch },
    ],
  },
];

function isActive(pathname: string, href: string) {
  if (href === "/") return pathname === "/";
  if (href === "/claims") return pathname === "/claims" || (pathname.startsWith("/claims/") && pathname !== "/claims/new");
  return pathname.startsWith(href);
}

function ApiStatus() {
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, refetchInterval: 15_000, retry: false });
  const mm = useQuery({ queryKey: ["mm-health"], queryFn: () => fetch("/api/v1/multimodal/capabilities").then((r) => r.ok), retry: false });
  const row = (label: string, ok: boolean | undefined) => (
    <li className="flex items-center gap-2">
      <span
        aria-hidden
        className={clsx("size-2 rounded-full", ok === undefined ? "bg-line-strong" : ok ? "bg-covered" : "bg-excluded")}
      />
      <span>{label}</span>
      <span className="sr-only">{ok === undefined ? "vérification" : ok ? "disponible" : "indisponible"}</span>
    </li>
  );
  return (
    <ul className="space-y-1 text-xs text-white/70" aria-label="État des services">
      {row("API décision", health.isPending ? undefined : health.isSuccess)}
      {row("Analyse multimodale", mm.isPending ? undefined : mm.data === true)}
    </ul>
  );
}

/** Context of the project, not product branding: this is a hackathon prototype. */
function HackathonCredit() {
  return (
    <div className="flex items-center gap-3 border-t border-white/10 pt-4">
      <Image src="/axa-logo.png" alt="AXA" width={32} height={32} className="rounded-sm" />
      <p className="text-[0.72rem] leading-snug text-white/60">
        Prototype pour l&apos;AXA HackShield Graduate Hackathon 2026
      </p>
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);

  const nav = (
    <nav aria-label="Navigation principale" className="flex flex-1 flex-col gap-6">
      {NAV.map((g) => (
        <div key={g.group}>
          <p className="mb-1.5 px-3 text-xs text-white/50">{g.group}</p>
          <ul className="space-y-0.5">
            {g.items.map(({ href, label, icon: Icon }) => {
              const active = isActive(pathname, href);
              return (
                <li key={href}>
                  <Link
                    href={href}
                    onClick={() => setOpen(false)}
                    aria-current={active ? "page" : undefined}
                    className={clsx(
                      "flex items-center gap-3 rounded-md px-3 py-2 text-sm transition-colors",
                      active ? "bg-white/12 text-white" : "text-white/75 hover:bg-white/6 hover:text-white",
                    )}
                  >
                    <Icon className="size-4" aria-hidden />
                    {label}
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </nav>
  );

  const brand = (
    <Link href="/" className="block px-3">
      <span className="block text-[1.05rem] font-semibold tracking-tight text-white">VeriClaim AI</span>
      <span className="block text-xs text-white/55">DeepVision</span>
    </Link>
  );

  return (
    <div className="app-backdrop min-h-screen lg:grid lg:grid-cols-[15.5rem_1fr]">
      <aside className="relative hidden flex-col gap-8 border-r border-line bg-[linear-gradient(180deg,rgb(0_0_143/55%),var(--color-night)_55%)] px-3 py-6 lg:sticky lg:top-0 lg:flex lg:h-screen">
        <span aria-hidden className="absolute inset-x-0 top-0 h-1 bg-axa-red" />
        {brand}
        {nav}
        <div className="space-y-5 px-3">
          <ApiStatus />
          <HackathonCredit />
        </div>
      </aside>

      <div className="relative flex items-center justify-between border-b border-line bg-night px-4 py-3 lg:hidden">
        {brand}
        <button
          onClick={() => setOpen((o) => !o)}
          className="rounded-md p-2 text-white"
          aria-expanded={open}
          aria-label={open ? "Fermer le menu" : "Ouvrir le menu"}
        >
          {open ? <X className="size-5" /> : <Menu className="size-5" />}
        </button>
      </div>
      {open && <div className="border-b border-line bg-night px-3 pb-6 lg:hidden">{nav}</div>}

      <main id="contenu" className="mx-auto w-full max-w-6xl px-5 py-8 lg:px-10 lg:py-10">
        {children}
      </main>
    </div>
  );
}
