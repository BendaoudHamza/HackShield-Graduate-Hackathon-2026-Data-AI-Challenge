"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useRef, useState, type FormEvent, type ReactNode } from "react";

import { CheckIcon } from "@/portal/ui";

import { chooseRole, ROLES, signIn, useSession, type Ability, type Role } from "./role";
import { fieldClass, primaryClass } from "./ui";

/** The look of each role: its icon and accent colour (full class names, so Tailwind keeps them). */
const LOOK: Record<Role, { icon: ReactNode; tile: string }> = {
  claims_handler: { icon: <InboxIcon />, tile: "bg-brand-soft text-brand" },
  fraud_analyst: { icon: <SearchAlertIcon />, tile: "bg-danger-soft text-danger" },
  admin: { icon: <SlidersIcon />, tile: "bg-paper-2 text-ink-2" },
};

/**
 * The sign-in page of the workspace: the form on the left, the three roles explained on the right. A role card
 * fills in its demo account name; the password is still needed. No claim data is shown before signing in.
 */
export function SignIn() {
  const router = useRouter();
  const params = useSearchParams();
  const session = useSession();
  const loginRequired = session.status === "loading" || session.loginRequired;
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const passwordRef = useRef<HTMLInputElement>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await signIn(username.trim(), password);
      goOn();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-in failed");
      setBusy(false);
    }
  }

  /** Where to go once in: the page asked for before, or the claims. */
  const goOn = () => {
    const next = params.get("next");
    router.replace(next && next.startsWith("/admin/") ? next : "/admin/claims");
  };

  function pick(role: Role) {
    if (!loginRequired) {
      chooseRole(role);
      return goOn();
    }
    setUsername(DEMO_ACCOUNT[role]);
    setError(null);
    passwordRef.current?.focus();
  }

  if (!loginRequired) {
    return (
      <div className="mx-auto max-w-[1180px] pb-10 pt-2 md:pt-8">
        <p className="text-[13px] font-semibold uppercase tracking-[0.14em] text-brand">Insurer workspace</p>
        <h1 className="mt-2 font-serif text-[36px] font-semibold tracking-[-0.02em] text-ink">Choose your role</h1>
        <p className="mt-2 max-w-[640px] text-[16px] leading-relaxed text-ink-2">
          Your role decides what you can see and do. No password is asked for now; you can change role at any time.
        </p>
        <div className="mt-6 grid gap-4 md:grid-cols-3">
          {(Object.keys(ROLES) as Role[]).map((role) => <RoleCard key={role} role={role} onPick={pick} action={`Continue as ${ROLES[role].label.toLowerCase()}`} primary />)}
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto grid max-w-[1180px] gap-10 pb-10 pt-2 md:pt-8 lg:grid-cols-[380px_minmax(0,1fr)]">
      <div>
        <p className="text-[13px] font-semibold uppercase tracking-[0.14em] text-brand">Insurer workspace</p>
        <h1 className="mt-2 font-serif text-[36px] font-semibold tracking-[-0.02em] text-ink">Sign in</h1>
        <p className="mt-2 text-[16px] leading-relaxed text-ink-2">Your role decides what you can see and do.</p>
        <form onSubmit={(e) => void submit(e)} className="mt-6 space-y-4 rounded-[var(--radius-card)] border border-line bg-surface p-5" noValidate>
          <label className="block">
            <span className="mb-1.5 block text-[14px] font-semibold text-ink">Username <span aria-hidden className="text-danger">*</span></span>
            <input className={fieldClass} value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username"
                   required aria-required="true" aria-invalid={!!error} autoFocus />
          </label>
          <label className="block">
            <span className="mb-1.5 block text-[14px] font-semibold text-ink">Password <span aria-hidden className="text-danger">*</span></span>
            <input ref={passwordRef} type="password" className={fieldClass} value={password} onChange={(e) => setPassword(e.target.value)}
                   autoComplete="current-password" required aria-required="true" aria-invalid={!!error} />
          </label>
          {error && <p role="alert" className="text-[14px] text-danger">{error === "wrong username or password" ? "Wrong username or password." : error}</p>}
          <button type="submit" className={`${primaryClass} w-full`} disabled={busy || !username.trim() || !password}>
            {busy ? "Signing in…" : "Sign in"}
          </button>
        </form>
        <p className="mt-4 text-[13.5px] leading-relaxed text-ink-3">
          Demo accounts: <b className="text-ink-2">handler</b>, <b className="text-ink-2">analyst</b> and <b className="text-ink-2">admin</b>.
          The password is set on the server (VERICLAIM_DEMO_PASSWORD).
        </p>
      </div>

      <div>
        <h2 className="text-[13px] font-semibold uppercase tracking-[0.12em] text-ink-3">The three roles</h2>
        <div className="mt-3 grid gap-4 md:grid-cols-3 lg:grid-cols-1 xl:grid-cols-3">
          {(Object.keys(ROLES) as Role[]).map((role) => (
            <RoleCard key={role} role={role} onPick={pick} action={`Use the ${ROLES[role].label.toLowerCase()} account`} />
          ))}
        </div>
      </div>
    </div>
  );
}

/** One role: what it is for, what it can do, its limits, and the button to use it. */
function RoleCard({ role, onPick, action, primary }: { role: Role; onPick: (role: Role) => void; action: string; primary?: boolean }) {
  const info = ROLES[role];
  const look = LOOK[role];
  const id = `role-${role}`;
  return (
    <section aria-labelledby={id} className="flex flex-col rounded-[var(--radius-card)] border border-line bg-surface p-5">
      <span className={`flex h-11 w-11 items-center justify-center rounded-[var(--radius-card)] ${look.tile}`}>{look.icon}</span>
      <h3 id={id} className="mt-3 text-[18px] font-semibold text-ink">{info.label}</h3>
      <p className="mt-1 text-[14.5px] leading-snug text-ink-2">{info.summary}</p>
      <span className="mt-4 text-[12px] font-semibold uppercase tracking-[0.12em] text-ink-3">What you can do</span>
      <ul className="mt-2 space-y-2">{info.can.map((ability) => <AbilityLine key={ability.text} ability={ability} />)}</ul>
      {info.limits.length > 0 && (
        <>
          <span className="mt-4 text-[12px] font-semibold uppercase tracking-[0.12em] text-ink-3">Limits</span>
          <ul className="mt-2 space-y-2">
            {info.limits.map((limit) => (
              <li key={limit} className="flex items-start gap-2.5 text-[14px] text-ink-2">
                <LockIcon className="mt-0.5 h-4 w-4 shrink-0 text-ink-3" />{limit}
              </li>
            ))}
          </ul>
        </>
      )}
      <div className="mt-auto pt-5">
        <button type="button" onClick={() => onPick(role)}
                className={primary ? `${primaryClass} w-full` : "rounded-[var(--radius-field)] border border-line-2 px-3 py-1.5 text-[14px] font-semibold text-brand transition hover:bg-brand-soft"}>
          {action}
        </button>
      </div>
    </section>
  );
}


const DEMO_ACCOUNT: Record<Role, string> = { claims_handler: "handler", fraud_analyst: "analyst", admin: "admin" };

/** One line of "What you can do": a check when available, a clock and the words "not built yet" when planned. */
function AbilityLine({ ability }: { ability: Ability }) {
  return (
    <li className={`flex items-start gap-2.5 text-[14px] ${ability.status === "soon" ? "text-ink-3" : "text-ink-2"}`}>
      {ability.status === "soon"
        ? <ClockIcon className="mt-0.5 h-4 w-4 shrink-0 text-ink-3" />
        : <CheckIcon className="mt-0.5 h-4 w-4 shrink-0 text-ok" />}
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


