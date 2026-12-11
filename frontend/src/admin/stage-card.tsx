"use client";

import { useState } from "react";

import { setStage, type CustomerStage, type SetStage } from "./api";
import { type Role } from "./role";
import { Card } from "./ui";

const STAGES: { value: CustomerStage["stage"]; label: string }[] = [
  { value: "received", label: "Received" },
  { value: "reviewing", label: "Being reviewed" },
  { value: "expert", label: "Expert assigned" },
  { value: "decided", label: "Decision" },
];

/**
 * What the customer sees on 'Track my claim', and the buttons that move the claim on it: being reviewed, or an
 * expert assigned (with the expert's name, shown to the customer). A claims handler or the admin can change it,
 * until the decision is settled; the decision itself is made with a review.
 */
export function StageCard({ claimId, stage, role, onSaved }: {
  claimId: string;
  stage: CustomerStage;
  role: Role | null;
  onSaved: () => void;
}) {
  const canEdit = (role === "claims_handler" || role === "admin") && stage.can_change;
  const [expert, setExpert] = useState(stage.expert ?? "");
  const [busy, setBusy] = useState<SetStage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const at = STAGES.findIndex((s) => s.value === stage.stage);

  async function move(to: SetStage) {
    setBusy(to);
    setError(null);
    try {
      await setStage(claimId, { stage: to, expert: to === "expert" ? expert.trim() || null : null });
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : "The stage was not changed.");
    } finally {
      setBusy(null);
    }
  }

  const button = "h-10 rounded-[var(--radius-field)] px-4 text-[14.5px] font-semibold transition disabled:opacity-60";
  return (
    <Card title="What the customer sees" sub="The timeline on Track my claim">
      <ol className="flex flex-wrap gap-1.5" aria-label="Customer timeline">
        {STAGES.map((s, i) => (
          <li key={s.value} aria-current={i === at ? "step" : undefined}
              className={`rounded-[var(--radius-tag)] px-2 py-1 text-[13px] font-semibold ${
                i === at ? "bg-brand text-white" : i < at ? "bg-ok-soft text-ok" : "bg-paper-2 text-ink-3"}`}>
            {s.label}
          </li>
        ))}
      </ol>
      <p className="mt-3 text-[14.5px] text-ink-2">
        {stage.stage === "expert" ? `Expert assigned${stage.expert ? `: ${stage.expert}` : " (no name given)"}.`
          : stage.stage === "decided" ? (stage.by_person ? "Settled by a review." : "Decided automatically. Assign an expert to take it back.")
          : stage.by_person ? "With an advisor." : "The system is reading the files."}
      </p>
      {canEdit && (
        <div className="mt-4 space-y-3 border-t border-line pt-4">
          <label className="block">
            <span className="text-[14px] font-semibold text-ink">Expert or firm</span>
            <span className="ml-1.5 text-[13.5px] text-ink-3">optional, shown to the customer</span>
            <input value={expert} maxLength={120} onChange={(e) => setExpert(e.target.value)}
                   className="mt-1.5 block h-10 w-full rounded-[var(--radius-field)] border border-line-2 bg-surface px-3 text-[15px]" />
          </label>
          <div className="flex flex-wrap gap-2">
            <button type="button" disabled={!!busy} onClick={() => void move("expert")}
                    className={`${button} bg-brand text-white hover:bg-brand-hover`}>
              {busy === "expert" ? "Saving…" : stage.stage === "expert" ? "Update the expert" : "Assign an expert"}
            </button>
            {stage.stage !== "reviewing" && (
              <button type="button" disabled={!!busy} onClick={() => void move("reviewing")}
                      className={`${button} border border-line-2 text-ink hover:bg-paper-2`}>
                {busy === "reviewing" ? "Saving…" : "Mark as being reviewed"}
              </button>
            )}
          </div>
          <p className="text-[13.5px] text-ink-3">Saved in the history. The customer sees it the next time they open their claim.</p>
        </div>
      )}
      {!canEdit && stage.can_change && (
        <p className="mt-3 text-[13.5px] text-ink-3">A claims handler or the admin moves the claim on this timeline.</p>
      )}
      {error && <p role="alert" className="mt-3 text-[14px] text-danger">{error}</p>}
    </Card>
  );
}
