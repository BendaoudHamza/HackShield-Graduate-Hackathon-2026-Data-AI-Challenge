"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { Notice } from "@/portal/ui";

import {
  fileUrl, getClaim, getDocuments, getEvidences, rerunAgent, type AgentRun, type RerunAgent, type Claim, type DocumentRead, type Evidence,
} from "./api";
import { PhotoEvidence } from "./photo-evidence";
import { useRole } from "./role";
import {
  AGENT_LABEL, Badge, Card, DOCUMENT_LABEL, Fact, GUARANTEE_LABEL, INCIDENT_LABEL, LoadState, MISSING_LABEL, PageTitle,
  STATUS, Spinner, buttonClass, day, fileName, moment, money, period, size, useLoad,
} from "./ui";

/** Everything the claim page shows, loaded together. */
async function loadClaim(id: string) {
  const [claim, store, documents] = await Promise.all([getClaim(id), getEvidences(id), getDocuments(id)]);
  return { claim, evidences: store.evidences, runs: store.runs, documents };
}

/** What the customer declared in the form. */
function Declared({ claim }: { claim: Claim }) {
  return (
    <Card title="What the customer declared">
      {claim.description ? (
        <blockquote className="mb-4 whitespace-pre-line border-l-4 border-slate-200 pl-4 text-[15px] leading-relaxed text-slate-800">
          {claim.description}
        </blockquote>
      ) : <p className="mb-4 text-[15px] text-slate-500">No description.</p>}
      <dl>
        <Fact label="Incident">{(claim.incident_type && INCIDENT_LABEL[claim.incident_type]) ?? claim.incident_type}</Fact>
        <Fact label="Date">{day(claim.incident_date)}</Fact>
        <Fact label="Place">{claim.incident_location}</Fact>
        <Fact label="Amount claimed">{money(claim.estimated_amount_eur)}</Fact>
        <Fact label="Reported by">{claim.reported_by}</Fact>
      </dl>
    </Card>
  );
}

/** The step 1 check: status, error state, what failed validation, what is missing. */
function StepOneCard({ claim }: { claim: Claim }) {
  const status = STATUS[claim.status] ?? { label: claim.status, tone: "slate" as const };
  return (
    <Card title="Step 1 check" sub="Intake and validation, when the claim arrived">
      <dl>
        <Fact label="Status"><Badge tone={status.tone}>{status.label}</Badge></Fact>
        <Fact label="Error state">{claim.error_state}</Fact>
        <Fact label="Missing">{claim.missing_documents.map((m) => MISSING_LABEL[m] ?? m).join(", ")}</Fact>
      </dl>
      {claim.validation_errors.length > 0 && (
        <ul className="mt-3 space-y-1 rounded-lg bg-rose-50 px-4 py-3 text-[14px] text-rose-900">
          {claim.validation_errors.map((v) => <li key={`${v.field}${v.message}`}><b>{v.field}</b>: {v.message}</li>)}
        </ul>
      )}
    </Card>
  );
}

/** The customer's policy, with the version of the general conditions it was signed under. */
function PolicyCard({ claim }: { claim: Claim }) {
  const p = claim.policy;
  return (
    <Card title="Policy" sub={p ? `${p.policy_id}${p.product ? ` · ${p.product}` : ""}` : undefined}>
      {!p ? <p className="text-[15px] text-slate-500">Policy {claim.policy_id ?? ""} not found.</p> : (
        <dl>
          <Fact label="Active">{period(p.effective_from, p.effective_to)}</Fact>
          <Fact label="Guarantees">
            <span className="flex flex-wrap gap-1.5">{p.coverage.map((g) => <Badge key={g}>{GUARANTEE_LABEL[g] ?? g}</Badge>)}</span>
          </Fact>
          <Fact label="Deductible">{money(p.deductible_eur)}</Fact>
          <Fact label="Conditions"><Link href="/admin/contract" className="text-blue-700 hover:underline">General conditions, version {p.contract_version}</Link></Fact>
        </dl>
      )}
    </Card>
  );
}

/** What the document model read in one document: the fields, the checks that failed, and how sure it is. */
function DocumentCard({ claimId, doc }: { claimId: string; doc: DocumentRead }) {
  const ok = doc.status === "ok";
  return (
    <div className="rounded-lg border border-slate-200 p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-semibold">{(doc.document_type && DOCUMENT_LABEL[doc.document_type]) ?? "Document"}</span>
          <a href={fileUrl(claimId, doc.path)} target="_blank" rel="noreferrer" className="text-[14px] text-blue-700 hover:underline">
            {fileName(doc.path)}
          </a>
        </div>
        <div className="flex items-center gap-2">
          <Badge tone={ok ? "green" : "red"}>{ok ? "read" : "not read"}</Badge>
          {ok && <Badge tone={doc.confidence >= 0.8 ? "green" : doc.confidence >= 0.5 ? "amber" : "red"}>confidence {doc.confidence.toFixed(2)}</Badge>}
        </div>
      </div>
      {!ok ? <p className="text-[14px] text-rose-800">{doc.error}</p> : (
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
          <Fact label="Rules reader">{doc.rules_agree === null ? null : doc.rules_agree ? "reads the same total and date" : "reads something else"}</Fact>
        </dl>
      )}
      {doc.failed_checks.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-1.5 text-[14px]">
          <span className="text-slate-600">Failed checks:</span>
          {doc.failed_checks.map((c) => <Badge key={c} tone="amber">{c.replaceAll("_", " ")}</Badge>)}
        </div>
      )}
      <p className="mt-3 text-[12px] text-slate-500">{doc.model} · {doc.seconds.toFixed(1)} s</p>
    </div>
  );
}

/** Every file the claim lists, with its type, quality and size, and a link to open it. */
function FilesCard({ claim }: { claim: Claim }) {
  return (
    <Card title="Files" sub={`${claim.files.length} listed by the claim`}>
      {claim.files.length === 0 ? <p className="text-[15px] text-slate-500">No file.</p> : (
        <ul className="divide-y divide-slate-100">
          {claim.files.map((f) => (
            <li key={f.path} className="py-2.5 text-[14px]">
              <div className="flex items-center justify-between gap-3">
                {f.stored ? (
                  <a href={fileUrl(claim.claim_id, f.path)} target="_blank" rel="noreferrer" className="truncate font-medium text-blue-700 hover:underline">
                    {fileName(f.path)}
                  </a>
                ) : <span className="truncate font-medium text-slate-900">{fileName(f.path)}</span>}
                {f.stored ? <Badge tone={f.quality === "ok" ? "green" : "amber"}>{f.quality}</Badge> : <Badge tone="red">not received</Badge>}
              </div>
              {f.stored && <div className="mt-0.5 text-slate-500">{f.detected_type} · {size(f.size_bytes)}{f.note ? ` · ${f.note}` : ""}</div>}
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
    <Card title="Agent runs" sub="Each time an agent read this claim">
      {runs.length === 0 ? <p className="text-[15px] text-slate-500">No agent has run on this claim yet.</p> : (
        <ul className="divide-y divide-slate-100">
          {[...runs].reverse().map((r) => (
            <li key={`${r.agent}${r.ran_at}`} className="py-2.5 text-[14px]">
              <div className="flex items-center justify-between gap-3">
                <span className="font-medium">{AGENT_LABEL[r.agent] ?? r.agent}</span>
                <Badge tone={r.status === "ok" ? "green" : "red"}>{r.status}</Badge>
              </div>
              <div className="mt-0.5 text-slate-500">
                {moment(r.ran_at)} · {r.evidence_count} records{r.seconds !== null ? ` · ${r.seconds.toFixed(1)} s` : ""}
              </div>
              {r.model && <div className="truncate text-[12px] text-slate-400">{r.model}</div>}
              {r.errors.map((e) => <div key={e} className="mt-1 rounded bg-rose-50 px-2 py-1 text-[13px] text-rose-900">{e}</div>)}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

/** Every evidence record of the claim: the facts the arbiter will read, and nothing else. */
function EvidenceTable({ evidences }: { evidences: Evidence[] }) {
  return (
    <Card title="Evidence records" sub="The EvidenceStore: the only input the arbiter will read">
      {evidences.length === 0 ? <p className="text-[15px] text-slate-500">No record yet.</p> : (
        <div className="-mx-5 overflow-x-auto">
          <table className="w-full min-w-[640px] text-left text-[14px]">
            <thead className="text-[12px] font-semibold tracking-wide text-slate-500">
              <tr><th className="px-5 py-2">Fact and its id</th><th className="px-3 py-2">Source</th><th className="px-5 py-2 text-right">Confidence</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {evidences.map((e) => (
                <tr key={e.evidence_id} className="align-top">
                  <td className="px-5 py-2.5">
                    <div className="text-slate-800">{e.claim}</div>
                    <div className="mt-0.5 font-mono text-[12px] text-slate-500">{e.evidence_id}</div>
                  </td>
                  <td className="px-3 py-2.5"><Badge>{e.source_type}</Badge></td>
                  <td className="px-5 py-2.5 text-right tabular-nums">{e.confidence.toFixed(2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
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
  const { claim, evidences, runs, documents } = data;
  const images = claim.files.filter((f) => f.stored && (f.detected_type === "photo" || f.detected_type === "svg"));
  const status = STATUS[claim.status] ?? { label: claim.status, tone: "slate" as const };

  function rerun(agent: RerunAgent) {
    setActionError(null);
    rerunAgent(claimId, agent)
      .then(() => setRunning({ agent, runsBefore: runs.length }))
      .catch((e: Error) => setActionError(e.message));
  }

  return (
    <div className="mx-auto max-w-[1280px]">
      <Link href="/admin/claims" className="text-[14px] text-slate-500 hover:text-slate-900">← Claims</Link>
      <PageTitle
        title={<span className="flex flex-wrap items-center gap-3">{claim.claim_id} <Badge tone={status.tone}>{status.label}</Badge></span>}
        sub={`Sent ${moment(claim.created_at)} · ${claim.files.length} files · ${evidences.length} evidence records`}
        actions={role === "admin" && (
          <>
            <button type="button" className={buttonClass} disabled={!!running} onClick={() => rerun("image")}>
              {running?.agent === "image" && <Spinner />} Re-run image agent
            </button>
            <button type="button" className={buttonClass} disabled={!!running} onClick={() => rerun("document")}>
              {running?.agent === "document" && <Spinner />} Re-run document agent
            </button>
            <button type="button" className={buttonClass} disabled={!!running} onClick={() => rerun("side")}>
              {running?.agent === "side" && <Spinner />} Re-read the damaged side
            </button>
          </>
        )}
      />
      {running && (
        <div className="mb-5">
          <Notice tone="info">
            The {running.agent === "side" ? "side reader" : `${running.agent} agent`} is running in the background{running.agent === "document" ? " (about a minute per document on this Mac)" : ""}.
            This page updates when it has finished.
          </Notice>
        </div>
      )}
      {actionError && <div className="mb-5"><Notice tone="error">{actionError}</Notice></div>}
      <div className="mb-6">
        <Notice tone="info">
          No decision yet: the fraud score, the consistency check and the arbiter&apos;s proposal appear here once they are
          built (next phase).
        </Notice>
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_380px]">
        <div className="min-w-0 space-y-6">
          <Declared claim={claim} />
          <Card title="Photos" sub="Damage model boxes, with every part each one touches (parts model)">
            {images.length === 0 ? <p className="text-[15px] text-slate-500">No photo or drawing.</p> : (
              <div className="space-y-8">
                {images.map((f) => (
                  <PhotoEvidence key={f.path} claimId={claim.claim_id} file={f}
                                 records={evidences.filter((e) => e.source_type === "image" && e.source_ref === f.path)} />
                ))}
              </div>
            )}
          </Card>
          <Card title="Documents" sub="Read by NuExtract3, then checked by rules">
            {documents.length === 0 ? <p className="text-[15px] text-slate-500">No document read yet.</p> : (
              <div className="space-y-4">{documents.map((d) => <DocumentCard key={d.path} claimId={claim.claim_id} doc={d} />)}</div>
            )}
          </Card>
          <EvidenceTable evidences={evidences} />
        </div>
        <div className="space-y-6">
          <StepOneCard claim={claim} />
          <PolicyCard claim={claim} />
          <FilesCard claim={claim} />
          <RunsCard runs={runs} />
        </div>
      </div>
    </div>
  );
}
