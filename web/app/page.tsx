"use client";

import { ArrowRight, Check, ClipboardCopy, Clock3, FileText, FolderOpen, RotateCw, Search, UploadCloud, X } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { formatDate, portal, type ClaimTracking } from "@/lib/portal";

const MAX_FILES = 6;
const MAX_BYTES = 5 * 1024 * 1024;

export default function ClientPortal() {
  const [files, setFiles] = useState<File[]>([]);
  const [receipt, setReceipt] = useState<ClaimTracking | null>(null);
  const [reference, setReference] = useState("");
  const [submitError, setSubmitError] = useState("");
  const [lookupError, setLookupError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [lookingUp, setLookingUp] = useState(false);
  const [copied, setCopied] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  function selectFiles(incoming: FileList | null) {
    if (!incoming?.length) return;
    const next = [...files];
    for (const file of Array.from(incoming)) {
      if (next.some((entry) => entry.name === file.name && entry.size === file.size)) continue;
      if (!/\.(pdf|txt|png|jpe?g|svg)$/i.test(file.name) || file.size > MAX_BYTES) {
        setSubmitError("Choisissez des fichiers PDF, TXT, JPG, PNG ou SVG de 5 Mo maximum.");
        return;
      }
      next.push(file);
    }
    if (next.length > MAX_FILES) {
      setSubmitError("Vous pouvez ajouter jusqu’à 6 pièces jointes.");
      return;
    }
    setSubmitError("");
    setFiles(next);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    files.forEach((file) => data.append("attachments", file));
    setSubmitError("");
    setSubmitting(true);
    try {
      const result = await portal<ClaimTracking>("claims", { method: "POST", body: data });
      setReceipt(result);
      setReference(result.claim_id);
      setLookupError("");
      setCopied(false);
      setFiles([]);
      form.reset();
      document.getElementById("suivi")?.scrollIntoView({ block: "nearest", behavior: "smooth" });
    } catch (error) {
      setSubmitError((error as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  async function lookup(event?: FormEvent<HTMLFormElement>) {
    event?.preventDefault();
    const value = (event ? reference : receipt?.claim_id || reference).trim().toUpperCase();
    if (!value) return;
    setLookingUp(true);
    setLookupError("");
    try {
      setReceipt(await portal<ClaimTracking>(`claims/${encodeURIComponent(value)}`));
      setReference(value);
      setCopied(false);
    } catch (error) {
      setReceipt(null);
      setLookupError((error as Error).message);
    } finally {
      setLookingUp(false);
    }
  }

  async function copyReference() {
    if (!receipt) return;
    try {
      await navigator.clipboard.writeText(receipt.claim_id);
      setCopied(true);
    } catch {
      setLookupError("Sélectionnez la référence ci-dessous pour la copier.");
    }
  }

  return (
    <>
      <header className="page-header">
        <p className="eyebrow">Espace client · Assurance auto</p>
        <h1>Mon dossier sinistre</h1>
        <div className="hero-actions">
          <a className="button hero-primary" href="#declaration-title">Déclarer un sinistre <ArrowRight size={16} /></a>
          <a className="button hero-link" href="#suivi">Suivre mon dossier <ArrowRight size={16} /></a>
        </div>
      </header>

      <div className="client-grid">
        <section className="card" aria-labelledby="declaration-title">
          <div className="card-heading">
            <span className="section-icon"><FileText size={20} /></span>
            <div><h2 id="declaration-title">Votre déclaration</h2><p>Renseignez les informations de l’incident.</p></div>
          </div>
          <form onSubmit={submit} className="form-stack">
            <div className="form-grid">
              <label>Numéro de police<input name="policy_id" required maxLength={80} placeholder="Ex. POL-SYN-AUTO-001" /></label>
              <label>Type d’incident<select name="incident_type" required defaultValue="">
                <option value="" disabled>Sélectionnez un type</option>
                <option value="collision">Collision</option>
                <option value="mechanical_failure">Panne mécanique</option>
              </select></label>
              <label>Date de l’incident<input type="date" name="incident_date" required /></label>
              <label>Montant estimé (€)<input type="number" name="estimated_amount_eur" required min="0" step="0.01" placeholder="0,00" /></label>
            </div>
            <label>Description de l’incident<textarea name="description" rows={4} required minLength={10} maxLength={3000} placeholder="Décrivez les circonstances et les dommages observés." /></label>
            <div>
              <label htmlFor="attachments">Pièces jointes <span className="optional">Facultatif</span></label>
              <input
                id="attachments" ref={fileInput} className="sr-only" type="file" multiple
                accept=".pdf,.txt,.png,.jpg,.jpeg,.svg"
                onChange={(event) => { selectFiles(event.target.files); event.target.value = ""; }}
              />
              <button
                className="dropzone" type="button" onClick={() => fileInput.current?.click()}
                onDragOver={(event) => event.preventDefault()}
                onDrop={(event) => { event.preventDefault(); selectFiles(event.dataTransfer.files); }}
              >
                <UploadCloud size={23} />
                <span><strong>Choisir des fichiers</strong> ou les déposer ici</span>
                <small>PDF, TXT, JPG, PNG ou SVG · 6 fichiers · 5 Mo par fichier</small>
              </button>
              {files.length > 0 && <ul className="file-list">
                {files.map((file, index) => (
                  <li key={`${file.name}-${index}`}>
                    <FileText size={16} /><span>{file.name}</span>
                    <button className="icon-button" type="button" aria-label={`Retirer ${file.name}`} onClick={() => setFiles(files.filter((_, position) => position !== index))}><X size={16} /></button>
                  </li>
                ))}
              </ul>}
            </div>
            {submitError && <p className="notice error" role="alert">{submitError}</p>}
            <div className="form-footer">
              <button className="button primary" disabled={submitting} type="submit">{submitting ? "Dépôt en cours…" : "Déposer le dossier"}<ArrowRight size={18} /></button>
            </div>
          </form>
        </section>

        <section id="suivi" className="card tracking-card" aria-labelledby="suivi-title">
          <div className="card-heading">
            <span className="section-icon"><Search size={20} /></span>
            <div><h2 id="suivi-title">Suivi du dossier</h2><p>Utilisez votre référence pour consulter son état.</p></div>
          </div>
          <form className="tracking-form" onSubmit={lookup}>
            <label htmlFor="reference">Référence du dossier</label>
            <div className="lookup-row">
              <input id="reference" required value={reference} onChange={(event) => setReference(event.target.value)} placeholder="VC-…" />
              <button className="button secondary" type="submit" disabled={lookingUp}>{lookingUp ? "Recherche…" : "Rechercher"}</button>
            </div>
          </form>
          {lookupError && <p className="notice error" role="alert">{lookupError}</p>}
          {receipt ? (
            <div className="receipt" aria-live="polite">
              <div className="receipt-header">
                <p className="reference-code">{receipt.claim_id}</p>
                <button className="icon-button" type="button" onClick={copyReference} aria-label="Copier la référence" title={copied ? "Référence copiée" : "Copier la référence"}>{copied ? <Check size={17} /> : <ClipboardCopy size={17} />}</button>
              </div>
              <ol className="timeline">
                <li><span className="timeline-icon completed"><Check size={15} /></span><div><strong>Dossier reçu</strong><small>{formatDate(receipt.created_at)}</small></div></li>
                <li><span className={`timeline-icon ${receipt.status === "decided" ? "completed" : "current"}`}><Clock3 size={15} /></span><div><strong>En revue</strong><small>Examen par un gestionnaire</small></div></li>
                <li><span className={`timeline-icon ${receipt.status === "decided" ? "completed" : ""}`}><FileText size={15} /></span><div><strong>{receipt.decision === "covered" ? "Prise en charge" : receipt.decision === "not_covered" ? "Prise en charge refusée" : "Décision"}</strong><small>{receipt.decided_at ? formatDate(receipt.decided_at) : "En attente"}</small></div></li>
              </ol>
              {receipt.reason && <p className="decision-note">{receipt.reason}</p>}
              <button className="button quiet" type="button" onClick={() => lookup()} disabled={lookingUp}><RotateCw size={16} /> Actualiser le suivi</button>
            </div>
          ) : (
            <div className="track-empty"><FolderOpen size={26} /><p>Votre référence apparaît ici après le dépôt.</p></div>
          )}
        </section>
      </div>
    </>
  );
}
