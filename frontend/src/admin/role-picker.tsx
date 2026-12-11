"use client";

import { usePathname, useRouter } from "next/navigation";
import type { ReactNode } from "react";

import { CheckIcon } from "@/portal/ui";

import { listClaims, type ClaimRow } from "./api";
import { ROLES, chooseRole, useRole, type Ability, type Role } from "./role";
import { queueOf, useLoad } from "./ui";

/** The look of each role: its icon and accent colour (full class names, so Tailwind keeps them). */
const LOOK: Record<Role, { icon: ReactNode; tile: string; hover: string; current: string; link: string }> = {
  claims_handler: {
    icon: <InboxIcon />,
    tile: "bg-blue-50 text-blue-700",
    hover: "hover:border-blue-400",
    current: "border-blue-500 ring-4 ring-blue-500/15",
    link: "text-blue-700",
  },
  fraud_analyst: {
    icon: <SearchAlertIcon />,
    tile: "bg-rose-50 text-rose-700",
    hover: "hover:border-rose-400",
    current: "border-rose-500 ring-4 ring-rose-500/15",
    link: "text-rose-700",
  },
  admin: {
    icon: <SlidersIcon />,
    tile: "bg-violet-50 text-violet-700",
    hover: "hover:border-violet-400",
    current: "border-violet-500 ring-4 ring-violet-500/15",
    link: "text-violet-700",
  },
};

const plural = (n: number, one: string, many: string) => (n === 1 ? one : many);

/** How long ago a timestamp was, in a few words: 'a few minutes', '5 hours', '2 days'. */
function ago(iso: string, now = Date.now()) {
  const hours = Math.floor((now - new Date(iso).getTime()) / 3_600_000);
  if (hours < 1) return "a few minutes";
  if (hours < 48) return `${hours} ${plural(hours, "hour", "hours")}`;
  const days = Math.floor(hours / 24);
  return `${days} days`;
}

/** The work waiting for a role: the big number, the words next to it, and one line of detail under it. */
function workload(role: Role, claims: ClaimRow[]): { count: number; label: string; detail: string } {
  if (role === "admin") {
    const failed = claims.filter((c) => Object.values(c.last_runs).some((run) => run.status === "error")).length;
    return {
      count: claims.length,
      label: plural(claims.length, "claim in the system", "claims in the system"),
      detail: failed ? `${failed} with a failed agent run` : "Every agent run succeeded",
    };
  }
  const mine = claims.filter((c) => queueOf(c) === ROLES[role].queue);
  if (role === "claims_handler") {
    const oldest = mine.map((c) => c.created_at).sort()[0];
    return {
      count: mine.length,
      label: plural(mine.length, "claim waiting for review", "claims waiting for review"),
      detail: oldest ? `Oldest waiting for ${ago(oldest)}` : "Nothing waiting right now",
    };
  }
  const high = mine.filter((c) => c.decision?.fraud_risk === "high").length;
  return {
    count: mine.length,
    label: plural(mine.length, "claim flagged for fraud", "claims flagged for fraud"),
    detail: mine.length ? `${high} high risk` : "Nothing flagged right now",
  };
}

/**
 * The role picker: one card per role, with the work waiting for it, what it can do, and where it starts. On
 * /admin, choosing a role opens its queue in the claims list; on any other workspace page (opened before a role
 * was chosen), the page itself opens.
 */
export function RolePicker() {
  const current = useRole();
  const pathname = usePathname();
  const router = useRouter();
  const claims = useLoad("role-picker-claims", () => listClaims());

  function pick(role: Role) {
    chooseRole(role);
    if (pathname === "/admin") router.push("/admin/claims");
  }

  return (
    <div className="mx-auto max-w-[1120px] pb-10 pt-2 md:pt-8">
      <p className="text-[13px] font-semibold uppercase tracking-[0.14em] text-blue-700">Insurer workspace</p>
      <h1 className="mt-2 text-[32px] font-bold tracking-tight text-slate-900">Who is working today?</h1>
      <p className="mt-2 max-w-[620px] text-[16px] leading-relaxed text-slate-600">
        Choose your role to open your work queue. You can switch roles at any time from the menu.
      </p>

      <div className="mt-8 grid gap-5 md:grid-cols-3">
        {(Object.keys(ROLES) as Role[]).map((role) => {
          const info = ROLES[role];
          const look = LOOK[role];
          const isCurrent = current === role;
          const work = claims.data ? workload(role, claims.data) : null;
          return (
            <button
              key={role}
              type="button"
              onClick={() => pick(role)}
              className={`group flex flex-col rounded-2xl border bg-white p-6 text-left shadow-[0_1px_2px_rgba(15,23,42,0.04)] transition duration-150 hover:-translate-y-0.5 hover:shadow-[0_10px_30px_-12px_rgba(15,23,42,0.18)] focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-blue-500/30 motion-reduce:transform-none motion-reduce:transition-none ${
                isCurrent ? look.current : `border-slate-200 ${look.hover}`}`}
            >
              <div className="flex items-start justify-between gap-3">
                <span className={`flex h-12 w-12 items-center justify-center rounded-xl ${look.tile}`}>{look.icon}</span>
                {isCurrent && (
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-900 px-2.5 py-1 text-[12px] font-semibold text-white">
                    <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
                    Current role
                  </span>
                )}
              </div>

              <span className="mt-4 text-[20px] font-semibold tracking-tight text-slate-900">{info.label}</span>
              <span className="mt-1 min-h-[44px] text-[15px] leading-snug text-slate-600">{info.summary}</span>

              <div className="mt-5 rounded-xl bg-slate-50 px-4 py-3" aria-live="polite">
                {work ? (
                  <>
                    <div className="flex items-baseline gap-2">
                      <span className="text-[28px] font-bold leading-none tabular-nums text-slate-900">{work.count}</span>
                      <span className="text-[14px] text-slate-600">{work.label}</span>
                    </div>
                    <div className="mt-1.5 text-[13px] text-slate-500">{work.detail}</div>
                  </>
                ) : claims.error ? (
                  <div className="py-3 text-[14px] text-slate-500">Live counts unavailable</div>
                ) : (
                  <div aria-label="Loading the counts" className="animate-pulse py-0.5">
                    <div className="flex items-center gap-2">
                      <span className="h-7 w-9 rounded-md bg-slate-200" />
                      <span className="h-3.5 w-40 rounded bg-slate-200" />
                    </div>
                    <span className="mt-2.5 block h-3 w-28 rounded bg-slate-200" />
                  </div>
                )}
              </div>

              <span className="mt-5 text-[12px] font-semibold uppercase tracking-[0.12em] text-slate-500">What you can do</span>
              <ul className="mt-2.5 flex-1 space-y-2.5">
                {info.can.map((ability) => <AbilityLine key={ability.text} ability={ability} />)}
              </ul>

              <span className={`mt-6 flex items-center justify-between border-t border-slate-100 pt-4 text-[15px] font-semibold ${look.link}`}>
                {info.open}
                <ArrowIcon className="h-4 w-4 transition-transform duration-150 group-hover:translate-x-1 motion-reduce:transition-none" />
              </span>
            </button>
          );
        })}
      </div>

      <div className="mt-8 flex items-start gap-3 rounded-xl border border-slate-200 bg-white/70 px-4 py-3 text-[14px] leading-relaxed text-slate-600">
        <InfoIcon className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
        <p>
          <span className="font-semibold text-slate-700">Demo mode.</span> There is no sign-in: your role is saved
          in this browser and sent with each request. Every role can read claims; only Admin can change data.
        </p>
      </div>
    </div>
  );
}

/** One line of "What you can do": a check when available, a clock and a label when planned, a lock for a limit. */
function AbilityLine({ ability }: { ability: Ability }) {
  if (ability.status === "soon") {
    return (
      <li className="flex items-start gap-2.5 text-[14px] text-slate-500">
        <ClockIcon className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
        <span className="flex-1">{ability.text}</span>
        <span className="mt-px shrink-0 whitespace-nowrap rounded-full bg-slate-100 px-2 py-px text-[11.5px] font-semibold text-slate-500 ring-1 ring-inset ring-slate-200">
          Coming soon
        </span>
      </li>
    );
  }
  if (ability.status === "never") {
    return (
      <li className="flex items-start gap-2.5 text-[14px] text-slate-600">
        <LockIcon className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
        {ability.text}
      </li>
    );
  }
  return (
    <li className="flex items-start gap-2.5 text-[14px] text-slate-700">
      <CheckIcon className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
      {ability.text}
    </li>
  );
}

// --------------------------------------------------------------------------- icons (24 px grid, stroke)

function Icon({ className = "h-6 w-6", children }: { className?: string; children: ReactNode }) {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth={1.8}
         strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      {children}
    </svg>
  );
}

/** Claims handler: an inbox tray. */
function InboxIcon() {
  return (
    <Icon>
      <path d="M4 13.5 6.2 5.6A1.5 1.5 0 0 1 7.6 4.5h8.8a1.5 1.5 0 0 1 1.4 1.1L20 13.5" />
      <path d="M4 13.5v4A2 2 0 0 0 6 19.5h12a2 2 0 0 0 2-2v-4h-4.5l-1 2h-5l-1-2Z" />
    </Icon>
  );
}

/** Fraud analyst: a magnifier with an exclamation mark. */
function SearchAlertIcon() {
  return (
    <Icon>
      <circle cx="10.5" cy="10.5" r="6" />
      <path d="m15 15 5 5M10.5 7.5v3.5M10.5 13.6v.1" />
    </Icon>
  );
}

/** Admin: settings sliders. */
function SlidersIcon() {
  return (
    <Icon>
      <path d="M4 7h9M17 7h3M4 17h3M11 17h9" />
      <circle cx="15" cy="7" r="2" />
      <circle cx="9" cy="17" r="2" />
    </Icon>
  );
}

function ClockIcon({ className }: { className?: string }) {
  return (
    <Icon className={className}>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 7.5V12l3 2" />
    </Icon>
  );
}

function LockIcon({ className }: { className?: string }) {
  return (
    <Icon className={className}>
      <rect x="5" y="10.5" width="14" height="9.5" rx="2" />
      <path d="M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5" />
    </Icon>
  );
}

function InfoIcon({ className }: { className?: string }) {
  return (
    <Icon className={className}>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 11v5M12 8v.1" />
    </Icon>
  );
}

function ArrowIcon({ className }: { className?: string }) {
  return (
    <Icon className={className}>
      <path d="M5 12h14M13 6l6 6-6 6" />
    </Icon>
  );
}
