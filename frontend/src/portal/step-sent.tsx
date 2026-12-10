"use client";

import type { ClaimOut } from "./api";
import { CheckIcon } from "./ui";

const MISSING_LABEL: Record<string, string> = {
  damage_photo: "a photo of the damage",
  repair_estimate: "the repair estimate",
};

/** Show when the claim was sent, for example '18 Nov 2026, 09:30'. */
function sentAt(iso: string) {
  const d = new Date(iso);
  const day = d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
  const time = d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  return `${day}, ${time}`;
}

/**
 * One line of the timeline: a green check (done), a blue dot (now) or an empty circle (later), with a title
 * and a text.
 */
function TimelineItem({ state, title, text, last }: { state: "done" | "active" | "todo"; title: string; text: string; last?: boolean }) {
  return (
    <li className="relative flex gap-5 pb-8 last:pb-0">
      {!last && <span className="absolute left-[15px] top-9 h-[calc(100%-40px)] w-[2px] bg-slate-200" />}
      <span
        className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full ${
          state === "done" ? "bg-emerald-700 text-white" : state === "active" ? "bg-blue-600" : "border-2 border-slate-300 bg-white"
        }`}
      >
        {state === "done" && <CheckIcon />}
        {state === "active" && <span className="h-2.5 w-2.5 rounded-full bg-white" />}
      </span>
      <div className="pt-0.5">
        <div className="text-lg font-semibold text-slate-900">{title}</div>
        <div className="mt-1 text-[15px] text-slate-600">{text}</div>
      </div>
    </li>
  );
}

/**
 * Screen 5, 'Claim sent': the reference, the timeline (Received, Being checked, Decision), and what is
 * missing or what an advisor will look at.
 */
export function SentStep({ claim }: { claim: ClaimOut }) {
  const total = claim.attachments.length;
  const unreadable = claim.attachments.filter((a) => a.quality !== "ok").length;
  const filesText =
    total === 0 ? "No files yet" : unreadable === 0
      ? `${total} file${total > 1 ? "s" : ""}, all readable`
      : `${total} files, ${unreadable} could not be read well`;
  const advisor = claim.status === "human_review";

  return (
    <div className="max-w-[1010px] space-y-6">
      <p className="-mt-4 text-[17px] text-slate-600">
        Reference <span className="font-medium text-slate-900">{claim.claim_id}</span> · {sentAt(claim.created_at)}
      </p>
      <ol className="rounded-xl border border-slate-200 bg-white px-8 py-7">
        <TimelineItem state="done" title="Received" text={filesText} />
        <TimelineItem
          state="active"
          title={advisor ? "Checked by an advisor" : "Being checked"}
          text={advisor
            ? "Some details need a person to look at them. An advisor will contact you if anything is needed."
            : "Photos, estimate and your statement are compared with your contract"}
        />
        <TimelineItem
          state="todo"
          title="Decision"
          text="Usually within minutes. Some claims are checked by an advisor, which can take 2 working days."
          last
        />
      </ol>
      {advisor && claim.validation_errors.length > 0 && (
        <div className="rounded-lg bg-amber-50 px-5 py-4 text-[15px] text-amber-900">
          <div className="font-semibold">What the advisor will look at</div>
          <ul className="mt-1 list-disc pl-5">
            {claim.validation_errors.map((e, i) => <li key={i}>{e.message}</li>)}
          </ul>
        </div>
      )}
      {claim.missing_documents.length > 0 && (
        <div className="rounded-lg bg-slate-100 px-5 py-4 text-[15px] text-slate-700">
          Still missing: {claim.missing_documents.map((d) => MISSING_LABEL[d] ?? d).join(" and ")}. Add it when you
          have it: it helps us decide faster.
        </div>
      )}
      <p className="text-[17px] text-slate-600">
        We will email you, and the letter will appear here. You can still add a document at any time.
      </p>
    </div>
  );
}
