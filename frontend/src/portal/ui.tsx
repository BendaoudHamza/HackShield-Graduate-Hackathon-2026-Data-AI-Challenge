import type { ReactNode } from "react";

/** The VeriClaim shield logo in the header. */
export function ShieldLogo() {
  return (
    <svg viewBox="0 0 24 24" className="h-8 w-8" fill="none" stroke="#2563eb" strokeWidth={1.8} aria-hidden>
      <path d="M12 2.8 4.5 5.6v5.6c0 4.6 3.1 8.6 7.5 10 4.4-1.4 7.5-5.4 7.5-10V5.6L12 2.8Z" strokeLinejoin="round" />
      <path d="m8.6 11.9 2.4 2.4 4.5-4.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/** A check mark, used in the green circles of finished steps. */
export function CheckIcon({ className = "h-4 w-4" }: { className?: string }) {
  return (
    <svg viewBox="0 0 20 20" className={className} fill="none" stroke="currentColor" strokeWidth={2.4} aria-hidden>
      <path d="m5 10.5 3.2 3.2L15 7" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/** A form field: the label above, the input (children) below, and an optional hint under it. */
export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="block">
      <span className="mb-2 block text-[15px] font-medium text-slate-900">{label}</span>
      {children}
      {hint && <span className="mt-1.5 block text-sm text-slate-500">{hint}</span>}
    </label>
  );
}

/** The look shared by every text input and select. */
export const inputClass =
  "h-[52px] w-full rounded-lg border border-slate-300 bg-white px-4 text-base text-slate-900 outline-none transition focus:border-slate-900 focus:ring-1 focus:ring-slate-900";

/** A colored message box with an icon: green (ok), orange (warn), red (error) or grey (info). */
export function Notice({ tone, children }: { tone: "ok" | "warn" | "error" | "info"; children: ReactNode }) {
  const styles = {
    ok: "bg-emerald-50 text-emerald-900",
    warn: "bg-amber-50 text-amber-900",
    error: "bg-rose-50 text-rose-900",
    info: "bg-slate-100 text-slate-700",
  }[tone];
  const icon = {
    ok: "border-emerald-700 text-emerald-700",
    warn: "border-amber-700 text-amber-700",
    error: "border-rose-700 text-rose-700",
    info: "border-slate-500 text-slate-500",
  }[tone];
  return (
    <div className={`flex items-start gap-3 rounded-lg px-5 py-4 text-[15px] ${styles}`}>
      <span className={`mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border-2 ${icon}`}>
        {tone === "ok" ? <CheckIcon className="h-3.5 w-3.5" /> : <span className="text-xs font-bold">!</span>}
      </span>
      <div>{children}</div>
    </div>
  );
}

/** The grey car drawing shown in a photo card before a photo is added. */
export function CarSilhouette({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 240 90" className={className} aria-hidden>
      <path d="M12 70 L40 40 Q50 30 70 30 L160 30 Q178 30 192 42 L228 70 Z" fill="#c4cad3" />
      <circle cx="68" cy="72" r="13" fill="#5b6472" />
      <circle cx="178" cy="72" r="13" fill="#5b6472" />
    </svg>
  );
}
