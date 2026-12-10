import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../api/client";
import type { ClaimRunResponse } from "../api/types";
import { StepList } from "../components/StepList";
import { Banner, Button, Card, DecisionBadge, ErrorChip, Icon, RouteBadge } from "../components/ui";
import { AGENTS, formatEur, INCIDENT_LABEL } from "../lib/format";
import { useAsync } from "../lib/useAsync";

const MAX_FILES = 10;
const MAX_BYTES = 10 * 1024 * 1024;
const ACCEPT = ".pdf,.txt,.png,.jpg,.jpeg,.webp,.svg";

const input = "w-full rounded border border-outline-strong bg-surface px-3 py-2 text-sm focus:border-primary focus:outline-2 focus:outline-primary-container";

function Field({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <label className="block">
      <span className="mb-1 block text-sm font-semibold text-ink">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-muted">{hint}</span>}
    </label>
  );
}

/** Screen 2: submit a claim (synthetic format) with its attachments and follow the pipeline. */
export default function NewClaim() {
  const policies = useAsync(() => api.policies());
  const [files, setFiles] = useState<File[]>([]);
  const [fileError, setFileError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [response, setResponse] = useState<ClaimRunResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!busy) return;
    const started = Date.now();
    const timer = setInterval(() => setElapsed(Date.now() - started), 400);
    return () => clearInterval(timer);
  }, [busy]);

  function addFiles(list: FileList | null) {
    if (!list) return;
    const next = [...files];
    for (const file of Array.from(list)) {
      if (file.size > MAX_BYTES) {
        setFileError(`${file.name} dépasse 10 Mo.`);
        continue;
      }
      if (!next.some((f) => f.name === file.name)) next.push(file);
    }
    if (next.length > MAX_FILES) setFileError(`${MAX_FILES} fichiers maximum.`);
    setFiles(next.slice(0, MAX_FILES));
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const amount = String(data.get("amount") ?? "").trim();
    const claim = {
      claim_id: String(data.get("claim_id") ?? "").trim(),
      policy_id: String(data.get("policy_id") ?? "").trim(),
      incident: {
        date: String(data.get("date") ?? ""),
        type: String(data.get("type") ?? ""),
        description: String(data.get("description") ?? "").trim(),
      },
      estimated_amount_eur: amount === "" ? null : Number(amount),
      attachments: files.map((f) => f.name),
      reported_by: "policyholder",
    };
    setBusy(true);
    setElapsed(0);
    setResponse(null);
    setError(null);
    try {
      setResponse(await api.submitClaim(claim, files));
    } catch (err) {
      if (err instanceof ApiError && err.status === 422 && err.body && typeof err.body === "object" && "result" in err.body) {
        setResponse(err.body as ClaimRunResponse);
      } else {
        setError(err instanceof Error ? err.message : String(err));
      }
    } finally {
      setBusy(false);
    }
  }

  const result = response?.result;
  const rejected = response !== null && !result?.decision;

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-[28px] leading-9 font-semibold">Nouveau dossier</h1>
        <p className="text-muted">Déclaration, pièces jointes, puis analyse par les 10 agents.</p>
      </div>

      <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
        <form onSubmit={(e) => void submit(e)} className="space-y-6">
          <Card title="Déclaration">
            <div className="grid gap-4 md:grid-cols-2">
              <Field label="Numéro de dossier">
                <input name="claim_id" required pattern="[A-Za-z0-9._\-]+" placeholder="CLM-2026-0042" className={input} />
              </Field>
              <Field label="Numéro de police" hint="Polices connues proposées ; une police inconnue part en revue humaine.">
                <input name="policy_id" required list="policies" placeholder="POL-SYN-AUTO-001" className={input} />
                <datalist id="policies">
                  {policies.data?.map((p) => (
                    <option key={p.policy_id} value={p.policy_id}>
                      {p.coverage.join(", ")} — franchise {formatEur(p.deductible_eur)}
                    </option>
                  ))}
                </datalist>
              </Field>
              <Field label="Date du sinistre">
                <input name="date" type="date" required className={input} />
              </Field>
              <Field label="Type d'incident">
                <select name="type" required className={input} defaultValue="collision">
                  {Object.entries(INCIDENT_LABEL).map(([value, label]) => (
                    <option key={value} value={value}>{label}</option>
                  ))}
                </select>
              </Field>
              <Field label="Montant déclaré (EUR)" hint="Facultatif : le montant retenu vient du devis.">
                <input name="amount" type="number" min="0" step="0.01" className={input} />
              </Field>
              <div className="md:col-span-2">
                <Field label="Description">
                  <textarea name="description" required rows={3} className={input} placeholder="Choc latéral en se garant…" />
                </Field>
              </div>
            </div>
          </Card>

          <Card title="Pièces jointes">
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragging(false);
                addFiles(e.dataTransfer.files);
              }}
              onClick={() => fileInput.current?.click()}
              className={`flex cursor-pointer flex-col items-center rounded-md border-2 border-dashed p-8 text-center ${
                dragging ? "border-primary bg-primary-tint" : "border-outline-strong"
              }`}
            >
              <Icon name="upload_file" className="!text-[36px] text-primary" />
              <p className="mt-2 font-semibold">Déposez le devis (PDF / texte) et les photos</p>
              <p className="text-xs text-muted">{MAX_FILES} fichiers max, 10 Mo par fichier</p>
              <input ref={fileInput} type="file" multiple accept={ACCEPT} hidden onChange={(e) => addFiles(e.target.files)} />
            </div>
            {fileError && <p className="mt-2 text-sm text-on-danger-tint">{fileError}</p>}
            {files.length > 0 && (
              <ul className="mt-4 divide-y divide-outline rounded border border-outline">
                {files.map((f) => (
                  <li key={f.name} className="flex items-center gap-3 px-3 py-2 text-sm">
                    <Icon name={f.type.startsWith("image") ? "image" : "description"} className="text-muted" />
                    <span className="flex-1 truncate">{f.name}</span>
                    <span className="text-xs text-muted">{Math.ceil(f.size / 1024)} Ko</span>
                    <button
                      type="button"
                      aria-label={`Retirer ${f.name}`}
                      onClick={() => setFiles(files.filter((x) => x !== f))}
                      className="text-muted hover:text-axa-red"
                    >
                      <Icon name="close" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <div className="flex justify-end">
            <Button type="submit" icon="play_arrow" disabled={busy}>
              {busy ? "Analyse en cours…" : "Analyser le dossier"}
            </Button>
          </div>
        </form>

        <div className="space-y-6">
          <Card title="Progression du pipeline">
            {!busy && !result && <p className="text-sm text-muted">Les étapes s'affichent ici pendant l'analyse.</p>}
            {busy && (
              <ol className="space-y-2 text-sm">
                {AGENTS.map((a, i) => {
                  // Indicative only: the real statuses arrive with the trace.
                  const current = Math.min(AGENTS.length - 1, Math.floor(elapsed / 700));
                  const state = i < current ? "done" : i === current ? "running" : "waiting";
                  return (
                    <li key={a.step} className="flex items-center gap-2">
                      <Icon
                        name={state === "done" ? "check_circle" : state === "running" ? "progress_activity" : "radio_button_unchecked"}
                        className={state === "done" ? "text-success" : state === "running" ? "animate-spin text-primary" : "text-outline-strong"}
                      />
                      <span className={state === "waiting" ? "text-muted" : ""}>{a.name}</span>
                    </li>
                  );
                })}
              </ol>
            )}
            {result && <StepList steps={result.trace.steps} />}
          </Card>

          {error && <Banner tone="danger" icon="error" title="L'analyse n'a pas abouti">{error}</Banner>}

          {rejected && result && (
            <Banner tone="danger" icon="block" title="Dossier rejeté à l'entrée (invalid_input)">
              <ul className="list-disc pl-4">
                {result.errors.map((e, i) => <li key={i}>{e.message}</li>)}
              </ul>
              <p className="mt-2">Corrigez la déclaration ou les pièces puis relancez l'analyse.</p>
            </Banner>
          )}

          {response && result?.decision && (
            <Card title="Résultat">
              <div className="flex flex-wrap gap-2">
                <DecisionBadge decision={result.decision.coverage_decision} />
                <RouteBadge route={result.decision.route} />
              </div>
              <p className="mt-3 text-sm">Montant éligible : <strong>{formatEur(result.decision.eligible_amount_eur)}</strong></p>
              {response.summary.error_states.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-1">{response.summary.error_states.map((s) => <ErrorChip key={s} state={s} />)}</div>
              )}
              {!response.stored && <p className="mt-2 text-xs text-on-warning-tint">Résultat non enregistré (stockage indisponible).</p>}
              <Link to={`/dossiers/${encodeURIComponent(result.claim_id)}`} className="mt-4 inline-block">
                <Button icon="arrow_forward" disabled={!response.stored}>Voir le dossier</Button>
              </Link>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
