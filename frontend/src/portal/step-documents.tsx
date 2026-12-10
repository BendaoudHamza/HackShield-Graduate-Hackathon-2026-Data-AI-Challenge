"use client";

import { useRef, useState } from "react";

import { checkFile, type FileCheck } from "./api";
import type { CheckedFile } from "./files";
import { Field, inputClass } from "./ui";

export type DocSlot = "repair_estimate" | "constat" | "garage_invoice";

/** The 3 document rows: repair estimate, constat amiable and garage invoice. */
const ROWS: { slot: DocSlot; title: string; hint: string }[] = [
  { slot: "repair_estimate", title: "Repair estimate", hint: "from your garage" },
  { slot: "constat", title: "Constat amiable", hint: "only if another vehicle was involved" },
  { slot: "garage_invoice", title: "Garage invoice", hint: "after the repair" },
];

/**
 * Choose the row of a dropped document from what the backend read in it (estimate, invoice or constat). An
 * unknown document goes to the first free row.
 */
function slotFor(check: FileCheck, taken: Set<DocSlot>): DocSlot {
  if (check.doc_kind === "invoice") return "garage_invoice";
  if (check.doc_kind === "constat") return "constat";
  if (check.doc_kind === "estimate" || !taken.has("repair_estimate")) return "repair_estimate";
  return taken.has("garage_invoice") ? "constat" : "garage_invoice";
}

/**
 * Screen 4, 'Documents': the drop zone, the list of documents with what was read in each, and the amount
 * claimed (filled from the estimate).
 */
export function DocumentsStep({
  files, onAdd, onRemove, estimateRequired, amount, onAmount,
}: {
  files: Partial<Record<DocSlot, CheckedFile>>;
  onAdd: (slot: DocSlot, file: File, check: FileCheck) => void;
  onRemove: (slot: DocSlot) => void;
  estimateRequired: boolean;
  amount: string;
  onAmount: (v: string) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(0);
  const [error, setError] = useState<string | null>(null);

  /**
   * Handle dropped or chosen files: check each one with the backend, put it in the right row, and fill the
   * amount from the repair estimate if it is still empty.
   */
  async function take(list: FileList | null) {
    if (!list?.length) return;
    setError(null);
    const taken = new Set(Object.keys(files) as DocSlot[]);
    for (const file of Array.from(list)) {
      setBusy((n) => n + 1);
      try {
        const check = await checkFile(file);
        const slot = slotFor(check, taken);
        taken.add(slot);
        onAdd(slot, file, check);
        if (slot === "repair_estimate" && check.amount_eur && !amount) onAmount(String(check.amount_eur));
      } catch (e) {
        setError(e instanceof Error ? e.message : "Upload failed");
      } finally {
        setBusy((n) => n - 1);
      }
    }
  }

  return (
    <div className="max-w-[1010px] space-y-6">
      <input ref={input} type="file" multiple accept=".pdf,.txt,image/*" className="hidden"
             onChange={(e) => { void take(e.target.files); e.target.value = ""; }} />
      <div
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => { e.preventDefault(); setDragging(false); void take(e.dataTransfer.files); }}
        className={`flex h-[165px] flex-col items-center justify-center rounded-xl border-2 border-dashed bg-white text-center transition ${
          dragging ? "border-blue-600 bg-blue-50" : "border-slate-300"}`}
      >
        <div className="text-lg font-semibold text-slate-900">{busy ? "Reading your document…" : "Drop files here"}</div>
        <div className="mt-1 text-[15px] text-slate-600">
          or{" "}
          <button type="button" onClick={() => input.current?.click()} className="text-blue-700 underline underline-offset-2">
            browse your device
          </button>
        </div>
      </div>
      {error && <p className="text-sm text-rose-700">{error}</p>}

      <ul className="divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white">
        {ROWS.map(({ slot, title, hint }) => {
          const item = files[slot];
          const low = item?.check?.quality === "low";
          const required = slot === "repair_estimate" && estimateRequired;
          return (
            <li key={slot} className="flex items-center gap-4 px-6 py-5">
              <span className={`h-3 w-3 shrink-0 rounded-full ${item ? (low ? "bg-orange-600" : "bg-emerald-600") : "bg-slate-400"}`} />
              <div className="min-w-0 flex-1 truncate text-[17px] text-slate-900">
                <strong className="font-semibold">{title}</strong> · {item ? item.file.name : hint}
              </div>
              <div className={`shrink-0 text-[15px] ${low ? "text-orange-700" : "text-slate-600"}`}>
                {item ? (item.check?.note ?? "Reading…") : required ? "Needed" : "Optional"}
              </div>
              {item && (
                <button type="button" onClick={() => onRemove(slot)} className="text-sm text-slate-400 hover:text-rose-700" aria-label={`Remove ${title}`}>
                  ✕
                </button>
              )}
            </li>
          );
        })}
      </ul>

      <div className="max-w-sm">
        <Field label="Amount you claim (EUR)" hint={files.repair_estimate?.check?.amount_eur ? "Filled from your repair estimate. You can change it." : undefined}>
          <input className={inputClass} inputMode="decimal" value={amount} placeholder="1850"
                 onChange={(e) => onAmount(e.target.value.replace(/[^0-9.,]/g, ""))} />
        </Field>
      </div>
    </div>
  );
}
