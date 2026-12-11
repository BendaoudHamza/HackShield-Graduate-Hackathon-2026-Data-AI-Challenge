"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { use, type ReactNode } from "react";
import { browser } from "react-dom";

import { ShieldLogo } from "@/portal/ui";

import { ROLES, chooseRole, useRole } from "./role";
import { RolePicker } from "./role-picker";

/**
 * The frame of every workspace page: the header, and the menu of the chosen role on the left. Before a role is
 * chosen, any workspace address shows the role picker. Rendered only in the browser, because the role is kept
 * in localStorage.
 */
export function AdminShell({ children }: { children: ReactNode }) {
  use(browser("The workspace role is kept in localStorage."));
  const role = useRole();
  const pathname = usePathname();
  const router = useRouter();
  const onPicker = pathname === "/admin";

  return (
    <div className="flex min-h-screen flex-col bg-[#f7f8fa] text-slate-900">
      <header className="sticky top-0 z-20 flex h-[68px] shrink-0 items-center justify-between border-b border-slate-200 bg-white px-6">
        <Link href="/admin" className="flex items-center gap-3">
          <ShieldLogo />
          <span className="text-[21px] font-bold tracking-tight">VeriClaim</span>
          <span className="ml-1 hidden text-[16px] text-slate-500 sm:inline">Insurer workspace</span>
        </Link>
        <Link href="/" className="whitespace-nowrap text-[15px] text-slate-500 hover:text-slate-900">Customer portal →</Link>
      </header>

      <div className="flex flex-1">
        {role && !onPicker && (
          <aside className="sticky top-[68px] hidden h-[calc(100vh-68px)] w-[248px] shrink-0 flex-col justify-between self-start border-r border-slate-200 bg-white px-4 py-6 md:flex">
            <nav aria-label="Workspace">
              <div className="px-3 text-[12px] font-semibold tracking-[0.12em] text-slate-500">WORKSPACE</div>
              <ul className="mt-3 space-y-1">
                {ROLES[role].menu.map((item) => {
                  const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
                  return (
                    <li key={item.href}>
                      <Link
                        href={item.href}
                        aria-current={active ? "page" : undefined}
                        className={`block rounded-lg px-3 py-2.5 text-[15px] font-medium ${
                          active ? "bg-blue-50 text-blue-800" : "text-slate-700 hover:bg-slate-50"}`}
                      >
                        {item.label}
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </nav>
            <div className="rounded-xl bg-slate-100 px-4 py-3">
              <div className="text-[12px] font-semibold tracking-[0.12em] text-slate-500">ROLE</div>
              <div className="mt-1 text-[15px] font-semibold text-slate-900">{ROLES[role].label}</div>
              <button
                type="button"
                onClick={() => {
                  chooseRole(null);
                  router.push("/admin");
                }}
                className="mt-2 text-sm font-medium text-blue-700 hover:underline"
              >
                Switch role
              </button>
              <p className="mt-2 text-[12px] leading-snug text-slate-500">A role switch for the demo. There is no login.</p>
            </div>
          </aside>
        )}
        <main className="min-w-0 flex-1 px-6 py-8 md:px-10">{role || onPicker ? children : <RolePicker />}</main>
      </div>
    </div>
  );
}
