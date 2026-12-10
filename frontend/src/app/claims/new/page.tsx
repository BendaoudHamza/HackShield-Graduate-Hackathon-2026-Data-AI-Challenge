"use client";

import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { CheckCircle2, Circle, FileText, ImageIcon, Loader2, Mic, Trash2, XCircle } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { FileDrop } from "@/components/file-drop";
import { ApiNotice, Button, PageHeader, Panel } from "@/components/ui";
import { ApiError, api } from "@/lib/api/client";

/* Contract 1.1.0 section 15 limits, used only until /attachments/allowed answers.
   .svg is added here because the official hackathon claims ship SVG damage images and the
   vision agent sanitises them; its acceptance by the decision API is pending with Douaa
   (docs/multimodal/POINTS_A_VALIDER_DOUAA.md). Once the server publishes its list, it wins. */
const CONTRACT_LIMITS: { ext: string[]; max: number }[] = [
  { ext: [".jpg", ".jpeg", ".png", ".svg"], max: 10 * 1024 * 1024 },
  { ext: [".pdf", ".txt"], max: 15 * 1024 * 1024 },
  { ext: [".wav", ".mp3", ".m4a"], max: 24 * 1024 * 1024 },
];
const INCIDENT_TYPES = [
  ["collision", "Collision"],
  ["mechanical_failure", "Panne mécanique"],
  ["theft", "Vol"],
  ["glass", "Bris de glace"],
  ["other", "Autre"],
] as const;

type Step = { label: string; state: "todo" | "running" | "done" | "error"; detail?: string };

function newClaimId() {
  const d = new Date();
  const stamp = `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, "0")}${String(d.getDate()).padStart(2, "0")}`;
  return `CLM-${stamp}-${Math.random().toString(36).slice(2, 6).toUpperCase()}`;
}

function formatSize(bytes: number) {
  if (bytes < 1024) return `${bytes} o`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toLocaleString("fr-FR", { maximumFractionDigits: 1 })} Ko`;
  return `${(bytes / 1024 / 1024).toLocaleString("fr-FR", { maximumFractionDigits: 1 })} Mo`;
}

function FilePreview({ file, onRemove, problem }: { file: File; onRemove: () => void; problem?: string }) {
  const isImage = file.type.startsWith("image/");
  const img = useRef<HTMLImageElement>(null);
  // The object URL lives entirely inside the effect: created and revoked as a pair, so a
  // double-run in development (strict mode) can no longer revoke the URL the <img> still uses.
  // An SVG shown through <img> never runs its scripts.
  useEffect(() => {
    if (!isImage) return;
    const url = URL.createObjectURL(file);
    if (img.current) img.current.src = url;
    return () => URL.revokeObjectURL(url);
  }, [file, isImage]);
  const Icon = file.type.startsWith("audio/") ? Mic : isImage ? ImageIcon : FileText;
  return (
    <li className={clsx("flex items-center gap-3 rounded-md border px-3 py-2", problem ? "border-excluded/40 bg-excluded-tint" : "border-line")}>
      {isImage ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img ref={img} alt="" className="size-12 rounded border border-line bg-white object-contain" />
      ) : (
        <span className="grid size-12 place-items-center rounded border border-line">
          <Icon className="size-5 text-ink-soft" aria-hidden />
        </span>
      )}
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm text-ink">{file.name}</p>
        <p className={clsx("text-xs", problem ? "text-excluded" : "text-ink-faint")}>{problem ?? formatSize(file.size)}</p>
      </div>
      <button type="button" onClick={onRemove} className="rounded p-1.5 text-ink-faint hover:text-excluded" aria-label={`Retirer ${file.name}`}>
        <Trash2 className="size-4" />
      </button>
    </li>
  );
}

export default function NewClaimPage() {
  const allowed = useQuery({ queryKey: ["allowed"], queryFn: api.allowedAttachments, retry: false });
  // generated on first submit (client only): a render-time random id breaks hydration
  const [claimId, setClaimId] = useState<string | null>(null);
  const [form, setForm] = useState({ policy_id: "", date: "", type: "collision", description: "", amount: "" });
  const [files, setFiles] = useState<File[]>([]);
  const [steps, setSteps] = useState<Step[]>([]);
  const [error, setError] = useState<unknown>(null);
  const [touched, setTouched] = useState(false);
  const running = steps.some((s) => s.state === "running");
  const done = steps.length > 0 && steps.every((s) => s.state === "done");

  const limits = allowed.data?.length
    ? allowed.data.map((a) => ({ ext: a.extensions.map((e) => (e.startsWith(".") ? e : `.${e}`)), max: a.max_size_bytes }))
    : CONTRACT_LIMITS;
  const accept = limits.flatMap((l) => l.ext).join(",");
  const problemOf = (f: File) => {
    const ext = f.name.slice(f.name.lastIndexOf(".")).toLowerCase();
    const rule = limits.find((l) => l.ext.includes(ext));
    if (!rule) return "Type de fichier non accepté par le serveur";
    if (f.size > rule.max) return `Trop volumineux (max ${Math.round(rule.max / 1024 / 1024)} Mo)`;
    return undefined;
  };

  const today = new Date().toISOString().slice(0, 10);
  const errors = {
    policy_id: !form.policy_id.trim() ? "Indiquez le numéro de police." : "",
    date: !form.date ? "Indiquez la date du sinistre." : form.date > today ? "La date ne peut pas être dans le futur." : "",
    description: form.description.trim().length < 10 ? "Décrivez les circonstances (10 caractères minimum)." : "",
    amount: form.amount && (Number(form.amount) < 0 || Number.isNaN(Number(form.amount))) ? "Montant invalide." : "",
    files: files.some((f) => problemOf(f)) ? "Retirez les pièces refusées." : "",
  };
  const valid = Object.values(errors).every((e) => !e);

  const setStep = (i: number, patch: Partial<Step>) => setSteps((s) => s.map((x, j) => (j === i ? { ...x, ...patch } : x)));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setTouched(true);
    if (!valid || running) return;
    setError(null);
    const plan: Step[] = [
      { label: "Création du dossier", state: "todo" },
      ...files.map((f) => ({ label: `Envoi de ${f.name}`, state: "todo" as const })),
      { label: "Lancement de l'analyse", state: "todo" },
    ];
    setSteps(plan);
    const id = claimId ?? newClaimId(); // a retry keeps the same id
    setClaimId(id);
    let i = 0;
    try {
      setStep(i, { state: "running" });
      await api.createClaim({
        claim_id: id,
        domain: "auto",
        form_data: {
          claim_id: id,
          policy_id: form.policy_id.trim(),
          incident: { date: form.date, type: form.type, description: form.description.trim() },
          ...(form.amount ? { estimated_amount_eur: Number(form.amount) } : {}),
          attachments: files.map((f) => f.name),
          reported_by: "policyholder",
        },
      });
      setStep(i++, { state: "done" });
      for (const f of files) {
        setStep(i, { state: "running" });
        await api.uploadAttachment(id, f);
        setStep(i++, { state: "done" });
      }
      setStep(i, { state: "running" });
      const run = await api.process(id);
      setStep(i, { state: "done", detail: `exécution ${run.run_id}` });
    } catch (err) {
      setStep(i, { state: "error", detail: err instanceof ApiError ? err.message : String(err) });
      setError(err);
    }
  }

  const field = "mt-1 w-full rounded-md border border-line-strong bg-panel px-3 py-2 text-sm text-ink";
  const err = (k: keyof typeof errors) =>
    touched && errors[k] ? <p className="mt-1 text-xs text-excluded" role="alert">{errors[k]}</p> : null;

  return (
    <>
      <PageHeader
        title="Déclarer un sinistre"
        intro="Renseignez les circonstances et joignez vos pièces. Le dossier est ensuite analysé, et toute conclusion renverra aux pièces sur lesquelles elle s'appuie."
      />
      <form onSubmit={submit} noValidate className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <Panel title="Circonstances" aside={<span className="font-mono">{claimId ?? "numéro attribué à l'envoi"}</span>}>
          <div className="space-y-4">
            <label className="block text-sm text-ink-soft">
              Numéro de police
              <input className={field} value={form.policy_id} onChange={(e) => setForm({ ...form, policy_id: e.target.value })} placeholder="POL-…" />
              {err("policy_id")}
            </label>
            <div className="grid gap-4 sm:grid-cols-2">
              <label className="block text-sm text-ink-soft">
                Date du sinistre
                <input type="date" max={today} className={field} value={form.date} onChange={(e) => setForm({ ...form, date: e.target.value })} />
                {err("date")}
              </label>
              <label className="block text-sm text-ink-soft">
                Nature du sinistre
                <select className={field} value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value })}>
                  {INCIDENT_TYPES.map(([v, l]) => (
                    <option key={v} value={v}>
                      {l}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <label className="block text-sm text-ink-soft">
              Que s&apos;est-il passé ?
              <textarea rows={4} className={field} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
              {err("description")}
            </label>
            <label className="block text-sm text-ink-soft">
              Montant estimé des dégâts (EUR, facultatif)
              <input inputMode="decimal" className={field} value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} />
              {err("amount")}
            </label>
          </div>
        </Panel>

        <div className="space-y-6">
          <Panel title="Pièces jointes" aside={`${files.length} pièce${files.length > 1 ? "s" : ""}`}>
            <FileDrop
              accept={accept}
              multiple
              hint={`Photos, devis, déclaration vocale (${limits.flatMap((l) => l.ext).join(", ")}).`}
              onFiles={(fs) => setFiles((cur) => [...cur, ...fs.filter((f) => !cur.some((c) => c.name === f.name))])}
            />
            {allowed.isError && !["offline", "core_missing"].includes((allowed.error as ApiError).kind) && (
              <p className="mt-2 text-xs text-ink-faint">
                Le serveur ne publie pas encore ses types acceptés : limites du contrat appliquées.
              </p>
            )}
            {files.length > 0 && (
              <ul className="mt-4 space-y-2">
                {files.map((f) => (
                  <FilePreview key={f.name} file={f} problem={problemOf(f)} onRemove={() => setFiles((c) => c.filter((x) => x !== f))} />
                ))}
              </ul>
            )}
            {err("files")}
          </Panel>

          <Panel title="Envoi">
            {steps.length > 0 && (
              <ol className="mb-4 space-y-2" aria-live="polite">
                {steps.map((s, i) => (
                  <li key={i} className="flex items-start gap-2 text-sm">
                    {s.state === "done" && <CheckCircle2 className="mt-0.5 size-4 text-covered" aria-label="terminé" />}
                    {s.state === "running" && <Loader2 className="mt-0.5 size-4 animate-spin text-evidence" aria-label="en cours" />}
                    {s.state === "error" && <XCircle className="mt-0.5 size-4 text-excluded" aria-label="échec" />}
                    {s.state === "todo" && <Circle className="mt-0.5 size-4 text-line-strong" aria-label="à faire" />}
                    <span className="text-ink">
                      {s.label}
                      {s.detail && <span className="block text-xs text-ink-faint">{s.detail}</span>}
                    </span>
                  </li>
                ))}
              </ol>
            )}
            {Boolean(error) && <div className="mb-4"><ApiNotice error={error} what="l'enregistrement de ce dossier" /></div>}
            {done ? (
              <Link href={`/claims/${encodeURIComponent(claimId ?? "")}`}>
                <Button type="button">Suivre le dossier {claimId}</Button>
              </Link>
            ) : (
              <Button type="submit" disabled={running}>
                {running ? "Envoi en cours…" : "Envoyer le dossier"}
              </Button>
            )}
          </Panel>
        </div>
      </form>
    </>
  );
}
