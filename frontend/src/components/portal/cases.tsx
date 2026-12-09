"use client";
import { useEffect, useState } from "react";
import Image from "next/image";
import {
  ArrowLeft,
  ArrowRight,
  Download,
  FileText,
  Search,
  UploadCloud,
} from "lucide-react";
import { EvidenceCard } from "@/components/evidence/evidence-card";
import { EvidenceGraph } from "@/components/investigation/evidence-graph";
import { readDamage } from "@/lib/evidence";
import {
  ActionForm,
  api,
  Status,
  Field,
  Panel,
  Empty,
  dateLabel,
  eur,
  words,
  type Dashboard,
  type Detail,
  type Claim,
} from "./shared";

export function Claims({
  rows,
  open,
}: {
  rows: Claim[];
  open: (id: string) => void;
}) {
  const [q, setQ] = useState("");
  const filtered = rows.filter((c) =>
    (
      c.title +
      " " +
      c.id +
      " " +
      (c.customer || "") +
      " " +
      (c.investigator || "") +
      " " +
      c.status
    )
      .toLowerCase()
      .includes(q.toLowerCase()),
  );
  return (
    <Panel
      title="Claim register"
      side={<span className="cs-count">{rows.length}</span>}
    >
      <label className="cs-search">
        <Search size={17} />
        <input
          aria-label="Search claims"
          placeholder="Search by claim, customer or status"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
      </label>
      {filtered.length ? (
        <div className="cs-tablewrap">
          <table>
            <thead>
              <tr>
                <th>Claim</th>
                <th>Submitted</th>
                <th>Status</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((c) => (
                <tr key={c.id}>
                  <td>
                    <button className="cs-name" onClick={() => open(c.id)}>
                      {c.title}
                      <small>{c.id}</small>
                    </button>
                  </td>
                  <td>{dateLabel(c.created)}</td>
                  <td>
                    <Status value={c.status} />
                  </td>
                  <td>
                    <button
                      aria-label={"Open " + c.id}
                      onClick={() => open(c.id)}
                    >
                      <ArrowRight size={17} />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <Empty>
          {q
            ? "No matching claims."
            : "Claims will appear here when submitted or assigned."}
        </Empty>
      )}
    </Panel>
  );
}
function Files({ required = false }: { required?: boolean }) {
  return (
    <Field name="Supporting documents">
      <span className="cs-upload">
        <UploadCloud size={23} />
        <span>Vehicle photos, repair estimates or voice recordings</span>
        <small>Up to 8 MB per file · 32 MB per submission</small>
        <input
          type="file"
          name="files"
          multiple
          required={required}
          accept=".pdf,.jpg,.jpeg,.png,.webp,.svg,.wav,.mp3,.ogg,.webm,.m4a,.txt"
        />
      </span>
    </Field>
  );
}
export function SubmitClaim({ onDone }: { onDone: (id: string) => void }) {
  return (
    <Panel title="Incident details">
      <ActionForm
        label="Submit claim"
        run={async (f) => {
          if (!(f.get("files") as File)?.size) f.delete("files");
          if (!f.get("estimated_amount_eur")) f.delete("estimated_amount_eur");
          const r = await api<{ id: string }>("/claims", "POST", f);
          onDone(r.id);
        }}
      >
        <div className="cs-two">
          <Field name="Policy number">
            <input
              name="policy_id"
              required
              placeholder="As shown on your schedule"
            />
          </Field>
          <Field name="Incident date">
            <input name="incident_date" type="date" required />
          </Field>
        </div>
        <Field name="Incident type">
          <select name="incident_type">
            {[
              "collision",
              "theft",
              "vandalism",
              "mechanical failure",
              "other",
            ].map((t) => (
              <option key={t}>{t}</option>
            ))}
          </select>
        </Field>
        <div className="cs-two">
          <Field name="Vehicle registration (optional)">
            <input name="registration" maxLength={40} />
          </Field>
          <Field name="Estimated loss in EUR (optional)">
            <input
              type="number"
              min="0"
              step="0.01"
              name="estimated_amount_eur"
            />
          </Field>
        </div>
        <Field name="What happened?">
          <textarea name="description" required maxLength={1500} rows={4} />
        </Field>
        <Files />
      </ActionForm>
    </Panel>
  );
}

export function CaseDesk({
  id,
  d,
  back,
  reload,
}: {
  id: string;
  d: Dashboard;
  back: () => void;
  reload: () => void;
}) {
  const [c, set] = useState<Detail | null>(null),
    [error, setError] = useState(""),
    [tick, bump] = useState(0),
    [tab, setTab] = useState("Overview"),
    [ask, setAsk] = useState<{ answer: string; citations: string[] } | null>(
      null,
    ),
    [action, setAction] = useState("request_evidence");
  const front = d.user.role === "customer",
    root = "/claims/" + encodeURIComponent(id);
  useEffect(() => {
    let live = true;
    let timer: ReturnType<typeof setTimeout>;
    async function read() {
      try {
        const v = await api<Detail>(root);
        if (live) {
          set(v);
          setError("");
          if (["running", "queued", "received"].includes(v.status))
            timer = setTimeout(read, 2500);
        }
      } catch (e) {
        if (live) setError((e as Error).message);
      }
    }
    void read();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [root, tick]);
  const refresh = () => {
    bump((v) => v + 1);
    reload();
  };
  if (error)
    return (
      <div role="alert">
        {error} <button onClick={back}>Back to claims</button>
      </div>
    );
  if (!c) return <p role="status">Loading claim…</p>;
  const files = c.attachments || [],
    ev = c.evidence || [],
    base = "/portal-api" + root;
  return (
    <div className="cs-stack">
      <button className="cs-link" onClick={back}>
        <ArrowLeft size={15} /> Claims
      </button>
      <div className="cs-detailhead">
        <div>
          <small className="cs-mono">{c.id}</small>
          <h1>{c.title}</h1>
        </div>
        <Status value={c.status} />
      </div>
      {!front && (
        <nav className="cs-tabs" aria-label="Claim views">
          {["Overview", "Evidence", "Graph", "Review", "Assistant"].map((t) => (
            <button
              key={t}
              aria-current={t === tab ? "page" : undefined}
              onClick={() => setTab(t)}
            >
              {t}
            </button>
          ))}
        </nav>
      )}
      {tab === "Overview" && (
        <>
          <Panel title={front ? "Claim progress" : "Case summary"}>
            <dl className="cs-kv">
              <div>
                <dt>Current status</dt>
                <dd>
                  <Status value={c.status} />
                </dd>
              </div>
              <div>
                <dt>Submitted</dt>
                <dd>{dateLabel(c.created)}</dd>
              </div>
              {c.amount != null && (
                <div>
                  <dt>Eligible compensation</dt>
                  <dd>{eur(c.amount)}</dd>
                </div>
              )}
              {!front && c.decision && (
                <>
                  <div>
                    <dt>AI recommendation</dt>
                    <dd>{words(c.decision.decision)}</dd>
                  </div>
                  <div>
                    <dt>Fraud risk indicator</dt>
                    <dd>
                      {c.risk_band} · {c.decision.fraud_score ?? "Unassessed"}
                    </dd>
                  </div>
                </>
              )}
            </dl>
            {!front && c.decision && <p>{c.decision.explanation}</p>}
            {!front &&
              c.signals?.map((s) => (
                <p key={s.signal_id}>
                  {s.description} <small>{s.evidence_ids.join(", ")}</small>
                </p>
              ))}
            {c.version &&
              !["queued", "running", "failed"].includes(c.status) && (
                <div className="cs-actions">
                  <a className="cs-link" href={base + "/letter"} download>
                    <Download size={16} /> Decision letter
                  </a>
                  {!front && (
                    <a className="cs-link" href={base + "/report"} download>
                      <Download size={16} /> Investigation report
                    </a>
                  )}
                </div>
              )}
          </Panel>
          {c.status === "missing" && (
            <Panel title="Requested documents">
              <p>
                {c.requested.map(words).join(", ") ||
                  "Additional supporting documents requested."}
              </p>
              {front && (
                <ActionForm
                  label="Send documents"
                  after={refresh}
                  run={(f) => {
                    f.set("expected_version", String(c.version));
                    return api(root + "/documents", "POST", f);
                  }}
                >
                  <Files required />
                </ActionForm>
              )}
            </Panel>
          )}
          {d.user.role === "admin" && (
            <Panel title="Claim assignment">
              <ActionForm
                label="Save assignment"
                after={refresh}
                run={(f) =>
                  api(root + "/assignment", "PUT", {
                    customer: f.get("customer") || null,
                    investigator: f.get("investigator") || null,
                  })
                }
              >
                <div className="cs-two">
                  {(["customer", "investigator"] as const).map((role) => (
                    <Field key={role} name={role}>
                      <select
                        name={role}
                        defaultValue={
                          d.claims.find((x) => x.id === id)?.[role] || ""
                        }
                      >
                        <option value="">Unassigned</option>
                        {d.accounts
                          ?.filter((a) => a.active && a.role === role)
                          .map((a) => (
                            <option key={a.username}>{a.username}</option>
                          ))}
                      </select>
                    </Field>
                  ))}
                </div>
              </ActionForm>
            </Panel>
          )}
        </>
      )}
      {tab === "Evidence" && (
        <>
          <Panel title="Original attachments">
            {files.length === 0 && <Empty>No attachments available.</Empty>}
            {files.map((a) => {
              const url = base + "/assets/" + encodeURIComponent(a.id);
              const masks = ev.flatMap((e) => {
                const value = e.attributes?.value;
                if (
                  e.attributes?.asset_id !== a.id ||
                  e.attributes?.field !== "vehicle_damage" ||
                  !value ||
                  typeof value !== "object" ||
                  Array.isArray(value) ||
                  typeof value.mask_ref !== "string"
                )
                  return [];
                const matches = files.filter(
                  (f) =>
                    f.id !== a.id &&
                    f.type.startsWith("image/") &&
                    (f.id === value.mask_ref || f.name === value.mask_ref),
                );
                return matches.length === 1 ? [matches[0]] : [];
              });
              const regions = ev
                .filter((e) => e.attributes?.asset_id === a.id)
                .map((e) =>
                  readDamage(String(e.attributes?.field), e.attributes?.value),
                )
                .filter((v) => v !== null);
              return (
                <div className="cs-asset" key={a.id}>
                  <a href={url} target="_blank" rel="noreferrer">
                    <FileText size={16} />
                    {a.name}
                  </a>
                  {a.type.startsWith("image/") && (
                    <figure className="cs-photo">
                      <Image
                        unoptimized
                        width={600}
                        height={400}
                        src={url}
                        alt={a.name}
                      />
                      {regions.map((r, i) => (
                        <span
                          key={i}
                          title={r.label}
                          style={{
                            left: r.bbox[0] * 100 + "%",
                            top: r.bbox[1] * 100 + "%",
                            width: (r.bbox[2] - r.bbox[0]) * 100 + "%",
                            height: (r.bbox[3] - r.bbox[1]) * 100 + "%",
                          }}
                        />
                      ))}
                    </figure>
                  )}
                  {masks.map((m) => (
                    <a
                      key={m.id}
                      href={base + "/assets/" + encodeURIComponent(m.id)}
                      target="_blank"
                      rel="noreferrer"
                    >
                      View segmentation mask · {m.name}
                    </a>
                  ))}
                  {regions.length > 0 && !masks.length && (
                    <small>
                      Detected regions shown. No segmentation mask supplied.
                    </small>
                  )}
                  {a.type.startsWith("audio/") && <audio controls src={url} />}
                </div>
              );
            })}
          </Panel>
          <Panel title="Extracted observations and policy clauses">
            <div className="cs-evidence">
              {ev
                .filter((e) => e.attributes?.field !== "processing_receipt")
                .map((e) => (
                  <EvidenceCard key={e.evidence_id} evidence={e} />
                ))}
            </div>
          </Panel>
        </>
      )}
      {tab === "Graph" && (
        <Panel title="Evidence relationships">
          {c.graph ? (
            <EvidenceGraph graph={c.graph} />
          ) : (
            <Empty>The graph becomes available after assessment.</Empty>
          )}
        </Panel>
      )}
      {tab === "Review" && (
        <Panel title="Investigator decision">
          {c.version ? (
            <ActionForm
              label="Record review"
              after={refresh}
              run={(f) =>
                api(root + "/review", "POST", {
                  expected_version: c.version,
                  action: f.get("action"),
                  justification: f.get("justification"),
                  citations: f.getAll("citations"),
                  requested_fields:
                    action === "request_evidence" ? f.getAll("fields") : [],
                })
              }
            >
              <Field name="Action">
                <select
                  name="action"
                  value={action}
                  onChange={(e) => setAction(e.target.value)}
                >
                  {["request_evidence", "approve", "decline", "escalate"].map(
                    (v) => (
                      <option key={v} value={v}>
                        {words(v)}
                      </option>
                    ),
                  )}
                </select>
              </Field>
              {action === "request_evidence" && (
                <Field name="Document required">
                  <select name="fields">
                    {[
                      "repair_amount_eur",
                      "vehicle_damage",
                      "policy_clause",
                      "incident_description",
                      "incident_date",
                      "policy_id",
                    ].map((v) => (
                      <option key={v}>{v}</option>
                    ))}
                  </select>
                </Field>
              )}
              <fieldset>
                <legend>Supporting evidence</legend>
                {ev.map((e) => (
                  <label className="cs-check" key={e.evidence_id}>
                    <input
                      type="checkbox"
                      name="citations"
                      value={e.evidence_id}
                    />
                    {e.claim}
                  </label>
                ))}
              </fieldset>
              <Field name="Justification">
                <textarea name="justification" rows={3} required />
              </Field>
            </ActionForm>
          ) : (
            <Empty>The claim is awaiting an automated recommendation.</Empty>
          )}
        </Panel>
      )}
      {tab === "Assistant" && (
        <Panel title="Claim investigation assistant">
          {c.version ? (
            <>
              <ActionForm
                label="Ask assistant"
                run={async (f) =>
                  setAsk(
                    await api(root + "/chat", "POST", {
                      question: f.get("question"),
                    }),
                  )
                }
              >
                <Field name="Question about this claim">
                  <textarea
                    required
                    name="question"
                    rows={2}
                    placeholder="Which policy clauses apply?"
                  />
                </Field>
              </ActionForm>
              {ask && (
                <div className="cs-answer">
                  <p>{ask.answer}</p>
                  <small>{ask.citations.join(" · ")}</small>
                </div>
              )}
            </>
          ) : (
            <Empty>
              Validated evidence is needed before asking a question.
            </Empty>
          )}
        </Panel>
      )}
    </div>
  );
}
