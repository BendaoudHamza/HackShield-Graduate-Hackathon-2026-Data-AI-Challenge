"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { assignClaim, listClaims, listStaff, type Alert, type Assignee, type ClaimRow, type Tag } from "./api";
import type { Role, Staff } from "./role";
import { Badge, useLoad, type Tone } from "./ui";

/** Sent when a claim changes hands, so the queue counts are read again. */
const CLAIMS_CHANGED = "vericlaim:claims-changed";

/** The three queues of the sidebar. */
export type View = "mine" | "team" | "all";
export const VIEWS: { value: View; label: string }[] = [
  { value: "mine", label: "My queue" },
  { value: "team", label: "Team queue" },
  { value: "all", label: "All claims" },
];

/**
 * My queue: the claims assigned to me. Team queue: the claims whose decision waits for my role (for the admin: for
 * anyone). All claims: every claim.
 */
export function inView(claim: ClaimRow, view: View, staff: Pick<Staff, "username" | "role">): boolean {
  if (view === "mine") return claim.assigned?.username === staff.username;
  if (view === "team") {
    const waiting = claim.decision?.waiting_for;
    return staff.role === "admin" ? !!waiting : waiting === staff.role;
  }
  return true;
}

/** Where a role starts: the claims waiting for it. */
export const defaultView = (role: Role): View => (role === "admin" ? "all" : "team");

/** The sidebar's queues under Claims, with their counts (the list is read again on each page change). */
export function QueueLinks({ staff, compact }: { staff: Staff; compact?: boolean }) {
  const pathname = usePathname();
  const current = useSearchParams().get("view") as View | null;
  const { data, reload } = useLoad(`queues:${pathname}`, () => listClaims());
  useEffect(() => {
    window.addEventListener(CLAIMS_CHANGED, reload);
    return () => window.removeEventListener(CLAIMS_CHANGED, reload);
  }, [reload]);
  const onList = pathname === "/admin/claims";
  const active = onList ? current ?? defaultView(staff.role) : null;
  return (
    <ul className={compact ? "flex gap-1" : "mt-1 space-y-0.5 pl-3"}>
      {VIEWS.map((v) => {
        const count = data?.filter((c) => inView(c, v.value, staff)).length;
        const on = active === v.value;
        return (
          <li key={v.value}>
            <Link href={`/admin/claims?view=${v.value}`} aria-current={on ? "page" : undefined}
                  className={`flex items-center justify-between gap-3 whitespace-nowrap rounded-[var(--radius-field)] px-3 py-1.5 text-[14px] transition ${
                    on ? "bg-surface font-semibold text-ink shadow-[0_0_0_1px_var(--color-line)]" : "text-ink-2 hover:bg-paper-2 hover:text-ink"}`}>
              {v.label}
              {count !== undefined && (
                <span className="rounded-full bg-paper-2 px-1.5 text-[12px] font-semibold tabular-nums text-ink-2">
                  {count}<span className="sr-only"> claims</span>
                </span>
              )}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

const TAG_TONE: Record<Tag["key"], Tone> = {
  new: "blue", large_loss: "amber", total_loss: "red", other_driver: "slate", missing_docs: "amber",
};

/** The claim's tags; the rule behind each one shows on hover and is read by screen readers. */
export function Tags({ tags }: { tags: Tag[] }) {
  if (!tags.length) return null;
  return (
    <ul className="flex flex-wrap gap-1">
      {tags.map((t) => (
        <li key={t.key} title={t.why}>
          <Badge tone={TAG_TONE[t.key]}>{t.label}<span className="sr-only">: {t.why}</span></Badge>
        </li>
      ))}
    </ul>
  );
}

/** The tasks that wait on the claim, longest wait first. */
export function Alerts({ alerts, compact }: { alerts: Alert[]; compact?: boolean }) {
  if (!alerts.length) return compact ? null : <p className="text-[14.5px] text-ok">Nothing is waiting.</p>;
  const sorted = [...alerts].sort((a, b) => b.days - a.days);
  const shown = compact ? sorted.slice(0, 2) : sorted;
  return (
    <ul className={compact ? "space-y-0.5 text-[13.5px]" : "space-y-1.5 text-[14.5px]"}>
      {shown.map((a) => (
        <li key={a.text} className="flex items-start gap-1.5 text-ink">
          <svg viewBox="0 0 16 16" aria-hidden className={`mt-[3px] h-3.5 w-3.5 shrink-0 ${a.days >= 3 ? "text-danger" : "text-attention"}`} fill="none" stroke="currentColor" strokeWidth={1.8}>
            <circle cx="8" cy="8" r="6.2" /><path d="M8 4.8V8l2 1.6" strokeLinecap="round" />
          </svg>
          {a.text}
        </li>
      ))}
      {compact && sorted.length > 2 && <li className="text-ink-3">and {sorted.length - 2} more</li>}
    </ul>
  );
}

/**
 * Who has the claim, and the buttons to change it: a handler or an analyst takes it or lets go of their own; the
 * admin picks anyone in the list.
 */
export function AssignControl({ claimId, assigned, staff, onSaved }: {
  claimId: string;
  assigned: Assignee | null;
  staff: Staff;
  onSaved: () => void;
}) {
  const admin = staff.role === "admin";
  const people = useLoad(admin ? "staff" : "staff:none", () => (admin ? listStaff() : Promise.resolve([] as Assignee[])));
  const [pick, setPick] = useState(assigned?.username ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const mine = assigned?.username === staff.username;

  async function save(username: string | null) {
    setBusy(true);
    setError(null);
    try {
      await assignClaim(claimId, username);
      window.dispatchEvent(new Event(CLAIMS_CHANGED));
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Not saved.");
    } finally {
      setBusy(false);
    }
  }

  const button = "h-9 rounded-[var(--radius-field)] border border-line-2 px-3 text-[14px] font-semibold text-ink transition hover:bg-paper-2 disabled:opacity-60";
  return (
    <div>
      {admin ? (
        <div className="flex flex-wrap items-center gap-2">
          <label className="sr-only" htmlFor="assign-to">Assign to</label>
          <select id="assign-to" value={pick} onChange={(e) => setPick(e.target.value)}
                  className="h-9 rounded-[var(--radius-field)] border border-line-2 bg-surface px-2 text-[14px]">
            <option value="">Nobody</option>
            {people.data?.map((p) => <option key={p.username} value={p.username}>{p.name} ({p.role.replace("_", " ")})</option>)}
          </select>
          <button type="button" disabled={busy || pick === (assigned?.username ?? "")} onClick={() => void save(pick || null)} className={button}>
            {busy ? "Saving…" : "Assign"}
          </button>
        </div>
      ) : mine ? (
        <button type="button" disabled={busy} onClick={() => void save(null)} className={button}>{busy ? "Saving…" : "Let it go"}</button>
      ) : (
        <button type="button" disabled={busy} onClick={() => void save(staff.username)} className={button}>
          {busy ? "Saving…" : assigned ? `Take it from ${assigned.name}` : "Assign to me"}
        </button>
      )}
      {error && <p role="alert" className="mt-1.5 text-[13.5px] text-danger">{error}</p>}
    </div>
  );
}
