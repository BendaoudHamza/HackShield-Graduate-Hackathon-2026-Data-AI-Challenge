"use client";

import { usePathname, useRouter } from "next/navigation";

import { CheckIcon } from "@/portal/ui";

import { ROLES, chooseRole, useRole, type Role } from "./role";

/**
 * The three role buttons. On /admin, choosing a role opens the claims; on any other workspace page (opened
 * before a role was chosen), the page itself opens.
 */
export function RolePicker() {
  const current = useRole();
  const pathname = usePathname();
  const router = useRouter();

  function pick(role: Role) {
    chooseRole(role);
    if (pathname === "/admin") router.push("/admin/claims");
  }

  return (
    <div className="mx-auto max-w-[1040px] py-6">
      <h1 className="text-[30px] font-bold tracking-tight">Who is working?</h1>
      <p className="mt-2 max-w-[680px] text-[16px] text-slate-600">
        Choose a role. It decides what you can do here. There is no password: this is a role switch for the
        demo, and the API only checks the role before an action.
      </p>
      <div className="mt-8 grid gap-5 md:grid-cols-3">
        {(Object.keys(ROLES) as Role[]).map((role) => (
          <button
            key={role}
            type="button"
            onClick={() => pick(role)}
            className={`flex flex-col rounded-xl border bg-white p-6 text-left transition hover:border-blue-500 hover:shadow-sm ${
              current === role ? "border-blue-500 ring-1 ring-blue-500" : "border-slate-200"}`}
          >
            <span className="text-[19px] font-semibold text-slate-900">{ROLES[role].label}</span>
            <span className="mt-1 text-[15px] text-slate-600">{ROLES[role].summary}</span>
            <ul className="mt-5 space-y-2">
              {ROLES[role].can.map((line) => (
                <li key={line} className="flex items-start gap-2 text-[14px] text-slate-700">
                  <CheckIcon className="mt-0.5 h-4 w-4 shrink-0 text-emerald-700" />
                  {line}
                </li>
              ))}
            </ul>
            <span className="mt-6 text-[15px] font-semibold text-blue-700">
              {current === role ? "Current role · continue →" : "Continue →"}
            </span>
          </button>
        ))}
      </div>
    </div>
  );
}
