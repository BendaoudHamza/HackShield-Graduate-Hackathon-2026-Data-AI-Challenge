"use client";

import type { ButtonHTMLAttributes, ReactNode } from "react";

import type { IncidentType } from "./api";
import { useI18n, type Locale } from "./i18n";

/** The VeriClaim mark: a shield drawn with one line and a check inside. */
export function Logo({ className = "h-7 w-7" }: { className?: string }) {
  return (
    <svg viewBox="0 0 28 28" className={className} fill="none" aria-hidden>
      <path d="M14 2.5 4.5 6v7.2c0 5.8 4 10.4 9.5 12.3 5.5-1.9 9.5-6.5 9.5-12.3V6L14 2.5Z" fill="var(--color-brand)" />
      <path d="m9.6 14.2 3 3 5.9-6.2" stroke="#f6f4ef" strokeWidth={2.2} strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/** The name next to the mark, in the display serif. */
export function Wordmark({ sub }: { sub?: string }) {
  return (
    <span className="flex items-center gap-2.5">
      <Logo />
      <span className="font-serif text-[21px] font-semibold tracking-[-0.02em] text-ink">VeriClaim</span>
      {sub && <span className="hidden border-l border-line-2 pl-2.5 text-[15px] text-ink-3 sm:inline">{sub}</span>}
    </span>
  );
}

export function CheckIcon({ className = "h-4 w-4" }: { className?: string }) {
  return (
    <svg viewBox="0 0 20 20" className={className} fill="none" stroke="currentColor" strokeWidth={2.4} aria-hidden>
      <path d="m5 10.5 3.2 3.2L15 7" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/** EN | FR, saved on the device. */
export function LanguageSwitch() {
  const { locale, setLocale, t } = useI18n();
  const options: Locale[] = ["en", "fr"];
  return (
    <div role="radiogroup" aria-label={t.language} className="flex rounded-full border border-line bg-surface p-0.5 text-[13px] font-semibold">
      {options.map((l) => (
        <button
          key={l}
          type="button"
          role="radio"
          aria-checked={locale === l}
          onClick={() => setLocale(l)}
          className={`h-7 min-w-9 rounded-full px-2.5 uppercase tracking-wide transition ${
            locale === l ? "bg-brand text-white" : "text-ink-3 hover:text-ink"}`}
        >
          {l}
        </button>
      ))}
    </div>
  );
}

type ButtonKind = "primary" | "outline" | "secondary" | "quiet";

/** One filled primary button per screen; Back and the other actions are outlined or quiet, never filled. */
const BUTTON: Record<ButtonKind, string> = {
  primary: "bg-brand text-white hover:bg-brand-hover disabled:bg-ink-4",
  outline: "border border-brand bg-transparent text-brand hover:bg-brand-soft disabled:border-ink-4 disabled:text-ink-4",
  secondary: "border border-line-2 bg-surface text-ink hover:bg-paper-2 disabled:text-ink-4",
  quiet: "text-ink-2 hover:bg-paper-2 hover:text-ink disabled:text-ink-4 disabled:hover:bg-transparent",
};

/** The look of a button, for a link that acts as one (for example "Declare a claim" on the home page). */
export const buttonLook = (kind: ButtonKind = "primary") =>
  `inline-flex h-12 items-center justify-center gap-2 rounded-[var(--radius-field)] px-6 text-[16px] font-semibold transition ${BUTTON[kind]}`;

export function Button({ kind = "primary", className = "", ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { kind?: ButtonKind }) {
  return (
    <button
      type="button"
      {...props}
      className={`inline-flex h-12 items-center justify-center gap-2 rounded-[var(--radius-field)] px-6 text-[16px] font-semibold transition disabled:cursor-not-allowed ${BUTTON[kind]} ${className}`}
    />
  );
}

/** What a Field gives its input, so the label, hint and error are announced with it. */
export interface FieldInput {
  id: string;
  "aria-invalid": boolean | undefined;
  "aria-describedby": string | undefined;
  "aria-required": boolean | undefined;
}

/**
 * A form field: the label above (with a * when required, or 'Optional'), the input below, then the hint and, when
 * there is one, the error in red. The input gets its id and aria attributes from `children`.
 */
export function Field({ id, label, children, hint, optional, required, error }: {
  id: string;
  label: string;
  children: (input: FieldInput) => ReactNode;
  hint?: ReactNode;
  optional?: string;
  required?: boolean;
  error?: string | null;
}) {
  const { t } = useI18n();
  const described = [hint ? `${id}-hint` : "", error ? `${id}-error` : ""].filter(Boolean).join(" ") || undefined;
  return (
    <div>
      <label htmlFor={id} className="mb-2 flex items-baseline justify-between gap-3">
        <span className="text-[15px] font-semibold text-ink">
          {label}
          {required && <><span aria-hidden className="ml-0.5 text-danger">*</span><span className="sr-only"> ({t.required})</span></>}
        </span>
        {optional && <span className="text-[13px] text-ink-3">{optional}</span>}
      </label>
      {children({ id, "aria-invalid": error ? true : undefined, "aria-describedby": described, "aria-required": required || undefined })}
      {error && <FieldError id={`${id}-error`}>{error}</FieldError>}
      {hint && <span id={`${id}-hint`} className="mt-2 block text-[14px] leading-snug text-ink-3">{hint}</span>}
    </div>
  );
}

/** A red message under a field, with an icon so it is not told by colour alone. */
export function FieldError({ id, children }: { id?: string; children: ReactNode }) {
  return (
    <p id={id} className="mt-2 flex items-start gap-1.5 text-[14.5px] font-medium leading-snug text-danger">
      <span aria-hidden className="mt-[3px] flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-danger text-[10.5px] font-bold text-white">!</span>
      {children}
    </p>
  );
}

/** The look shared by every text input. */
export const inputClass =
  "h-12 w-full rounded-[var(--radius-field)] border bg-surface px-4 text-[16px] text-ink outline-none transition " +
  "placeholder:text-ink-3 focus:ring-2";

/** The input border: red when the answer is wrong, the usual grey otherwise. */
export function inputTone(error?: string | null | boolean) {
  return error
    ? "border-danger ring-1 ring-danger/30 focus:border-danger focus:ring-danger/20"
    : "border-line-2 hover:border-ink-4 focus:border-brand focus:ring-brand/15";
}

const TONE = {
  ok: { box: "border-ok/25 bg-ok-soft", icon: "bg-ok text-white" },
  warn: { box: "border-attention/30 bg-warn-soft", icon: "bg-attention text-white" },
  error: { box: "border-danger/25 bg-danger-soft", icon: "bg-danger text-white" },
  info: { box: "border-line bg-info-soft", icon: "bg-ink-3 text-white" },
};

/** A message with a small round icon: green (ok), ochre (warn), red (error) or grey (info). */
export function Notice({ tone, children, live }: { tone: keyof typeof TONE; children: ReactNode; live?: boolean }) {
  return (
    <div role={live ? "status" : undefined}
         className={`flex items-start gap-3 rounded-[var(--radius-field)] border px-4 py-3.5 text-[15px] leading-normal text-ink ${TONE[tone].box}`}>
      <span className={`mt-px flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[12px] font-bold ${TONE[tone].icon}`} aria-hidden>
        {tone === "ok" ? <CheckIcon className="h-3 w-3" /> : tone === "info" ? "i" : "!"}
      </span>
      <div>{children}</div>
    </div>
  );
}

/** Where one upload stands: its bytes being sent (with the share sent), being checked, checked, to fix, or failed. */
export type UploadState =
  | { phase: "sending"; fraction: number }
  | { phase: "checking" }
  | { phase: "done" }
  | { phase: "fix" }
  | { phase: "failed" };

const UPLOAD_BAR = { sending: "bg-brand", checking: "bg-brand/60", done: "bg-ok", fix: "bg-attention", failed: "bg-danger" };
const UPLOAD_TEXT = { sending: "text-ink-2", checking: "text-ink-3", done: "text-ok", fix: "text-warn", failed: "text-danger" };

/**
 * One upload's progress bar, with what it means in words (the colour is never the only sign): it fills with the
 * share of the file sent, pulses while the server checks it, then shows the result in full.
 */
export function UploadBar({ state, label, className = "" }: { state: UploadState; label: string; className?: string }) {
  const percent = state.phase === "sending" ? Math.round(state.fraction * 100) : 100;
  return (
    <div className={className}>
      <div className="flex items-baseline justify-between gap-3 text-[13.5px] font-medium">
        <span className={UPLOAD_TEXT[state.phase]}>{label}</span>
        {state.phase === "sending" && <span aria-hidden className="tabular shrink-0 text-ink-3">{percent}%</span>}
      </div>
      <div role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100}
           aria-valuenow={state.phase === "checking" ? undefined : percent}
           className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-paper-2">
        <div className={`h-full rounded-full transition-[width] duration-200 ${UPLOAD_BAR[state.phase]} ${
               state.phase === "checking" ? "motion-safe:animate-pulse" : ""}`}
             style={{ width: `${state.phase === "sending" ? Math.max(percent, 3) : 100}%` }} />
      </div>
    </div>
  );
}

/** A thin spinner for 'checking' and 'reading' states. */
export function Spinner({ className = "h-4 w-4" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={`animate-spin ${className}`} fill="none" aria-hidden>
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeOpacity="0.2" strokeWidth="3" />
      <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
    </svg>
  );
}

const STROKE = { fill: "none", stroke: "currentColor", strokeWidth: 1.6, strokeLinecap: "round", strokeLinejoin: "round" } as const;

/** One line icon per kind of event. */
export function EventIcon({ type, className = "h-7 w-7" }: { type: IncidentType; className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden {...STROKE}>
      {type === "collision" && (
        <>
          <path d="M3 22v-4l2.5-5.2c.5-1.1 1.5-1.8 2.7-1.8h8.6c1.2 0 2.2.7 2.7 1.8L22 18v4" />
          <path d="M3 22h19M7 15.5h11" />
          <circle cx="8" cy="23" r="2" />
          <circle cx="17" cy="23" r="2" />
          <path d="m25.5 12.5 2-2M26 18h3.5M25.5 23.5l2 2" />
        </>
      )}
      {type === "theft" && (
        <>
          <circle cx="11" cy="16" r="5" />
          <circle cx="11" cy="16" r="1.4" />
          <path d="M16 16h12M24 16v3.5M27.5 16v2.5" />
        </>
      )}
      {type === "glass" && (
        <>
          <path d="M5 22.5 8.5 10.5c.3-1 1.2-1.6 2.2-1.6h10.6c1 0 1.9.6 2.2 1.6L27 22.5c-7.2-1.6-14.8-1.6-22 0Z" />
          <path d="m16 9.5-1.6 4.2 3 1.4-2.2 4.3M17.4 15.1l3.4-.8" />
        </>
      )}
      {type === "mechanical_failure" && (
        <>
          <path d="M19.5 6.5a5.5 5.5 0 0 0-5.2 7.3L6.4 21.7a2 2 0 0 0 2.8 2.8l7.9-7.9a5.5 5.5 0 0 0 7.3-5.2l-3.3 3.3-3.3-.8-.8-3.3 3.3-3.3a5.5 5.5 0 0 0-.8-.1Z" />
        </>
      )}
    </svg>
  );
}

/** A framing guide for each photo: what the customer should see in the viewfinder. */
export function PhotoGuide({ slot, className = "" }: { slot: string; className?: string }) {
  const corners = (
    <g stroke="var(--color-ink-4)" strokeWidth={2} fill="none" strokeLinecap="round">
      <path d="M14 30V16h14M146 16h14v14M160 82v14h-14M28 96H14V82" />
    </g>
  );
  return (
    <svg viewBox="0 0 174 112" className={className} aria-hidden>
      {corners}
      {slot === "damage_closeup" && (
        <g fill="none" strokeLinecap="round" strokeLinejoin="round">
          <path d="M34 80c22-6 52-9 106-7" stroke="var(--color-line-2)" strokeWidth={2} />
          <path d="M40 62c26-7 58-10 96-7" stroke="var(--color-line-2)" strokeWidth={2} />
          <path d="m70 52 10 8 6-7 9 11 8-6 9 9" stroke="var(--color-danger)" strokeWidth={2.4} />
          <circle cx="92" cy="60" r="22" stroke="var(--color-danger)" strokeOpacity={0.35} strokeWidth={1.5} strokeDasharray="3 4" />
        </g>
      )}
      {slot === "whole_car" && (
        <g fill="none" stroke="var(--color-ink-3)" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round">
          <path d="M32 74v-8l8-14c1.6-2.8 4.6-4.5 7.8-4.5h42.4c3.6 0 6.9 1.9 8.7 5l8.1 13.5 18 3c3.5.6 6 3.6 6 7.1V74" />
          <path d="M32 74h108M58 48l-4 18M92 48v18M50 66h68" />
          <circle cx="54" cy="76" r="7.5" fill="var(--color-surface)" />
          <circle cx="120" cy="76" r="7.5" fill="var(--color-surface)" />
        </g>
      )}
      {slot === "number_plate" && (
        <g>
          <rect x="37" y="40" width="100" height="32" rx="4" fill="var(--color-surface)" stroke="var(--color-ink-3)" strokeWidth={2} />
          <rect x="37" y="40" width="14" height="32" rx="4" fill="var(--color-brand)" opacity={0.85} />
          <g fill="var(--color-ink-3)">
            {[60, 71, 82, 98, 109, 120].map((x) => <rect key={x} x={x} y="50" width="7" height="12" rx="1.5" />)}
          </g>
        </g>
      )}
    </svg>
  );
}
