"use client";

import { useRef, useState } from "react";

import { checkFile, type FileCheck } from "./api";
import type { CheckedFile } from "./files";
import { useI18n } from "./i18n";
import { CheckIcon, Field, inputClass, inputTone, Notice, Spinner } from "./ui";

export type DocSlot = "repair_estimate" | "constat" | "garage_invoice";

export const ROWS: DocSlot[] = ["repair_estimate", "constat", "garage_invoice"];

/**
 * The row of a dropped document, from what the backend read in it (estimate, invoice or constat). An unknown
 * document goes to the first free row.
 */
function slotFor(check: FileCheck, taken: Set<DocSlot>): DocSlot {
  if (check.doc_kind === "invoice") return "garage_invoice";
  if (check.doc_kind === "constat") return "constat";
  if (check.doc_kind === "estimate" || !taken.has("repair_estimate")) return "repair_estimate";
  return taken.has("garage_invoice") ? "constat" : "garage_invoice";
}

function DocIcon({ className = "h-5 w-5" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth={1.7} strokeLinejoin="round" aria-hidden>
      <path d="M6 3h8l4 4v14H6z" /><path d="M14 3v4h4M9 12h6M9 16h6" strokeLinecap="round" />
    </svg>
  );
}

/** '1850', '1 850,50', '1850.5' -> a number; NaN when it is not one. */
export const parseAmount = (v: string) => Number(v.replace(/\s/g, "").replace(",", "."));

/**
 * Screen 4, 'Documents': one drop zone (several files at once), the three expected documents with what was
 * read in each and their own Add / Replace button, and the amount claimed. The rule, said the same way in the
 * label and the error: the amount is required; a repair estimate is recommended, and when its total can be read
 * it fills the amount in.
 */
export function DocumentsStep({
  files, onAdd, onRemove, estimateRecommended, amount, onAmount, error,
}: {
  files: Partial<Record<DocSlot, CheckedFile>>;
  onAdd: (slot: DocSlot, file: File, check: FileCheck) => void;
  onRemove: (slot: DocSlot) => void;
  estimateRecommended: boolean;
  amount: string;
  onAmount: (v: string, fromEstimate: boolean) => void;
  error?: string;
}) {
  const { t, note, money } = useI18n();
  const input = useRef<HTMLInputElement>(null);
  const rowInput = useRef<HTMLInputElement>(null);
  const [rowSlot, setRowSlot] = useState<DocSlot>("repair_estimate");
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(0);
  const [uploadError, setUploadError] = useState<string | null>(null);

  /** Check one file (with its row when known), put it in its row, and fill the amount from the estimate. */
  async function takeOne(file: File, taken: Set<DocSlot>, slot?: DocSlot) {
    setBusy((n) => n + 1);
    try {
      // A photo cannot be read before sending: check it as a document for the row it will go to.
      const firstFree = ROWS.find((r) => !taken.has(r)) ?? "repair_estimate";
      const sent = slot ?? (file.type.startsWith("image/") ? firstFree : undefined);
      const check = await checkFile(file, sent);
      const row = slot ?? slotFor(check, taken);
      taken.add(row);
      onAdd(row, file, check);
      // The amount field is in euros: only a total in euros fills it in.
      const euros = !check.currency || check.currency === "EUR";
      if (row === "repair_estimate" && check.amount_eur && euros) onAmount(String(check.amount_eur), true);
    } catch (e) {
      setUploadError(e instanceof Error ? e.message : t.uploadFailed);
    } finally {
      setBusy((n) => n - 1);
    }
  }

  async function take(list: FileList | null, slot?: DocSlot) {
    if (!list?.length) return;
    setUploadError(null);
    const taken = new Set(Object.keys(files) as DocSlot[]);
    if (slot) taken.delete(slot);
    for (const file of Array.from(list)) await takeOne(file, taken, slot);
  }

  const estimate = files.repair_estimate?.check;
  const estimateEuros = !estimate?.currency || estimate.currency === "EUR";
  const fromEstimate = estimate?.amount_eur != null && estimateEuros && parseAmount(amount) === estimate.amount_eur;

  return (
    <div className="space-y-6">
      <input ref={input} type="file" multiple accept=".pdf,.txt,image/*" className="hidden" tabIndex={-1} aria-hidden
             onChange={(e) => { void take(e.target.files); e.target.value = ""; }} />
      <input ref={rowInput} type="file" accept=".pdf,.txt,image/*" className="hidden" tabIndex={-1} aria-hidden
             onChange={(e) => { void take(e.target.files, rowSlot); e.target.value = ""; }} />
      <div
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => { e.preventDefault(); setDragging(false); void take(e.dataTransfer.files); }}
        className={`flex flex-col items-center justify-center rounded-[var(--radius-card)] border-[1.5px] border-dashed px-6 py-9 text-center transition ${
          dragging ? "border-brand bg-brand-soft" : "border-line-2 bg-surface"}`}
      >
        <span className="flex h-11 w-11 items-center justify-center rounded-full bg-paper-2 text-ink-2">
          {busy ? <Spinner className="h-5 w-5" /> : <DocIcon />}
        </span>
        <div className="mt-3 text-[16px] font-semibold text-ink" aria-live="polite">{busy ? t.dropReading : t.dropTitle}</div>
        <div className="mt-1 text-[15px] text-ink-2">
          {t.dropOr}{" "}
          <button type="button" onClick={() => input.current?.click()} className="font-semibold text-brand underline decoration-brand/30 underline-offset-4 hover:decoration-brand">
            {t.browse}
          </button>
        </div>
        <div className="mt-2 text-[13px] text-ink-3">{t.dropTypes}</div>
      </div>
      {uploadError && <p role="alert" className="text-[14px] text-danger">{uploadError}</p>}

      <ul className="divide-y divide-line overflow-hidden rounded-[var(--radius-card)] border border-line bg-surface">
        {ROWS.map((slot) => {
          const item = files[slot];
          const { title, hint } = t.docRows[slot];
          const low = item?.check?.quality === "low" || !!item?.error;
          const recommended = slot === "repair_estimate" && estimateRecommended;
          return (
            <li key={slot} id={`doc-${slot}`} className="flex items-center gap-4 px-4 py-4 sm:px-5">
              <span className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full ${
                !item ? "border border-dashed border-line-2 text-ink-3" : low ? "bg-attention text-white" : item.check ? "bg-ok-soft text-ok" : "bg-paper-2 text-ink-3"}`}>
                {!item ? <DocIcon className="h-4 w-4" /> : low ? <span className="text-[13px] font-bold">!</span> : item.check ? <CheckIcon /> : <Spinner className="h-4 w-4" />}
              </span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-baseline gap-x-2">
                  <span className="text-[15.5px] font-semibold text-ink">{title}</span>
                  {!item && (
                    <span className={`text-[12.5px] font-semibold uppercase tracking-wide ${recommended ? "text-warn" : "text-ink-3"}`}>
                      {recommended ? t.recommended : t.optional}
                    </span>
                  )}
                </div>
                <div className={`text-[14px] leading-snug ${low ? "font-medium text-warn" : "text-ink-3"}`}>
                  {item ? <><span className="break-all text-ink-2">{item.file.name}</span> · {item.error ? t.couldNotCheck(item.error) : item.check ? note(item.check) : t.reading}</> : hint}
                </div>
              </div>
              <button type="button" onClick={() => { setRowSlot(slot); rowInput.current?.click(); }}
                      aria-label={`${item ? t.replacePhoto : t.addFile}: ${title}`}
                      className="h-9 shrink-0 rounded-[var(--radius-field)] border border-line-2 px-3 text-[14px] font-semibold text-ink transition hover:bg-paper-2">
                {item ? t.replacePhoto : t.addFile}
              </button>
              {item && (
                <button type="button" onClick={() => onRemove(slot)} aria-label={t.remove(title)}
                        className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-ink-3 transition hover:bg-danger-soft hover:text-danger">
                  <svg viewBox="0 0 20 20" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" aria-hidden>
                    <path d="m5 5 10 10M15 5 5 15" />
                  </svg>
                </button>
              )}
            </li>
          );
        })}
      </ul>
      {estimateRecommended && !files.repair_estimate && <Notice tone="info">{t.estimateRecommended}</Notice>}

      <div className="max-w-sm">
        <Field id="field-amount" label={t.amountLabel} required error={error}
               hint={fromEstimate ? t.amountHint : estimate?.amount_eur != null ? t.amountFromEstimate(money(estimate.amount_eur, estimate.currency)) : t.amountHintEmpty}>
          {(field) => (
            <span className="relative block">
              <input {...field} className={`${inputClass} ${inputTone(error)} pr-12 text-right font-semibold tabular`} inputMode="decimal"
                     value={amount} placeholder="0" autoComplete="off"
                     onChange={(e) => onAmount(e.target.value.replace(/[^0-9.,\s]/g, ""), false)} />
              <span aria-hidden className="pointer-events-none absolute right-4 top-1/2 -translate-y-1/2 text-[16px] font-semibold text-ink-3">€</span>
            </span>
          )}
        </Field>
      </div>
    </div>
  );
}
