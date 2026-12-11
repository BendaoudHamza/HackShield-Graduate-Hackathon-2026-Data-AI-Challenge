"use client";

import { useEffect, useState } from "react";

import { checkPolicy, LIMITS, sendClaim, type ClaimOut, type FileCheck } from "./api";
import { useCheckedFiles } from "./files";
import { DocumentsStep, type DocSlot } from "./step-documents";
import { PhotosStep, type PhotoSlot } from "./step-photos";
import { PolicyStep, todayIso, type PolicyFields } from "./step-policy";
import { SentStep } from "./step-sent";
import { StoryStep, type VoiceNote } from "./step-story";
import { CheckIcon, ShieldLogo } from "./ui";

/** The 5 steps: the name and sub-text in the left list, and the title and intro of each screen. */
const STEPS = [
  { label: "Policy and accident", sub: "Contract, date, place", title: "Policy and accident", intro: "Tell us which contract and when it happened." },
  { label: "What happened", sub: "Text or voice", title: "What happened?", intro: "Write it, or record it in your own words. French or English." },
  { label: "Photos", sub: "3 guided shots", title: "Photos of the car", intro: "Three photos help us decide faster. Daylight is best." },
  { label: "Documents", sub: "Estimate, constat", title: "Documents", intro: "PDF, scan or phone photo. We read them for you." },
  { label: "Review and send", sub: "Follow your claim", title: "Claim sent", intro: "" },
];

const DRAFT_KEY = "vericlaim.claim-draft.v1";

interface Draft {
  step: number; // the screen shown now
  visited: number[]; // the screens the customer has opened, to show a green check on the finished ones
  policy: PolicyFields;
  description: string;
  amount: string;
}

const EMPTY: Draft = {
  step: 0,
  visited: [0],
  policy: { policyId: "", date: "", place: "", type: "collision" },
  description: "",
  amount: "",
};

/**
 * Read the draft saved in the browser. Files cannot be saved there, so a reloaded draft goes back at most to
 * the photos screen.
 */
function readDraft(): Draft {
  try {
    const saved = JSON.parse(localStorage.getItem(DRAFT_KEY) ?? "null") as Partial<Draft> | null;
    if (!saved) return EMPTY;
    // Files cannot be kept in the browser, so a reloaded draft restarts at most at the photos step.
    const step = Math.min(saved.step ?? 0, 2);
    const visited = Array.isArray(saved.visited) ? saved.visited.filter((n) => n <= 2) : [];
    return { ...EMPTY, ...saved, policy: { ...EMPTY.policy, ...saved.policy }, step, visited: [...new Set([...visited, step])] };
  } catch {
    return EMPTY;
  }
}

/**
 * The whole customer portal: header, left list of steps, the current screen, and the Back / Continue footer.
 * It keeps all the answers until the claim is sent.
 */
export default function ClaimWizard() {
  const [draft, setDraft] = useState<Draft>(readDraft);
  const [voice, setVoice] = useState<VoiceNote | null>(null);
  const [sent, setSent] = useState<ClaimOut | null>(null);
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const photos = useCheckedFiles<PhotoSlot>();
  const docs = useCheckedFiles<DocSlot>();

  // Save the draft in the browser every time an answer changes (this is the 'saved automatically').
  useEffect(() => {
    if (!sent) localStorage.setItem(DRAFT_KEY, JSON.stringify(draft));
  }, [draft, sent]);

  const step = sent ? 4 : draft.step;
  /** Change some answers of the draft and keep the others. The last error message is hidden: the customer is fixing it. */
  const update = (patch: Partial<Draft>) => {
    setProblem(null);
    setDraft((d) => ({ ...d, ...patch }));
  };
  /** Go to another screen, remember it was opened, and hide the last error message. */
  const goTo = (n: number) => {
    setProblem(null);
    setDraft((d) => ({ ...d, step: n, visited: d.visited.includes(n) ? d.visited : [...d.visited, n] }));
  };

  /**
   * Click on a step in the left list: screens 1 to 4 open directly, in any order. Screen 5 only exists once
   * the claim is sent, so before that it opens the documents screen, where the 'Send my claim' button is.
   */
  function jumpTo(target: number) {
    if (target === 4) {
      goTo(3);
      setProblem("Your claim is not sent yet. Check your documents, then press Send my claim.");
      return;
    }
    goTo(target);
  }

  /**
   * Before sending: check screens 1 to 4 in order. The first one that misses something is opened, with a
   * message saying what is missing. Returns true when everything is there.
   */
  function readyToSend(): boolean {
    for (let n = 0; n <= 3; n++) {
      const why = blocker(n);
      if (why) {
        goTo(n);
        setProblem(why);
        return false;
      }
    }
    return true;
  }

  /**
   * Say why the customer cannot leave screen `n` yet (for example 'Enter your policy number.'), or null if
   * they can.
   */
  function blocker(n: number): string | null {
    if (n === 0) {
      const { policyId, date, place } = draft.policy;
      if (!policyId.trim()) return "Enter your policy number.";
      if (policyId.trim().length > LIMITS.policyId) return `A policy number has at most ${LIMITS.policyId} characters.`;
      if (!date) return "Enter the date of the accident.";
      if (date > todayIso()) return "The date of the accident cannot be in the future.";
      if (place.trim().length > LIMITS.place) return `Describe the place in at most ${LIMITS.place} characters.`;
    }
    if (n === 1) {
      if (!draft.description.trim() && !voice) return "Write what happened, or record it.";
      if (draft.description.trim().length > LIMITS.description) {
        return `Tell what happened in at most ${LIMITS.description.toLocaleString("en-GB")} characters.`;
      }
    }
    if (n === 2 || n === 3) {
      const files = Object.values(n === 2 ? photos.files : docs.files);
      if (files.some((f) => f && !f.check && !f.error)) {
        return n === 2 ? "Wait until your photos are checked." : "Wait until your documents are read.";
      }
      const refused = files.find((f) => f?.check?.detected_type === "unsupported");
      if (refused) return `Remove ${refused.file.name}: we cannot read this type of file.`;
    }
    if (n === 3) {
      const amount = Number(draft.amount.replace(",", "."));
      if (!(amount > 0)) return "Enter the amount you claim, or add your repair estimate.";
      if (amount > LIMITS.amountEur) {
        return `The amount you claim cannot be above ${LIMITS.amountEur.toLocaleString("en-GB")} EUR.`;
      }
    }
    return null;
  }

  /**
   * Build the form with every answer and file, send it to the backend, then show screen 5. The saved draft is
   * deleted once the claim is sent.
   */
  async function send() {
    setSending(true);
    // The policy is checked again just before sending (the screen 1 check may be from another draft): a claim
    // whose policy the backend does not know is not sent.
    try {
      const policy = await checkPolicy(draft.policy.policyId.trim(), draft.policy.date, draft.policy.type);
      if (!policy.found) {
        setSending(false);
        goTo(0);
        setProblem(`We cannot find the policy ${policy.policy_id}. Check the number on your contract.`);
        return;
      }
    } catch (e) {
      setSending(false);
      setProblem(`Your claim was not sent: ${e instanceof Error ? e.message : "network error"}. Try again.`);
      return;
    }
    const form = new FormData();
    form.set("policy_id", draft.policy.policyId.trim());
    form.set("incident_date", draft.policy.date);
    form.set("incident_type", draft.policy.type);
    form.set("incident_location", draft.policy.place.trim());
    form.set("description", draft.description.trim() || "Statement given by voice recording (see attachment).");
    form.set("estimated_amount_eur", draft.amount.replace(",", "."));
    for (const [slot, item] of Object.entries({ ...photos.files, ...docs.files })) {
      if (item) form.set(slot, item.file, item.file.name);
    }
    if (voice) form.set("voice_statement", voice.blob, `voice-statement.${voice.extension}`);

    try {
      setSent(await sendClaim(form));
      localStorage.removeItem(DRAFT_KEY);
    } catch (e) {
      setProblem(`Your claim was not sent: ${e instanceof Error ? e.message : "network error"}. Try again.`);
    } finally {
      setSending(false);
    }
  }

  /**
   * The Continue button: stop with a message if something is missing; on the documents screen send the claim;
   * otherwise go to the next screen.
   */
  function next() {
    if (step === 3) return void (readyToSend() && send());
    const why = blocker(step);
    if (why) return setProblem(why);
    goTo(step + 1);
  }

  /** The 'Start again' button: forget the claim, the files and the draft, and go back to screen 1. */
  function restart() {
    localStorage.removeItem(DRAFT_KEY);
    photos.clear();
    docs.clear();
    setVoice(null);
    setSent(null);
    setProblem(null);
    setDraft(EMPTY);
  }

  const current = STEPS[step];
  return (
    <div className="flex min-h-screen flex-col bg-[#f7f8fa] text-slate-900">
      <header className="flex h-[76px] shrink-0 items-center justify-between border-b border-slate-200 bg-white px-8">
        <div className="flex items-center gap-3">
          <ShieldLogo />
          <span className="text-[22px] font-bold tracking-tight">VeriClaim</span>
          <span className="ml-1 text-[17px] text-slate-500">Customer portal</span>
        </div>
        <div className="text-[15px] text-slate-500">{sent ? `Claim ${sent.claim_id}` : "Claim draft · saved automatically"}</div>
      </header>

      <div className="flex flex-1">
        <aside className="hidden w-[360px] shrink-0 flex-col justify-between border-r border-slate-200 bg-white px-6 py-8 md:flex">
          <div>
            <div className="px-3 text-[13px] font-semibold tracking-[0.12em] text-slate-500">YOUR CLAIM</div>
            <ol className="mt-5 space-y-1.5">
              {STEPS.map((s, i) => {
                // A step is done when the customer went past it and nothing is missing in it any more.
                const done = sent !== null || (i < 4 && i !== step && draft.visited.includes(i) && !blocker(i));
                const active = i === step && !sent;
                // Every step can be clicked, until the claim is sent.
                const reachable = !sent && i !== step;
                return (
                  <li key={s.label}>
                    <button
                      type="button"
                      disabled={!reachable}
                      onClick={() => jumpTo(i)}
                      className={`flex w-full items-center gap-4 rounded-xl px-3 py-3 text-left ${
                        active || (sent && i === 4) ? "bg-blue-50" : reachable ? "hover:bg-slate-50" : ""}`}
                    >
                      <span
                        className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-[15px] font-semibold ${
                          done ? "bg-emerald-700 text-white" : active ? "bg-blue-600 text-white" : "border-2 border-slate-300 text-slate-500"}`}
                      >
                        {done ? <CheckIcon /> : i + 1}
                      </span>
                      <span>
                        <span className="block text-[17px] font-semibold text-slate-900">{s.label}</span>
                        <span className="block text-[15px] text-slate-500">{s.sub}</span>
                      </span>
                    </button>
                  </li>
                );
              })}
            </ol>
          </div>
          <div className="rounded-xl bg-slate-100 px-5 py-4 text-[15px] leading-relaxed text-slate-600">
            Each file is checked as soon as you add it, so you can fix problems before you send.
          </div>
        </aside>

        <main className="flex min-w-0 flex-1 flex-col">
          <div className="flex-1 px-6 py-10 md:px-12">
            <h1 className="text-[34px] font-bold tracking-tight">{current.title}</h1>
            {current.intro && <p className="mt-2 text-[17px] text-slate-600">{current.intro}</p>}
            <div className="mt-8">
              {step === 0 && <PolicyStep value={draft.policy} onChange={(policy) => update({ policy })} />}
              {step === 1 && (
                <StoryStep description={draft.description} onDescription={(description) => update({ description })}
                           voice={voice} onVoice={setVoice} />
              )}
              {step === 2 && <PhotosStep files={photos.files} onAdd={(slot, file) => void photos.add(slot, file)} />}
              {step === 3 && (
                <DocumentsStep
                  files={docs.files}
                  onAdd={(slot: DocSlot, file: File, check: FileCheck) => void docs.add(slot, file, check)}
                  onRemove={docs.remove}
                  estimateRequired={draft.policy.type === "collision" || draft.policy.type === "mechanical_failure"}
                  amount={draft.amount}
                  onAmount={(amount) => update({ amount })}
                />
              )}
              {step === 4 && sent && <SentStep claim={sent} />}
            </div>
          </div>

          <footer className="sticky bottom-0 border-t border-slate-200 bg-white px-6 py-5 md:px-12">
            {problem && <p role="alert" className="mb-3 text-[15px] text-rose-700">{problem}</p>}
            <div className="flex items-center justify-between">
              <button
                type="button"
                onClick={() => goTo(step - 1)}
                disabled={step === 0 || !!sent || sending}
                className="h-[52px] rounded-lg border border-slate-300 px-7 text-[17px] font-medium text-slate-900 hover:bg-slate-50 disabled:opacity-40"
              >
                Back
              </button>
              <span className="text-[15px] text-slate-500">Step {step + 1} of 5</span>
              {sent ? (
                <button type="button" onClick={restart}
                        className="h-[52px] rounded-lg bg-blue-600 px-8 text-[17px] font-semibold text-white hover:bg-blue-700">
                  Start again
                </button>
              ) : (
                <button type="button" onClick={next} disabled={sending}
                        className="h-[52px] rounded-lg bg-blue-600 px-8 text-[17px] font-semibold text-white hover:bg-blue-700 disabled:opacity-60">
                  {step === 3 ? (sending ? "Sending…" : "Send my claim") : "Continue"}
                </button>
              )}
            </div>
          </footer>
        </main>
      </div>
    </div>
  );
}
