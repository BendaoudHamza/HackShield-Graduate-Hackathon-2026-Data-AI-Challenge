"use client";

import { useState, type FormEvent } from "react";

import { Notice } from "@/portal/ui";

import { getContract, listContracts, uploadContract } from "./api";
import { useRole } from "./role";
import { AdminOnly, Badge, Card, LoadState, PageTitle, moment, primaryClass, useLoad } from "./ui";

/**
 * The general conditions, version by version, clause by clause. Read-only: a new text is uploaded as the next
 * version, and every policy keeps the version it was signed under.
 */
export function ContractPage() {
  const role = useRole();
  const versions = useLoad("contracts", listContracts);
  const [picked, setPicked] = useState<number | null>(null);
  const shown = picked ?? versions.data?.[0]?.version ?? null; // newest first
  const clauses = useLoad(`clauses:${shown}`, () => (shown === null ? Promise.resolve([]) : getContract(shown)));

  return (
    <div className="mx-auto max-w-[1280px]">
      <PageTitle
        title="General conditions"
        sub="A text is never edited: uploading a new one adds a new version. Each policy keeps the version it was signed under, so a decision always cites the words it was made with."
      />
      {versions.loading || versions.error ? <LoadState error={versions.error} /> : (
        <div className="grid gap-6 lg:grid-cols-[320px_minmax(0,1fr)]">
          <div className="space-y-4">
            <ul className="space-y-2" aria-label="Versions">
              {versions.data?.map((v) => (
                <li key={v.version}>
                  <button
                    type="button"
                    aria-pressed={v.version === shown}
                    onClick={() => setPicked(v.version)}
                    className={`w-full rounded-[var(--radius-card)] border bg-surface px-4 py-3 text-left ${
                      v.version === shown ? "border-brand ring-1 ring-focus" : "border-line hover:border-line-2"}`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold">Version {v.version}</span>
                      {v.version === versions.data?.[0]?.version && <Badge tone="blue">latest</Badge>}
                    </div>
                    <div className="mt-0.5 text-[14px] text-ink-2">{v.title}</div>
                    <div className="mt-1 text-[13px] text-ink-3">
                      {v.clause_count} clauses · {v.policy_count} {v.policy_count === 1 ? "policy" : "policies"} · {moment(v.created_at)}
                    </div>
                    <div className="text-[12px] text-ink-3">{v.source_name}</div>
                  </button>
                </li>
              ))}
            </ul>
            {role === "admin"
              ? <UploadForm onUploaded={(version) => { setPicked(version); versions.reload(); }} />
              : <AdminOnly what="Uploading a new version" />}
          </div>
          <Card title={shown === null ? "No version" : `Version ${shown}`} sub="Each clause is quoted exactly as written">
            {clauses.loading || clauses.error ? <LoadState error={clauses.error} /> : (
              <ol className="divide-y divide-line">
                {clauses.data?.map((c) => (
                  <li key={c.clause_id} className="py-4 first:pt-1">
                    <div className="flex items-center gap-3">
                      <span className="rounded-md bg-brand px-2 py-0.5 font-mono text-[13px] font-semibold text-white">{c.clause_id}</span>
                      <span className="text-[16px] font-semibold">{c.title}</span>
                    </div>
                    <p className="mt-2 whitespace-pre-line text-[15px] leading-relaxed text-ink">{c.text}</p>
                  </li>
                ))}
              </ol>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}

/** Upload a Markdown contract as the next version (Admin). */
function UploadForm({ onUploaded }: { onUploaded: (version: number) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [message, setMessage] = useState<{ tone: "ok" | "error"; text: string } | null>(null);
  const [sending, setSending] = useState(false);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!file) return;
    setSending(true);
    setMessage(null);
    uploadContract(file)
      .then((v) => {
        setMessage({ tone: "ok", text: `Stored as version ${v.version} with ${v.clause_count} clauses.` });
        onUploaded(v.version);
      })
      .catch((e: Error) => setMessage({ tone: "error", text: e.message }))
      .finally(() => setSending(false));
  }

  return (
    <Card title="Upload a new version" sub="Markdown, one '## Clause <id> - <title>' heading per clause">
      <form onSubmit={submit} className="space-y-3">
        <input type="file" accept=".md,.markdown,.txt,text/markdown,text/plain" onChange={(e) => setFile(e.target.files?.[0] ?? null)}
               className="block w-full text-[14px] file:mr-3 file:rounded-[var(--radius-field)] file:border-0 file:bg-paper-2 file:px-3 file:py-2 file:font-medium" />
        <button type="submit" className={primaryClass} disabled={!file || sending}>{sending ? "Uploading…" : "Store as new version"}</button>
        {message && <Notice tone={message.tone}>{message.text}</Notice>}
      </form>
    </Card>
  );
}
