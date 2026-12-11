"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { use, useEffect, type ReactNode } from "react";
import { browser } from "react-dom";

import { Wordmark } from "@/portal/ui";

import { ROLES, signOut, useSession } from "./role";
import { SignIn } from "./role-picker";
import { QueueLinks } from "./worklist";

/**
 * The frame of every workspace page: the header (with who is signed in), and the menu of their role on the left.
 * Nothing of a page is rendered before the server confirms who is there: otherwise every workspace address shows the
 * first screen (choose a role, or sign in when a password is asked), and /admin sends a person who is in onwards.
 */
export function AdminShell({ children }: { children: ReactNode }) {
  use(browser("The session is checked from the browser, with the API's cookie."));
  const session = useSession();
  const pathname = usePathname();
  const router = useRouter();
  const onPicker = pathname === "/admin";
  const staff = session.status === "signed_in" ? session.staff : null;
  const role = staff?.role ?? null;

  // Once in, /admin goes on to the page asked for before (?next=), or to the claims.
  useEffect(() => {
    if (!staff || !onPicker) return;
    const next = new URLSearchParams(window.location.search).get("next");
    router.replace(next && next.startsWith("/admin/") ? next : "/admin/claims");
  }, [staff, onPicker, router]);

  return (
    <div className="flex min-h-screen flex-col bg-paper text-ink">
      <header className="sticky top-0 z-20 border-b border-line bg-paper/90 backdrop-blur">
        <div className="flex h-16 items-center justify-between gap-4 px-5 md:px-8">
          <Link href="/admin" className="rounded-[var(--radius-field)]"><Wordmark sub="Insurer workspace" /></Link>
          <div className="flex items-center gap-3">
            {role && !onPicker && (
              <div className="flex items-center gap-2 rounded-full border border-line bg-surface py-1 pl-3 pr-1 text-[14px]">
                <span className="hidden font-semibold text-ink sm:inline">{staff?.name}</span>
                <span className="text-ink-3">{ROLES[role].label}</span>
                <button
                  type="button"
                  onClick={() => void signOut().then(() => router.push("/admin"))}
                  className="rounded-full px-2.5 py-1 text-[13px] font-semibold text-brand transition hover:bg-brand-soft"
                >
                  {session.status === "signed_in" && !session.loginRequired ? "Change role" : "Sign out"}
                </button>
              </div>
            )}
            <Link href="/" className="hidden whitespace-nowrap text-[14px] text-ink-3 transition hover:text-ink md:inline">
              Customer portal ↗
            </Link>
          </div>
        </div>
        {role && !onPicker && (
          <nav aria-label="Workspace" className="relative flex gap-1 overflow-x-auto px-5 pb-2 md:hidden">
            {ROLES[role].menu.map((item) => {
              const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
              return (
                <Link key={item.href} href={item.href} aria-current={active ? "page" : undefined}
                      className={`whitespace-nowrap rounded-full px-3 py-1.5 text-[14px] font-medium ${active ? "bg-brand text-white" : "text-ink-2 hover:bg-paper-2"}`}>
                  {item.label}
                </Link>
              );
            })}
          </nav>
        )}
        {staff && !onPicker && pathname.startsWith("/admin/claims") && (
          <nav aria-label="Queues" className="relative overflow-x-auto px-5 pb-2 md:hidden"><QueueLinks staff={staff} compact /></nav>
        )}
      </header>

      <div className="flex flex-1">
        {role && !onPicker && (
          <aside className="sticky top-16 hidden h-[calc(100vh-64px)] w-[232px] shrink-0 self-start border-r border-line px-4 py-7 md:block">
            <nav aria-label="Workspace">
              <ul className="space-y-0.5">
                {ROLES[role].menu.map((item) => {
                  const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
                  return (
                    <li key={item.href}>
                      <Link
                        href={item.href}
                        aria-current={active ? "page" : undefined}
                        className={`relative block rounded-[var(--radius-field)] px-3 py-2 text-[15px] font-medium transition ${
                          active ? "bg-surface text-ink shadow-[0_0_0_1px_var(--color-line)]" : "text-ink-2 hover:bg-paper-2 hover:text-ink"}`}
                      >
                        {active && <span aria-hidden className="absolute inset-y-2 left-0 w-[3px] rounded-full bg-brand" />}
                        {item.label}
                      </Link>
                      {item.href === "/admin/claims" && staff && <QueueLinks staff={staff} />}
                    </li>
                  );
                })}
              </ul>
            </nav>
          </aside>
        )}
        <main className="min-w-0 flex-1 px-5 py-8 md:px-10">
          {session.status === "loading" || (staff && onPicker) ? null : staff ? children : <SignIn />}
        </main>
      </div>
    </div>
  );
}
