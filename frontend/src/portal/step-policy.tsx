"use client";

import { useEffect, useRef, useState, type KeyboardEvent } from "react";

import { checkPolicy, COVERAGE_FOR_TYPE, EMAIL_RE, EVENT_ORDER, LIMITS, validPhone, type IncidentType, type PolicyCheck } from "./api";
import { useI18n } from "./i18n";
import { EventIcon, Field, FieldError, inputClass, inputTone, Notice, Spinner, type FieldInput } from "./ui";

export interface PolicyFields {
  policyId: string;
  date: string; // 'YYYY-MM-DD' once the typed date is valid, '' otherwise
  dateText: string; // what the customer typed: dd/mm/yyyy
  place: string;
  type: IncidentType | ""; // no default: the customer must choose
  email: string;
  phone: string;
}

export const EMPTY_POLICY: PolicyFields = { policyId: "", date: "", dateText: "", place: "", type: "", email: "", phone: "" };

/** The fields of screen 1, in the order they are shown (the first wrong one gets the focus). */
export const POLICY_FIELDS = ["policyId", "date", "place", "type", "email", "phone"] as const;
export type PolicyField = (typeof POLICY_FIELDS)[number];

/** The id of a field's input, to focus it. */
export const fieldId = (name: string) => `field-${name}`;

/** Today as 'YYYY-MM-DD', in the customer's time zone. */
export function todayIso() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

/** '17/11/2026' (also 17.11.2026, 17-11-2026 or 2026-11-17) -> '2026-11-17'; null when it is not a real day. */
export function parseDay(text: string): string | null {
  const v = text.trim();
  let y: number, m: number, d: number;
  const iso = /^(\d{4})-(\d{1,2})-(\d{1,2})$/.exec(v);
  const dmy = /^(\d{1,2})[/.\-\s](\d{1,2})[/.\-\s](\d{4})$/.exec(v);
  if (iso) [y, m, d] = [Number(iso[1]), Number(iso[2]), Number(iso[3])];
  else if (dmy) [d, m, y] = [Number(dmy[1]), Number(dmy[2]), Number(dmy[3])];
  else return null;
  const date = new Date(y, m - 1, d);
  if (date.getFullYear() !== y || date.getMonth() !== m - 1 || date.getDate() !== d || y < 1900) return null;
  return `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
}

/** '2026-11-17' -> '17/11/2026'. */
export const toDayText = (iso: string) => (iso ? iso.slice(0, 10).split("-").reverse().join("/") : "");

type Dict = ReturnType<typeof useI18n>["t"];

/** What is wrong on screen 1, field by field, in the order shown. Empty when the customer can go on. */
export function policyErrors(v: PolicyFields, t: Dict): Partial<Record<PolicyField, string>> {
  const errors: Partial<Record<PolicyField, string>> = {};
  if (!v.policyId.trim()) errors.policyId = t.needPolicy;
  else if (v.policyId.trim().length > LIMITS.policyId) errors.policyId = t.tooLong(LIMITS.policyId);
  if (!v.dateText.trim()) errors.date = t.needDate;
  else if (!v.date) errors.date = t.badDate;
  else if (v.date > todayIso()) errors.date = t.futureDate;
  if (!v.place.trim()) errors.place = t.needPlace;
  else if (v.place.trim().length > LIMITS.place) errors.place = t.tooLong(LIMITS.place);
  if (!v.type) errors.type = t.needType;
  if (!v.email.trim()) errors.email = t.needEmail;
  else if (!EMAIL_RE.test(v.email.trim())) errors.email = t.badEmail;
  if (v.phone.trim() && !validPhone(v.phone)) errors.phone = t.badPhone;
  return errors;
}

export type Lookup = { key: string; result?: PolicyCheck; error?: string };

/**
 * Check the policy with the backend 350 ms after the customer stops typing. `checking` stays true until the
 * answer for the current number and date has arrived, so Continue can wait for it.
 */
export function usePolicyLookup(policyId: string, date: string) {
  const [lookup, setLookup] = useState<Lookup | null>(null);
  const id = policyId.trim();
  const key = `${id}|${date}`;
  useEffect(() => {
    if (!id) return;
    const timer = setTimeout(() => {
      checkPolicy(id, date)
        .then((result) => setLookup({ key, result }))
        .catch((error: Error) => setLookup({ key, error: error.message }));
    }, 350);
    return () => clearTimeout(timer);
  }, [key, id, date]);
  const current = id && lookup?.key === key ? lookup : null;
  return { lookup: current, checking: !!id && !current };
}

/** Is this kind of event covered by the policy found? null when no policy is known. */
export function covers(p: PolicyCheck | undefined, type: IncidentType): boolean | null {
  if (!p?.found) return null;
  const guarantee = COVERAGE_FOR_TYPE[type];
  return guarantee !== null && p.coverage.includes(guarantee);
}

/**
 * The four kinds of event as cards (a radio group): one tap, a picture and a short example each. Arrow keys
 * move the choice, as in any radio group. With no choice yet, the first card takes the Tab focus. A card the
 * policy does not cover says so, and the warning for the chosen one is right under the cards.
 */
function EventChoice({ value, onChange, policy, error }: {
  value: IncidentType | "";
  onChange: (t: IncidentType) => void;
  policy: PolicyCheck | undefined;
  error?: string;
}) {
  const { t } = useI18n();
  const refs = useRef<(HTMLButtonElement | null)[]>([]);

  function onKey(e: KeyboardEvent, i: number) {
    const step = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : e.key === "ArrowLeft" || e.key === "ArrowUp" ? -1 : 0;
    if (!step) return;
    e.preventDefault();
    const next = (i + step + EVENT_ORDER.length) % EVENT_ORDER.length;
    onChange(EVENT_ORDER[next]);
    refs.current[next]?.focus();
  }

  const chosenCovered = value ? covers(policy, value) : null;
  const errorId = `${fieldId("type")}-error`;
  return (
    <fieldset>
      <legend className="mb-3 text-[15px] font-semibold text-ink">
        {t.eventQuestion}
        <span aria-hidden className="ml-0.5 text-danger">*</span><span className="sr-only"> ({t.required})</span>
      </legend>
      <div id={fieldId("type")} role="radiogroup" aria-label={t.eventQuestion} aria-required aria-invalid={error ? true : undefined}
           aria-describedby={error ? errorId : undefined} tabIndex={-1}
           className={`grid grid-cols-2 gap-3 rounded-[var(--radius-card)] lg:grid-cols-4 ${error ? "outline outline-2 outline-offset-4 outline-danger/60" : ""}`}>
        {EVENT_ORDER.map((type, i) => {
          const checked = value === type;
          const covered = covers(policy, type);
          const { label, hint } = t.events[type];
          return (
            <button
              key={type}
              ref={(el) => { refs.current[i] = el; }}
              type="button"
              role="radio"
              aria-checked={checked}
              aria-label={`${label}. ${hint}${covered === false ? `. ${t.notCovered[type]}` : ""}`}
              tabIndex={checked || (!value && i === 0) ? 0 : -1}
              onClick={() => onChange(type)}
              onKeyDown={(e) => onKey(e, i)}
              className={`group relative flex min-h-[132px] flex-col items-start rounded-[var(--radius-card)] border p-4 text-left transition ${
                checked ? "border-brand bg-brand-soft shadow-[inset_0_0_0_1px_var(--color-brand)]" : "border-line bg-surface hover:border-line-2 hover:bg-paper-2/40"}`}
            >
              <span className={`flex h-12 w-12 items-center justify-center rounded-full ${checked ? "bg-brand text-white" : "bg-paper-2 text-ink-2"}`}>
                <EventIcon type={type} className="h-7 w-7" />
              </span>
              <span className="mt-3 text-[16px] font-semibold text-ink">{label}</span>
              <span className="mt-0.5 text-[13.5px] leading-snug text-ink-3">{hint}</span>
              {covered === false && (
                <span aria-hidden className="mt-2 rounded-full border border-attention/40 bg-warn-soft px-2 py-0.5 text-[12px] font-semibold text-warn">
                  {t.notCoveredTag}
                </span>
              )}
              <span aria-hidden className={`absolute right-3.5 top-3.5 h-4 w-4 rounded-full border-2 ${
                checked ? "border-brand bg-brand shadow-[inset_0_0_0_2.5px_var(--color-brand-soft)]" : "border-line-2 bg-surface"}`} />
            </button>
          );
        })}
      </div>
      {error && <FieldError id={errorId}>{error}</FieldError>}
      {value && chosenCovered === false && (
        <div className="mt-3"><Notice tone="warn" live><strong>{t.notCovered[value]}</strong> {t.notCoveredMore}</Notice></div>
      )}
    </fieldset>
  );
}

/** What the policy check says, under the policy number. Not found stops the claim: only a known policy is claimed on. */
function PolicyStatus({ value, lookup, checking }: { value: PolicyFields; lookup: Lookup | null; checking: boolean }) {
  const { t, day, money } = useI18n();
  if (checking) {
    return <p className="flex items-center gap-2 text-[14px] text-ink-3" role="status"><Spinner /> {t.checkingPolicy}</p>;
  }
  if (!lookup) return null;
  if (lookup.error) return <Notice tone="info" live>{t.policyCheckFailed(lookup.error)}</Notice>;
  const p = lookup.result!;
  if (!p.found) {
    return <Notice tone="error" live><strong>{t.policyNotFound}</strong> {t.policyNotFoundText}</Notice>;
  }
  if (value.date && p.active_on_incident_date === false) {
    return (
      <Notice tone="warn" live>
        <strong>{t.policyNotActive(day(value.date))}</strong> {t.policyRuns(day(p.effective_from!), day(p.effective_to!))}
      </Notice>
    );
  }
  // The deductible only matters when the event is covered (or not chosen yet).
  const covered = value.type ? covers(p, value.type) : null;
  return (
    <Notice tone="ok" live>
      <strong>{t.policyFound}</strong>
      {value.date && ` ${t.activeOn(day(value.date))}`}
      {covered !== false && p.deductible_eur != null && ` ${t.deductible(money(p.deductible_eur))}`}
    </Notice>
  );
}

/** The date, typed as dd/mm/yyyy, with a calendar button that opens the browser's date picker. */
function DateInput({ value, onChange, input }: {
  value: PolicyFields;
  onChange: (patch: Partial<PolicyFields>) => void;
  input: FieldInput;
}) {
  const { t } = useI18n();
  const picker = useRef<HTMLInputElement>(null);
  return (
    <span className="relative block">
      <input {...input} className={`${inputClass} ${inputTone(input["aria-invalid"])} pr-12 tabular`} inputMode="numeric"
             autoComplete="off" placeholder={t.datePlaceholder} value={value.dateText} maxLength={10}
             onChange={(e) => {
               let text = e.target.value.replace(/[^0-9/.\-]/g, "");
               if (/^\d{8}$/.test(text)) text = `${text.slice(0, 2)}/${text.slice(2, 4)}/${text.slice(4)}`;
               onChange({ dateText: text, date: parseDay(text) ?? "" });
             }} />
      <button type="button" aria-label={t.openCalendar}
              onClick={() => { const el = picker.current; if (el) { try { el.showPicker(); } catch { el.focus(); } } }}
              className="absolute right-1.5 top-1/2 flex h-9 w-9 -translate-y-1/2 items-center justify-center rounded-[8px] text-ink-3 transition hover:bg-paper-2 hover:text-ink">
        <svg viewBox="0 0 20 20" className="h-[18px] w-[18px]" fill="none" stroke="currentColor" strokeWidth={1.7} aria-hidden>
          <rect x="3" y="4.5" width="14" height="12.5" rx="2" /><path d="M3 8.5h14M7 2.5v4M13 2.5v4" strokeLinecap="round" />
        </svg>
      </button>
      <input ref={picker} type="date" tabIndex={-1} aria-hidden max={todayIso()} value={value.date}
             className="pointer-events-none absolute bottom-0 right-0 h-0 w-0 opacity-0"
             onChange={(e) => onChange({ date: e.target.value, dateText: toDayText(e.target.value) })} />
    </span>
  );
}

/**
 * Screen 1: policy number (checked with the backend while the customer types), date, place, kind of event and
 * how to reach the customer. `errors` are shown once the customer has pressed Continue, and update as they type.
 */
export function PolicyStep({ value, onChange, lookup, checking, errors }: {
  value: PolicyFields;
  onChange: (v: PolicyFields) => void;
  lookup: Lookup | null;
  checking: boolean;
  errors: Partial<Record<PolicyField, string>>;
}) {
  const { t, longDay } = useI18n();
  const set = (patch: Partial<PolicyFields>) => onChange({ ...value, ...patch });

  return (
    <div className="space-y-12">
      <p className="-mt-6 text-[14px] text-ink-3">{t.requiredNote}</p>
      <div className="space-y-6">
      <div className="space-y-3">
        <Field id={fieldId("policyId")} label={t.policyNumber} hint={t.policyHint} required error={errors.policyId}>
          {(input) => (
            <input {...input} className={`${inputClass} ${inputTone(errors.policyId)} font-medium uppercase tracking-wide placeholder:normal-case placeholder:tracking-normal`}
                   value={value.policyId} spellCheck={false} autoComplete="off" autoCapitalize="characters"
                   onChange={(e) => set({ policyId: e.target.value.toUpperCase() })} />
          )}
        </Field>
        <PolicyStatus value={value} lookup={lookup} checking={checking} />
      </div>

      <div className="grid gap-6 sm:grid-cols-[minmax(0,240px)_minmax(0,1fr)]">
        <Field id={fieldId("date")} label={t.incidentDate} required error={errors.date}
               hint={errors.date ? undefined : value.date ? longDay(value.date) : t.datePlaceholder}>
          {(input) => <DateInput value={value} onChange={set} input={input} />}
        </Field>
        <Field id={fieldId("place")} label={t.place} required error={errors.place}>
          {(input) => (
            <input {...input} className={`${inputClass} ${inputTone(errors.place)}`} value={value.place} placeholder={t.placePlaceholder}
                   autoComplete="off" onChange={(e) => set({ place: e.target.value })} />
          )}
        </Field>
      </div>
      </div>

      <EventChoice value={value.type} onChange={(type) => set({ type })} policy={lookup?.result} error={errors.type} />

      <section className="space-y-6 border-t border-line pt-12" aria-labelledby="contact-title">
        <div>
          <h2 id="contact-title" className="text-[17px] font-semibold text-ink">{t.contactTitle}</h2>
          <p className="mt-0.5 text-[14.5px] text-ink-3">{t.contactIntro}</p>
        </div>
        <div className="grid gap-6 sm:grid-cols-2">
          <Field id={fieldId("email")} label={t.email} required error={errors.email}>
            {(input) => (
              <input {...input} type="email" className={`${inputClass} ${inputTone(errors.email)}`} value={value.email}
                     autoComplete="email" inputMode="email" spellCheck={false} onChange={(e) => set({ email: e.target.value })} />
            )}
          </Field>
          <Field id={fieldId("phone")} label={t.phone} optional={t.optional} error={errors.phone}>
            {(input) => (
              <input {...input} type="tel" className={`${inputClass} ${inputTone(errors.phone)}`} value={value.phone}
                     autoComplete="tel" inputMode="tel" onChange={(e) => set({ phone: e.target.value })} />
            )}
          </Field>
        </div>
      </section>
    </div>
  );
}
