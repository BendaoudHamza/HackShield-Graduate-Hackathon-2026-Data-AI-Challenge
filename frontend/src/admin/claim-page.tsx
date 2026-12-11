"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";

import { Notice } from "@/portal/ui";

import {
  fileUrl, getClaim, getContract, getDecision, getDocuments, getEvidences, getHistory, getStage, rerunAgent, type AgentRun, type RerunAgent, type Claim, type DocumentRead, type Evidence,
} from "./api";
import { DecisionPanel, type Allowance } from "./decision-panel";
import { DeleteClaim } from "./delete-claim";
import { FactRadar } from "./fact-radar";
import { HistoryList, ReviewPanel } from "./review-panel";
import { LetterCard } from "./letter-card";
import { StageCard } from "./stage-card";
import { PhotoEvidence } from "./photo-evidence";
import { useRole, useSession } from "./role";
import { MessagesTab, PaymentsTab, SummaryCard, TabList, TabPanel, type TabKey } from "./claim-tabs";
import {
  AGENT_LABEL, Badge, Card, DOCUMENT_LABEL, Fact, Flags, GUARANTEE_LABEL, INCIDENT_LABEL, LoadState, PageTitle,
  STATUS, Spinner, buttonClass, day, fileName, moment, money, period, size, useLoad,
} from "./ui";

/** Everything the claim page shows, loaded together. */
async function loadClaim(id: string) {
  const [claim, store, documents, decision, history, stage] = await Promise.all(
    [getClaim(id), getEvidences(id), getDocuments(id), getDecision(id), getHistory(id), getStage(id)]);
  const version = decision?.record.contract_version;
  const clauses = version != null ? await getContract(version).catch(() => []) : [];
  return { claim, evidences: store.evidences, runs: store.runs, documents, decision, history, clauses, stage };
}

/**
 * What the contract would allow if the claim is covered: the lower of the amount claimed and the estimate read (in
 * euros), minus the deductible, never below 0. The same rule as the arbiter's rule 7.
 */
function allowanceOf(claim: Claim, documents: DocumentRead[]): Allowance {
  const estimate = documents.find((d) => d.document_type === "estimate" && d.total_incl_tax != null && (!d.currency || d.currency === "EUR"))
    ?.total_incl_tax ?? null;
  const claimed = claim.estimated_amount_eur;
  const deductible = claim.policy?.deductible_eur ?? null;
  const base = claimed != null && estimate != null ? Math.min(claimed, estimate) : claimed ?? estimate;
  return { amount: base == null ? null : Math.max(0, Math.round((base - (deductible ?? 0)) * 100) / 100), claimed, estimate, deductible };
}

const str = (v: unknown) => (typeof v === "string" && v ? v : null);

/**
 * The facts the document model read in the transcript, one row each, in a fixed order. The date and the kind of
 * incident say when they differ from the form (the consistency rules then send the claim to a fraud analyst).
 */
function VoiceFacts({ claim, facts }: { claim: Claim; facts: Evidence[] }) {
  const get = (slug: string) => facts.find((e) => e.evidence_id === `ev-audio-${slug}`)?.attributes;
  const rows: [string, ReactNode][] = [];
  const date = get("incident-date");
  if (date) {
    const [month, dayOfMonth] = String(date.month_day).split("-");
    const shown = str(date.incident_date) ? day(String(date.incident_date))
      : new Date(2000, Number(month) - 1, Number(dayOfMonth)).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
    const differs = claim.incident_date != null && claim.incident_date.slice(5) !== date.month_day;
    rows.push(["Date", <>{shown}{differs && <> <Badge tone="red">Not the date in the form</Badge></>}</>]);
  }
  if (get("incident-time")) rows.push(["Time", str(get("incident-time")?.time)]);
  if (get("location")) rows.push(["Place", str(get("location")?.location)]);
  const kind = str(get("incident-type")?.incident_type);
  if (kind) {
    const differs = claim.incident_type != null && claim.incident_type !== kind;
    rows.push(["Incident", <>{INCIDENT_LABEL[kind] ?? kind}{differs && <> <Badge tone="red">Not the type in the form</Badge></>}</>]);
  }
  const damage = get("damage");
  if (damage) {
    const parts = Array.isArray(damage.parts) ? (damage.parts as string[]) : [];
    rows.push(["Damage", [str(damage.zone), parts.join(", ")].filter(Boolean).join(" · ")]);
  }
  const other = get("other-vehicle");
  if (other) rows.push(["Other vehicle", [str(other.make_model), str(other.plate), str(other.insurer)].filter(Boolean).join(" · ")]);
  if (get("injuries")) rows.push(["Injuries", get("injuries")?.said === "yes" ? "Someone was hurt" : "Nobody was hurt"]);
  if (get("police")) rows.push(["Police", get("police")?.said === "yes" ? "Called" : "Not called"]);
  return (
    <>
      <p className="mt-4 text-[13px] font-semibold uppercase tracking-wide text-ink-2">Facts read from the voice</p>
      {rows.length ? (
        <dl className="mt-1">{rows.map(([label, value]) => <Fact key={label} label={label}>{value}</Fact>)}</dl>
      ) : <p className="mt-1 text-[15px] text-ink-2">The statement gives no date, place or damage.</p>}
    </>
  );
}

/**
 * The voice statement: the recording to listen to, and what the speech model (Qwen3-ASR) heard. A statement in a
 * language the portal does not expect, or one the model could not read, says that a person should listen to it.
 */
function VoiceStatement({ claim, evidences, runs }: { claim: Claim; evidences: Evidence[]; runs: AgentRun[] }) {
  const file = claim.files.find((f) => f.group === "voice" && f.stored);
  if (!file) return null;
  const transcript = evidences.find((e) => e.evidence_id === "ev-audio-transcript");
  const latest = runs.filter((r) => r.agent === "audio_agent").at(-1);
  const failed = latest?.status === "error" ? latest : undefined;
  const facts = evidences.filter((e) => e.source_type === "audio" && e.evidence_id !== "ev-audio-transcript");
  // A run that kept the transcript but could not read its facts (the document model was down).
  const statementFailed = transcript && failed ? failed.errors[0] ?? null : null;
  // The run's model is "speech model + document model" when the facts were read.
  const factsRead = !!latest?.model?.includes(" + ");
  const a = transcript?.attributes ?? {};
  const seconds = typeof a.seconds === "number" ? Math.round(a.seconds) : null;
  const language = typeof a.language === "string" ? a.language : null;
  const text = typeof a.text === "string" ? a.text : "";
  return (
    <section aria-labelledby="voice-title" className="mb-4 rounded-[12px] border border-line p-4">
      <h3 id="voice-title" className="text-[15px] font-semibold text-ink">
        Voice statement{seconds != null && ` · ${seconds} s`}{language && ` · ${language}`}
      </h3>
      <audio controls preload="none" src={fileUrl(claim.claim_id, file.path)} className="mt-3 h-9 w-full max-w-md" />
      {transcript ? (
        <>
          <p className="mt-3 text-[13px] font-semibold uppercase tracking-wide text-ink-2">What the speech model heard</p>
          {text ? (
            <blockquote className="mt-1 whitespace-pre-line border-l-4 border-line pl-4 text-[15px] leading-relaxed text-ink">
              {text}
            </blockquote>
          ) : <p className="mt-1 text-[15px] text-ink-2">No speech in the recording.</p>}
          {a.expected_language === false && text && (
            <p className="mt-2 text-[14px] text-warn">Not French, English or Arabic: listen to the recording to check it.</p>
          )}
          {statementFailed ? (
            <p className="mt-3 text-[14px] text-ink-2">{statementFailed}. Read the transcript.</p>
          ) : factsRead && <VoiceFacts claim={claim} facts={facts} />}
        </>
      ) : (
        <p className="mt-3 text-[14px] text-ink-2">
          {failed ? `Not transcribed: ${failed.errors[0] ?? "the speech model stopped with an error"}. Listen to the recording.`
            : "Not transcribed yet."}
        </p>
      )}
    </section>
  );
}

/** What the customer declared in the form, and the voice statement with its transcript. */
function Declared({ claim, evidences, runs }: { claim: Claim; evidences: Evidence[]; runs: AgentRun[] }) {
  return (
    <Card title="What the customer declared">
      {claim.description ? (
        <blockquote className="mb-4 whitespace-pre-line border-l-4 border-line pl-4 text-[15px] leading-relaxed text-ink">
          {claim.description}
        </blockquote>
      ) : <p className="mb-4 text-[15px] text-ink-3">No description.</p>}
      <VoiceStatement claim={claim} evidences={evidences} runs={runs} />
      <dl>
        <Fact label="Incident">{(claim.incident_type && INCIDENT_LABEL[claim.incident_type]) ?? claim.incident_type}</Fact>
        <Fact label="Date">{day(claim.incident_date)}</Fact>
        <Fact label="Place">{claim.incident_location}</Fact>
        <Fact label="Amount claimed">{money(claim.estimated_amount_eur)}</Fact>
        <Fact label="Reported by">{claim.reported_by}</Fact>
        <Fact label="Email">{claim.contact_email}</Fact>
        <Fact label="Phone">{claim.contact_phone}</Fact>
      </dl>
    </Card>
  );
}

/**
 * The check at arrival: the status, then every weak point of the evidence (a short or missing description, no
 * place, a rejected photo, an unreadable document, an amount with no estimate behind it...), from the backend
 * triage. The same list as the claims list's "To look at".
 */
function StepOneCard({ claim }: { claim: Claim }) {
  const status = STATUS[claim.status] ?? { label: claim.status, tone: "slate" as const };
  return (
    <Card title="At arrival" sub="Checked when the claim was received">
      <dl className="mb-3">
        <Fact label="Status"><Badge tone={status.tone}>{status.label}</Badge></Fact>
      </dl>
      <Flags flags={claim.attention} />
    </Card>
  );
}

/** The customer's policy, with the version of the general conditions it was signed under. */
function PolicyCard({ claim }: { claim: Claim }) {
  const p = claim.policy;
  return (
    <Card title="Policy" sub={p ? `${p.policy_id}${p.product ? ` · ${p.product}` : ""}` : undefined}>
      {!p ? <p className="text-[15px] text-ink-3">Policy {claim.policy_id ?? ""} not found.</p> : (
        <dl>
          <Fact label="Active">{period(p.effective_from, p.effective_to)}</Fact>
          <Fact label="Guarantees">
            <span className="flex flex-wrap gap-1.5">{p.coverage.map((g) => <Badge key={g}>{GUARANTEE_LABEL[g] ?? g}</Badge>)}</span>
          </Fact>
          <Fact label="Deductible">{money(p.deductible_eur)}</Fact>
          <Fact label="Conditions"><Link href="/admin/contract" className="text-brand hover:underline">General conditions, version {p.contract_version}</Link></Fact>
        </dl>
      )}
    </Card>
  );
}

/** What the document model read in one document: the fields, the checks that failed, and how sure it is. */
function DocumentCard({ claimId, doc }: { claimId: string; doc: DocumentRead }) {
  const ok = doc.status === "ok";
  return (
    <div className="rounded-[var(--radius-field)] border border-line p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-semibold">{(doc.document_type && DOCUMENT_LABEL[doc.document_type]) ?? "Document"}</span>
          <a href={fileUrl(claimId, doc.path)} target="_blank" rel="noreferrer" className="text-[14px] text-brand hover:underline">
            {fileName(doc.path)}
          </a>
        </div>
        <div className="flex items-center gap-2">
          {!ok && <Badge tone="red">Could not be read</Badge>}
          {ok && <Badge tone={doc.confidence >= 0.8 ? "green" : doc.confidence >= 0.5 ? "amber" : "red"}>{Math.round(doc.confidence * 100)}% sure</Badge>}
        </div>
      </div>
      {!ok ? <p className="text-[14px] text-danger">{doc.error}</p> : (
        <dl className="grid gap-x-8 md:grid-cols-2">
          <Fact label="Document date">{day(doc.document_date)}</Fact>
          <Fact label="Incident date">{day(doc.incident_date)}</Fact>
          <Fact label="Reference">{doc.reference}</Fact>
          <Fact label="Issuer">{doc.issuer}</Fact>
          <Fact label="Plate">{doc.vehicle_plate}</Fact>
          <Fact label="Damage zone">{doc.damage_zone}</Fact>
          <Fact label="Parts">{doc.damaged_parts.join(", ")}</Fact>
          <Fact label="Total incl. tax">{money(doc.total_incl_tax, doc.currency ?? "")}</Fact>
          <Fact label="Excl. tax · VAT">{doc.total_excl_tax !== null ? `${money(doc.total_excl_tax, doc.currency ?? "")} · ${money(doc.vat, doc.currency ?? "") ?? "—"}` : null}</Fact>
          <Fact label="Second check">{doc.rules_agree === null ? null : doc.rules_agree ? "Same total and date" : "Reads a different total or date"}</Fact>
        </dl>
      )}
      {doc.failed_checks.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-1.5 text-[14px]">
          <span className="text-ink-2">Checks that failed:</span>
          {doc.failed_checks.map((c) => <Badge key={c} tone="amber">{c.replaceAll("_", " ")}</Badge>)}
        </div>
      )}
      <p className="mt-3 text-[12px] text-ink-3">{doc.model} · {doc.seconds.toFixed(1)} s</p>
    </div>
  );
}

/** Every file the claim lists, with its type, quality and size, and a link to open it. */
function FilesCard({ claim }: { claim: Claim }) {
  return (
    <Card title="Files" sub={`${claim.files.length} listed by the claim`}>
      {claim.files.length === 0 ? <p className="text-[15px] text-ink-3">No file.</p> : (
        <ul className="divide-y divide-line">
          {claim.files.map((f) => (
            <li key={f.path} className="py-2.5 text-[14px]">
              <div className="flex items-center justify-between gap-3">
                {f.stored ? (
                  <a href={fileUrl(claim.claim_id, f.path)} target="_blank" rel="noreferrer" className="truncate font-medium text-brand hover:underline">
                    {fileName(f.path)}
                  </a>
                ) : <span className="truncate font-medium text-ink">{fileName(f.path)}</span>}
                {f.stored ? <Badge tone={f.quality === "ok" ? "green" : "amber"}>{f.quality}</Badge> : <Badge tone="red">not received</Badge>}
              </div>
              {f.stored && <div className="mt-0.5 text-ink-3">{f.detected_type} · {size(f.size_bytes)}{f.note ? ` · ${f.note}` : ""}</div>}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

/** Each run of an agent on this claim, newest first, with its errors. */
function RunsCard({ runs }: { runs: AgentRun[] }) {
  return (
    <Card title="Processing history" sub="Each time the system read this claim">
      {runs.length === 0 ? <p className="text-[15px] text-ink-3">Nothing has run on this claim yet.</p> : (
        <ul className="divide-y divide-line">
          {[...runs].reverse().map((r) => (
            <li key={`${r.agent}${r.ran_at}`} className="py-2.5 text-[14px]">
              <div className="flex items-center justify-between gap-3">
                <span className="font-medium">{AGENT_LABEL[r.agent] ?? r.agent}</span>
                <Badge tone={r.status === "ok" ? "green" : "red"}>{r.status === "ok" ? "Done" : "Failed"}</Badge>
              </div>
              <div className="mt-0.5 text-ink-3">
                {moment(r.ran_at)} · {r.evidence_count} facts{r.seconds !== null ? ` · ${r.seconds.toFixed(1)} s` : ""}
              </div>
              {r.model && <div className="truncate text-[12px] text-ink-3">{r.model}</div>}
              {r.errors.map((e) => <div key={e} className="mt-1 rounded bg-danger-soft px-2 py-1 text-[13px] text-danger">{e}</div>)}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

/**
 * One claim: what was declared, the step 1 check, the policy, the photos with their damage boxes, what was
 * read in the documents, every evidence record and every agent run. The Admin can run an agent again.
 */
export function ClaimPage() {
  const { id } = useParams<{ id: string }>();
  const claimId = decodeURIComponent(id);
  const role = useRole();
  const { data, error, loading, reload } = useLoad(`claim:${claimId}`, () => loadClaim(claimId));
  const [running, setRunning] = useState<{ agent: RerunAgent; runsBefore: number } | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [tab, setTab] = useState<TabKey>("summary");
  const session = useSession();
  const staff = session.status === "signed_in" ? session.staff : null;

  // While an agent runs in the background, look every 2 seconds for its new run, then show the new results.
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => {
      getEvidences(claimId).then((store) => {
        if (store.runs.length > running.runsBefore) {
          setRunning(null);
          reload();
        }
      }).catch(() => undefined);
    }, 2000);
    return () => clearInterval(timer);
  }, [running, claimId, reload]);

  if (loading || error || !data) return <LoadState error={error} />;
  const { claim, evidences, runs, documents, decision, history, clauses, stage } = data;
  const allowance = allowanceOf(claim, documents);
  // The file's group (from the slot it was sent in) decides: a document photographed with a phone is a document.
  const images = claim.files.filter((f) => f.stored && f.group === "photo");
  const unread = claim.files.filter((f) => f.group === "document" && !documents.some((d) => d.path === f.path));

  function rerun(agent: RerunAgent) {
    setActionError(null);
    rerunAgent(claimId, agent)
      .then(() => setRunning({ agent, runsBefore: runs.length }))
      .catch((e: Error) => setActionError(e.message));
  }

  return (
    <div className="mx-auto max-w-[1280px]">
      <Link href="/admin/claims" className="text-[14px] text-ink-3 hover:text-ink">← Claims</Link>
      <PageTitle
        title={claim.claim_id}
        sub={`Received ${moment(claim.created_at)} · policy ${claim.policy_id ?? "unknown"} · ${claim.files.length} file${claim.files.length === 1 ? "" : "s"}`}
        actions={role === "admin" && (
          <>
            <button type="button" className={buttonClass} disabled={!!running} onClick={() => rerun("image")}>
              {running?.agent === "image" && <Spinner />} Read the photos again
            </button>
            <button type="button" className={buttonClass} disabled={!!running} onClick={() => rerun("document")}>
              {running?.agent === "document" && <Spinner />} Read the documents again
            </button>
            {claim.files.some((f) => f.group === "voice") && (
              <button type="button" className={buttonClass} disabled={!!running} onClick={() => rerun("audio")}>
                {running?.agent === "audio" && <Spinner />} Transcribe the voice again
              </button>
            )}
            <button type="button" className={buttonClass} disabled={!!running} onClick={() => rerun("side")}>
              {running?.agent === "side" && <Spinner />} Re-read the damaged side
            </button>
          </>
        )}
      />
      {running && (
        <div className="mb-5">
          <Notice tone="info">
            The {running.agent === "image" ? "photos are" : running.agent === "side" ? "damaged side is"
              : running.agent === "audio" ? "voice statement is" : "documents are"} being {running.agent === "audio" ? "transcribed" : "read"} again{running.agent === "document" ? " (about a minute per document)" : ""}.
            This page updates by itself when it is done, with a new decision.
          </Notice>
        </div>
      )}
      {actionError && <div className="mb-5"><Notice tone="error">{actionError}</Notice></div>}
      <div className="mb-6">
        <SummaryCard claim={claim} staff={staff} onSaved={() => reload()}
                     onReviewPhotos={() => { setTab("files"); setTimeout(() => document.getElementById("tab-files")?.focus(), 0); }} />
      </div>

      <div className="grid gap-6 lg:grid-cols-[220px_minmax(0,1fr)]">
        <TabList tab={tab} onTab={setTab} counts={{ files: claim.files.length, history: history.length }} />

        <TabPanel tab="summary" current={tab}>
          <DecisionPanel decision={decision} clauses={clauses} allowance={allowance} />
          {decision && (
            <ReviewPanel claimId={claim.claim_id} decision={decision} role={role} onSaved={() => reload()}
                         allowed={decision.record.eligible_amount_eur ?? allowance.amount} />
          )}
          {decision && (
            <LetterCard claimId={claim.claim_id} role={role} onSigned={() => reload()}
                        version={`${decision.decision_id}:${decision.reviews.length}`} />
          )}
          <div className="grid gap-6 xl:grid-cols-2">
            <StageCard key={`${stage.stage}${stage.expert}`} claimId={claim.claim_id} stage={stage} role={role} onSaved={() => reload()} />
            <StepOneCard claim={claim} />
          </div>
          <Declared claim={claim} evidences={evidences} runs={runs} />
        </TabPanel>

        <TabPanel tab="policy" current={tab}>
          <PolicyCard claim={claim} />
        </TabPanel>

        <TabPanel tab="files" current={tab}>
          <Card title="Photos" sub="The damage found on each photo, with every part each one touches">
            {images.length === 0 ? <p className="text-[15px] text-ink-3">No photo or drawing.</p> : (
              <div className="space-y-8">
                {images.map((f) => (
                  <PhotoEvidence key={f.path} claimId={claim.claim_id} file={f}
                                 records={evidences.filter((e) => e.source_type === "image" && e.source_ref === f.path)} />
                ))}
              </div>
            )}
          </Card>
          <Card title="Documents" sub="What was read in each document">
            {documents.length === 0 && unread.length === 0 ? <p className="text-[15px] text-ink-3">No document.</p> : (
              <div className="space-y-4">
                {documents.map((d) => <DocumentCard key={d.path} claimId={claim.claim_id} doc={d} />)}
                {unread.map((f) => (
                  <p key={f.path} className="text-[14.5px] text-ink-2">
                    <span className="font-semibold text-ink">{f.path.split("/").pop()}</span> · not read yet{f.note ? ` · ${f.note}` : ""}
                  </p>
                ))}
              </div>
            )}
          </Card>
          <FilesCard claim={claim} />
          <FactRadar evidences={evidences} />
        </TabPanel>

        <TabPanel tab="messages" current={tab}>
          <MessagesTab claimId={claim.claim_id} />
        </TabPanel>

        <TabPanel tab="payments" current={tab}>
          <PaymentsTab decision={decision} allowance={allowance} />
        </TabPanel>

        <TabPanel tab="history" current={tab}>
          <Card title="History" sub="What people did on this claim"><HistoryList history={history} /></Card>
          <RunsCard runs={runs} />
          {role === "admin" && <DeleteClaim claimId={claim.claim_id} />}
        </TabPanel>
      </div>
    </div>
  );
}
