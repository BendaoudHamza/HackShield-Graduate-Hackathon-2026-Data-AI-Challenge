"use client";

import { useEffect, useState } from "react";

import { checkPolicy, EVENT_TYPES, formatDay, type IncidentType, type PolicyCheck } from "./api";
import { Field, inputClass, Notice } from "./ui";

export interface PolicyFields {
  policyId: string;
  date: string;
  place: string;
  type: IncidentType;
}

type Lookup = { key: string; result?: PolicyCheck; error?: string };

/** Today's date as 'YYYY-MM-DD', used so the date picker cannot choose a day in the future. */
export function todayIso() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

/**
 * Screen 1, 'Policy and accident': policy number, date, place and kind of event. While the customer types, it
 * checks the policy with the backend and shows the green 'Policy found' box (or what is wrong).
 */
export function PolicyStep({ value, onChange }: { value: PolicyFields; onChange: (v: PolicyFields) => void }) {
  const [lookup, setLookup] = useState<Lookup | null>(null);
  const policyId = value.policyId.trim();
  const key = `${policyId}|${value.date}|${value.type}`;

  // Check the policy with the backend 350 ms after the customer stops typing (not at every key).
  useEffect(() => {
    if (!policyId) return;
    const timer = setTimeout(() => {
      checkPolicy(policyId, value.date, value.type)
        .then((result) => setLookup({ key, result }))
        .catch((error: Error) => setLookup({ key, error: error.message }));
    }, 350);
    return () => clearTimeout(timer);
  }, [key, policyId, value.date, value.type]);

  const current = lookup?.key === key ? lookup : null;
  const event = EVENT_TYPES.find((e) => e.value === value.type)!;
  /** Change some fields and keep the others. */
  const set = (patch: Partial<PolicyFields>) => onChange({ ...value, ...patch });

  return (
    <div className="max-w-[960px] space-y-6">
      <div className="grid gap-x-6 gap-y-6 md:grid-cols-2">
        <Field label="Policy number">
          <input className={inputClass} value={value.policyId} placeholder="POL-SYN-AUTO-001"
                 onChange={(e) => set({ policyId: e.target.value.toUpperCase() })} autoComplete="off" />
        </Field>
        <Field label="Date of the accident">
          <input type="date" className={inputClass} value={value.date} max={todayIso()}
                 onChange={(e) => set({ date: e.target.value })} />
        </Field>
        <Field label="Place">
          <input className={inputClass} value={value.place} placeholder="Street, car park, town"
                 onChange={(e) => set({ place: e.target.value })} />
        </Field>
        <Field label="What kind of event?">
          <select className={`${inputClass} appearance-auto`} value={value.type}
                  onChange={(e) => set({ type: e.target.value as IncidentType })}>
            {EVENT_TYPES.map((e) => (
              <option key={e.value} value={e.value}>{e.label}</option>
            ))}
          </select>
        </Field>
      </div>

      {policyId && current?.error && <Notice tone="error">We could not check your policy right now: {current.error}</Notice>}
      {policyId && current?.result && !current.result.found && (
        <Notice tone="error">
          <strong>Policy not found.</strong> Check the number on your contract: a claim can only be sent with a
          policy number we know.
        </Notice>
      )}
      {policyId && current?.result?.found && (() => {
        const p = current.result;
        if (value.date && p.active_on_incident_date === false) {
          return (
            <Notice tone="warn">
              <strong>Policy found, but not active on {formatDay(value.date)}.</strong> It runs from{" "}
              {formatDay(p.effective_from!)} to {formatDay(p.effective_to!)}.
            </Notice>
          );
        }
        return (
          <Notice tone={p.type_covered === false ? "warn" : "ok"}>
            <strong>Policy found.</strong>
            {value.date && ` Active on ${formatDay(value.date)}.`} {p.type_covered === false ? event.notCovered : event.covered}{" "}
            Your deductible is {p.deductible_eur?.toLocaleString("en-GB")} EUR.
          </Notice>
        );
      })()}
    </div>
  );
}
