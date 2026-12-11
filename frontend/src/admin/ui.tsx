"use client";

import { useCallback, useEffect, useState, type ReactNode } from "react";

import { chooseRole, signOut, useSession } from "./role";

/**
 * Load data when `key` changes, or when reload() is called. `data` belongs to the current key only, so a page
 * never shows the previous claim while the next one loads.
 */
export function useLoad<T>(key: string, load: () => Promise<T>) {
  const [state, setState] = useState<{ key: string; data?: T; error?: string }>({ key: "" });
  const [round, setRound] = useState(0);
  useEffect(() => {
    let current = true;
    load()
      .then((data) => current && setState({ key, data }))
      .catch((e: Error) => current && setState({ key, error: e.message }));
    return () => {
      current = false;
    };
    // The loader is identified by `key`: a new function with the same key must not load again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, round]);
  const mine = state.key === key;
  const reload = useCallback(() => setRound((r) => r + 1), []);
  return {
    data: mine ? state.data : undefined,
    error: mine ? state.error : undefined,
    loading: !mine,
    reload,
  };
}

export type Tone = "slate" | "blue" | "green" | "amber" | "red";

const TONES: Record<Tone, string> = {
  slate: "bg-paper-2 text-ink-2 ring-line",
  blue: "bg-brand-soft text-brand ring-brand/15",
  green: "bg-ok-soft text-ok ring-ok/20",
  amber: "bg-warn-soft text-warn ring-warn/20",
  red: "bg-danger-soft text-danger ring-danger/20",
};

/** A small coloured label. The colour repeats the words; it never replaces them. */
export function Badge({ tone = "slate", children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span className={`inline-flex items-center whitespace-nowrap rounded-[var(--radius-tag)] px-2 py-0.5 text-[13px] font-semibold ring-1 ring-inset ${TONES[tone]}`}>
      {children}
    </span>
  );
}

/** A white panel with a title, an optional line under it, and optional buttons on the right. */
export function Card({ title, sub, actions, children, className = "" }: {
  title?: string; sub?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string;
}) {
  return (
    <section className={`rounded-[var(--radius-card)] border border-line bg-surface ${className}`}>
      {(title || actions) && (
        <header className="flex items-start justify-between gap-4 border-b border-line px-5 py-3.5">
          <div>
            {title && <h2 className="text-[16px] font-semibold text-ink">{title}</h2>}
            {sub && <p className="mt-0.5 text-sm text-ink-3">{sub}</p>}
          </div>
          {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className="px-5 py-4">{children}</div>
    </section>
  );
}

/** The page title, the line under it, and optional buttons on the right. */
export function PageTitle({ title, sub, actions }: { title: ReactNode; sub?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="font-serif text-[30px] font-semibold leading-tight tracking-[-0.02em] text-ink">{title}</h1>
        {sub && <p className="mt-1 text-[15px] text-ink-2">{sub}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

/** A label and its value, one row of a definition list. Empty values show a dash. */
export function Fact({ label, children }: { label: string; children: ReactNode }) {
  const empty = children === null || children === undefined || children === "";
  return (
    <div className="grid grid-cols-[124px_1fr] gap-3 py-1.5 text-[15px]">
      <dt className="text-ink-3">{label}</dt>
      <dd className={empty ? "text-ink-3" : "text-ink"}>{empty ? "—" : children}</dd>
    </div>
  );
}

export const buttonClass =
  "inline-flex h-10 items-center justify-center gap-2 rounded-[var(--radius-field)] border border-line-2 bg-surface px-4 text-[15px] font-medium text-ink hover:bg-paper-2 disabled:opacity-50";
export const primaryClass =
  "inline-flex h-10 items-center justify-center gap-2 rounded-[var(--radius-field)] bg-brand px-4 text-[15px] font-semibold text-white hover:bg-brand-hover disabled:opacity-60";
export const dangerClass =
  "inline-flex h-10 items-center justify-center gap-2 rounded-[var(--radius-field)] bg-danger px-4 text-[15px] font-semibold text-white hover:brightness-110 disabled:opacity-60";
export const fieldClass =
  "h-10 w-full rounded-[var(--radius-field)] border border-line-2 bg-surface px-3 text-[15px] text-ink outline-none focus:border-brand focus:ring-2 focus:ring-brand/15";

/**
 * Shown to the roles that cannot change data, where the Admin has a button: the action is not gone, it belongs
 * to another role. The server refuses it for them anyway; this only says where it is.
 */
export function AdminOnly({ what, className = "" }: { what: string; className?: string }) {
  return (
    <div className={`flex flex-wrap items-center gap-x-3 gap-y-1 rounded-[var(--radius-field)] border border-line bg-surface px-4 py-2.5 text-[14px] text-ink-2 ${className}`}>
      <svg viewBox="0 0 20 20" className="h-4 w-4 shrink-0 text-ink-3" fill="none" stroke="currentColor" strokeWidth={1.7} aria-hidden>
        <rect x="4.5" y="9" width="11" height="8" rx="1.5" /><path d="M7 9V6.5a3 3 0 0 1 6 0V9" />
      </svg>
      <span>{what} is done by the <strong className="font-semibold text-ink">Admin</strong> role.</span>
      <AdminSwitch />
    </div>
  );
}

/** A spinning circle, for work in progress. */
export function Spinner() {
  return <span aria-hidden className="h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent" />;
}

/** The text shown while a page loads, or the error that stopped it. */
export function LoadState({ error }: { error?: string }) {
  if (error) {
    return (
      <div role="alert" className="rounded-[var(--radius-card)] border border-danger/25 bg-danger-soft px-5 py-4 text-[15px] text-danger">
        Could not load this page: {error}. Is the API running on port 8000?
      </div>
    );
  }
  return <div className="flex items-center gap-3 py-10 text-ink-3"><Spinner /> Loading…</div>;
}

// --------------------------------------------------------------------------- words and numbers

export const AGENT_LABEL: Record<string, string> = {
  form_agent: "Form and policy",
  image_agent: "Photo reading",
  document_agent: "Document reading",
  audio_agent: "Voice statement (speech to text)",
  side_reader: "Damaged side",
  policy_rag: "Contract search",
  arbiter: "Decision",
};

/** The routes of a decision, as queues of the claims list. The colour repeats the words. */
export const ROUTE: Record<string, { label: string; tone: Tone }> = {
  human_review: { label: "Needs a handler", tone: "amber" },
  fraud_review: { label: "Fraud check", tone: "red" },
  automatic: { label: "Settled automatically", tone: "green" },
  undecided: { label: "Not decided yet", tone: "slate" },
};

export const DECISION_LABEL: Record<string, string> = {
  covered: "Covered",
  not_covered: "Not covered",
  undetermined: "Undetermined",
};

/** The queue a claim is in: the route of its latest decision, or "undecided" before the arbiter ran. */
export function queueOf(claim: { decision: { route: string } | null }): string {
  return claim.decision?.route ?? "undecided";
}

export const STATUS: Record<string, { label: string; tone: Tone }> = {
  received: { label: "Complete", tone: "blue" },
  human_review: { label: "Incomplete at arrival", tone: "amber" },
};

export const MISSING_LABEL: Record<string, string> = {
  damage_photo: "photo of the damage",
  repair_estimate: "repair estimate",
};

export const INCIDENT_LABEL: Record<string, string> = {
  collision: "Collision", theft: "Theft", glass: "Glass", mechanical_failure: "Breakdown",
};

export const GUARANTEE_LABEL: Record<string, string> = {
  collision_damage: "Collision damage", theft: "Theft", glass: "Glass", third_party_liability: "Third-party liability",
};

export const DOCUMENT_LABEL: Record<string, string> = {
  repair_estimate: "Repair estimate", invoice: "Garage invoice", expert_report: "Expert report",
  constat: "Accident report (constat)", other: "Document",
};

/** '2026-11-17' -> '17 Nov 2026', read as a local date so it never moves by a day. */
export function day(iso: string | null | undefined) {
  if (!iso) return null;
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

/** A timestamp as '10 Dec 2026, 22:15'. */
export function moment(iso: string | null | undefined) {
  if (!iso) return null;
  const d = new Date(iso);
  return `${d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}, ${d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}`;
}

/** A period: '1 Jan – 31 Dec 2026' in one year, '1 Jun 2026 – 31 May 2027' across two. */
export function period(from: string, to: string) {
  if (from.slice(0, 4) !== to.slice(0, 4)) return `${day(from)} – ${day(to)}`;
  return `${day(from)?.replace(/ \d{4}$/, "")} – ${day(to)}`;
}

/** 1850 -> '€1,850'; another currency keeps its code: '1,850 MAD'. */
export function money(value: number | null | undefined, currency = "EUR") {
  if (value === null || value === undefined) return null;
  if (currency === "EUR") return new Intl.NumberFormat("en-GB", { style: "currency", currency: "EUR", minimumFractionDigits: value % 1 ? 2 : 0, maximumFractionDigits: 2 }).format(value);
  return `${value.toLocaleString("en-GB", { maximumFractionDigits: 2 })} ${currency}`.trim();
}

/** 1234567 -> '1.2 MB'. */
export function size(bytes: number | null | undefined) {
  if (bytes === null || bytes === undefined) return null;
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** The last part of a path: 'data/uploads/CLM-1/damage_closeup.jpg' -> 'damage_closeup.jpg'. */
export function fileName(path: string) {
  return path.split("/").pop() ?? path;
}

/**
 * The points a person should look at in a claim (backend triage), problems first in red, points to check in
 * ochre. `compact` is the short form of the claims list.
 */
export function Flags({ flags, compact }: { flags: { code: string; message: string; level: "problem" | "check" }[]; compact?: boolean }) {
  if (!flags.length) return compact ? <span className="text-ink-3">—</span> : <p className="text-[14.5px] text-ok">Nothing to look at: the claim is complete.</p>;
  const shown = compact ? flags.slice(0, 3) : flags;
  return (
    <ul className={compact ? "space-y-0.5 text-[13.5px]" : "space-y-1.5 text-[14.5px]"}>
      {shown.map((f) => (
        <li key={`${f.code}${f.message}`} className="flex items-start gap-1.5">
          <span aria-hidden className={`mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full ${f.level === "problem" ? "bg-danger" : "bg-attention"}`} />
          <span className={f.level === "problem" ? "text-ink" : "text-ink-2"}>
            <span className="sr-only">{f.level === "problem" ? "Problem: " : "To check: "}</span>{f.message}
          </span>
        </li>
      ))}
      {compact && flags.length > 3 && <li className="pl-3 text-ink-3">+{flags.length - 3} more</li>}
    </ul>
  );
}

/** "Switch to Admin" when only a role is asked for; "Sign in as Admin" when a password is. */
function AdminSwitch() {
  const session = useSession();
  const noLogin = session.status !== "loading" && !session.loginRequired;
  return (
    <button type="button" onClick={() => (noLogin ? void chooseRole("admin") : void signOut())}
            className="font-semibold text-brand underline-offset-4 hover:underline">
      {noLogin ? "Switch to Admin" : "Sign in as Admin"}
    </button>
  );
}
