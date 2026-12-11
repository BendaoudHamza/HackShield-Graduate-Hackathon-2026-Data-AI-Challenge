"use client";

import { useCallback, useEffect, useState, type ReactNode } from "react";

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
  slate: "bg-slate-100 text-slate-700 ring-slate-200",
  blue: "bg-blue-50 text-blue-800 ring-blue-200",
  green: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  amber: "bg-amber-50 text-amber-900 ring-amber-200",
  red: "bg-rose-50 text-rose-800 ring-rose-200",
};

/** A small coloured label. The colour repeats the words; it never replaces them. */
export function Badge({ tone = "slate", children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span className={`inline-flex items-center whitespace-nowrap rounded-md px-2 py-0.5 text-[13px] font-medium ring-1 ring-inset ${TONES[tone]}`}>
      {children}
    </span>
  );
}

/** A white panel with a title, an optional line under it, and optional buttons on the right. */
export function Card({ title, sub, actions, children, className = "" }: {
  title?: string; sub?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string;
}) {
  return (
    <section className={`rounded-xl border border-slate-200 bg-white ${className}`}>
      {(title || actions) && (
        <header className="flex items-start justify-between gap-4 border-b border-slate-100 px-5 py-4">
          <div>
            {title && <h2 className="text-[17px] font-semibold text-slate-900">{title}</h2>}
            {sub && <p className="mt-0.5 text-sm text-slate-500">{sub}</p>}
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
        <h1 className="text-[28px] font-bold tracking-tight text-slate-900">{title}</h1>
        {sub && <p className="mt-1 text-[15px] text-slate-600">{sub}</p>}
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
      <dt className="text-slate-500">{label}</dt>
      <dd className={empty ? "text-slate-400" : "text-slate-900"}>{empty ? "—" : children}</dd>
    </div>
  );
}

export const buttonClass =
  "inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-slate-300 bg-white px-4 text-[15px] font-medium text-slate-900 hover:bg-slate-50 disabled:opacity-50";
export const primaryClass =
  "inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-blue-600 px-4 text-[15px] font-semibold text-white hover:bg-blue-700 disabled:opacity-60";
export const dangerClass =
  "inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-rose-700 px-4 text-[15px] font-semibold text-white hover:bg-rose-800 disabled:opacity-60";
export const fieldClass =
  "h-10 w-full rounded-lg border border-slate-300 bg-white px-3 text-[15px] text-slate-900 outline-none focus:border-slate-900 focus:ring-1 focus:ring-slate-900";

/** A spinning circle, for work in progress. */
export function Spinner() {
  return <span aria-hidden className="h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent" />;
}

/** The text shown while a page loads, or the error that stopped it. */
export function LoadState({ error }: { error?: string }) {
  if (error) {
    return (
      <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 px-5 py-4 text-[15px] text-rose-900">
        Could not load this page: {error}. Is the API running on port 8000?
      </div>
    );
  }
  return <div className="flex items-center gap-3 py-10 text-slate-500"><Spinner /> Loading…</div>;
}

// --------------------------------------------------------------------------- words and numbers

export const AGENT_LABEL: Record<string, string> = {
  form_agent: "Form and policy",
  image_agent: "Image agent",
  document_agent: "Document agent",
  policy_rag: "Policy search",
};

/** The routes of a decision, as queues of the claims list. The colour repeats the words. */
export const ROUTE: Record<string, { label: string; tone: Tone }> = {
  human_review: { label: "Human review", tone: "amber" },
  fraud_review: { label: "Fraud review", tone: "red" },
  automatic: { label: "Automatic", tone: "green" },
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
  received: { label: "Received", tone: "blue" },
  human_review: { label: "Human review", tone: "amber" },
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

/** 1850 -> '1,850 EUR'. */
export function money(value: number | null | undefined, currency = "EUR") {
  if (value === null || value === undefined) return null;
  return `${value.toLocaleString("en-GB", { maximumFractionDigits: 2 })} ${currency}`;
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
