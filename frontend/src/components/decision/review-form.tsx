"use client";

import { startTransition, useActionState, useState } from "react";

import { reviewClaim, type ReviewFormState } from "@/app/claims/[id]/actions";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ACTIONS, FIELD_LABELS, REVIEW_ERRORS } from "@/lib/review";
import { REQUESTABLE_FIELDS, type ReviewAction } from "@/lib/types";

export interface CitationOption {
  id: string;
  label: string | null; // evidence claim text, when the packet is loaded
  source: string | null;
}

const INITIAL: ReviewFormState = { status: "idle", message: "" };

export function ReviewForm({
  claimId,
  version,
  options,
  preselected,
  readOnly,
}: {
  claimId: string;
  version: number;
  options: CitationOption[];
  preselected: string[];
  readOnly: boolean;
}) {
  const [state, formAction, pending] = useActionState(reviewClaim.bind(null, claimId), INITIAL);
  const [action, setAction] = useState<ReviewAction>("escalate");
  const disabled = readOnly || pending;
  const hint = ACTIONS.find((a) => a.value === action)?.hint;

  return (
    <Card>
      <CardHeader>
        <CardTitle>Reviewer action</CardTitle>
        <CardDescription>
          Recorded as version {version + 1}. The backend checks the citations and rejects the action if
          the evidence does not support it.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {readOnly && (
          <p className="mb-4 rounded-md border border-dashed p-3 text-sm text-muted-foreground">{REVIEW_ERRORS.read_only}</p>
        )}
        {/* Submitted through onSubmit rather than the action prop: React resets a form after an
            action, which would wipe the reviewer's input when the backend rejects it. The key
            clears the form only after a successful write. */}
        <form
          key={state.status === "submitted" ? state.version : "form"}
          onSubmit={(e) => {
            e.preventDefault();
            const data = new FormData(e.currentTarget);
            startTransition(() => formAction(data));
          }}
          className="space-y-5"
        >
          <input type="hidden" name="expected_version" value={version} />

          <fieldset className="space-y-2" disabled={disabled}>
            <legend className="text-sm font-semibold">Action</legend>
            <div className="grid gap-2 sm:grid-cols-2">
              {ACTIONS.map((a) => (
                <label
                  key={a.value}
                  className="flex cursor-pointer items-center gap-2 rounded-md border px-3 py-2 text-sm has-[:checked]:border-primary has-[:checked]:bg-muted"
                >
                  <input
                    type="radio"
                    name="action"
                    value={a.value}
                    checked={action === a.value}
                    onChange={() => setAction(a.value)}
                  />
                  {a.label}
                </label>
              ))}
            </div>
            {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
          </fieldset>

          {action === "request_evidence" && (
            <fieldset className="space-y-2" disabled={disabled}>
              <legend className="text-sm font-semibold">Documents to request</legend>
              <div className="grid gap-1 sm:grid-cols-2">
                {REQUESTABLE_FIELDS.map((f) => (
                  <label key={f} className="flex items-center gap-2 text-sm">
                    <input type="checkbox" name="requested_fields" value={f} />
                    {FIELD_LABELS[f]}
                  </label>
                ))}
              </div>
            </fieldset>
          )}

          <div className="space-y-1">
            <label htmlFor="justification" className="text-sm font-semibold">
              Justification
            </label>
            <textarea
              id="justification"
              name="justification"
              required
              maxLength={1500}
              rows={4}
              disabled={disabled}
              className="w-full rounded-md border bg-transparent px-3 py-2 text-sm outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
              placeholder="Explain the decision using the cited evidence."
            />
          </div>

          <fieldset className="space-y-2" disabled={disabled}>
            <legend className="text-sm font-semibold">Supporting evidence ({options.length})</legend>
            <div className="max-h-72 space-y-1 overflow-y-auto rounded-md border p-2">
              {options.map((o) => (
                <label key={o.id} className="flex items-start gap-2 rounded px-1 py-1 text-sm hover:bg-muted/50">
                  <input type="checkbox" name="citations" value={o.id} defaultChecked={preselected.includes(o.id)} className="mt-1" />
                  <span className="min-w-0">
                    <span className="block break-all font-mono text-xs">{o.id}</span>
                    {o.label && (
                      <span className="block text-muted-foreground">
                        {o.label} {o.source && <span className="text-xs">({o.source})</span>}
                      </span>
                    )}
                  </span>
                </label>
              ))}
            </div>
          </fieldset>

          {state.status !== "idle" && (
            <p
              role={state.status === "error" ? "alert" : "status"}
              className={
                state.status === "error"
                  ? "rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive"
                  : "rounded-md border p-3 text-sm"
              }
            >
              {state.message}
            </p>
          )}

          <Button type="submit" disabled={disabled}>
            {pending ? "Submitting…" : "Submit review"}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
