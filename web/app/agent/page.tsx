"use client";

import { ArrowDownToLine, ArrowRight, CheckCircle2, Clock3, FileText, ListChecks, RotateCw, Search } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { formatDate, formatMoney, incidentLabels, portal, type ReviewClaim } from "@/lib/portal";

type Filter = "pending" | "decided" | "all";

function Badge({ claim }: { claim: ReviewClaim }) {
  if (claim.decision === "covered") return <span className="badge positive">Pris en charge</span>;
  if (claim.decision === "not_covered") return <span className="badge negative">Refusé</span>;
  return <span className="badge waiting">En revue</span>;
}

export default function AgentPortal() {
  const [claims, setClaims] = useState<ReviewClaim[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [filter, setFilter] = useState<Filter>("pending");
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [decisionError, setDecisionError] = useState("");

  const refresh = useCallback(async () => {
    setLoading(true);
    setLoadError("");
    try {
      setClaims(await portal<ReviewClaim[]>("reviews"));
    } catch (error) {
      setLoadError((error as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);

  const pending = claims.filter((claim) => claim.status === "in_review").length;
  const needle = query.trim().toLowerCase();
  const filtered = claims.filter((claim) =>
    (filter === "all" || (filter === "pending" ? claim.status === "in_review" : claim.status === "decided"))
    && [claim.claim_id, claim.submission.policy_id].some((value) => value.toLowerCase().includes(needle)),
  );
  const selected = filtered.find((item) => item.claim_id === selectedId) || filtered[0];

  async function decide(event: FormEvent<HTMLFormElement>, claim: ReviewClaim) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setSaving(true);
    setDecisionError("");
    try {
      const result = await portal<ReviewClaim>(`reviews/${encodeURIComponent(claim.claim_id)}/decision`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ decision: data.get("decision"), reason: data.get("reason") }),
      });
      setClaims((current) => current.map((item) => item.claim_id === result.claim_id ? result : item));
      setFilter("all");
      setSelectedId(result.claim_id);
    } catch (error) {
      setDecisionError((error as Error).message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <header className="page-header agent-header">
        <div>
          <p className="eyebrow">Portail agent</p>
          <h1>File de revue</h1>
          <p>Consultez les déclarations reçues et enregistrez vos décisions.</p>
        </div>
        <button className="button secondary" type="button" onClick={refresh} disabled={loading || saving}><RotateCw size={16} /> Actualiser</button>
      </header>

      <div className="agent-metrics">
        <div className="card metric"><span className="section-icon"><Clock3 size={19} /></span><div><small>À examiner</small><strong>{pending}</strong></div></div>
        <div className="card metric"><span className="section-icon"><CheckCircle2 size={19} /></span><div><small>Décisions enregistrées</small><strong>{claims.length - pending}</strong></div></div>
        <div className="card metric"><span className="section-icon"><ListChecks size={19} /></span><div><small>Dossiers reçus</small><strong>{claims.length}</strong></div></div>
      </div>
      {loadError && <p className="notice error" role="alert">{loadError}</p>}

      <div className="agent-grid">
        <section className="card queue-card" aria-labelledby="queue-title">
          <div className="card-heading"><div><h2 id="queue-title">Dossiers</h2><p>Sélectionnez un dossier pour l’ouvrir.</p></div></div>
          <div className="queue-controls">
            <div className="filter-row" aria-label="Filtrer par état">
              {([["pending", "En revue"], ["decided", "Traités"], ["all", "Tous"]] as const).map(([value, label]) => (
                <button key={value} type="button" aria-pressed={filter === value} onClick={() => { setFilter(value); setDecisionError(""); }}>{label}</button>
              ))}
            </div>
            <label className="search-field">
              <Search size={17} /><span className="sr-only">Rechercher un dossier</span>
              <input value={query} onChange={(event) => { setQuery(event.target.value); setDecisionError(""); }} placeholder="Référence ou police" />
            </label>
          </div>
          {filtered.length ? (
            <ul className="queue-list">
              {filtered.map((item) => (
                <li key={item.claim_id}>
                  <button type="button" aria-pressed={selected?.claim_id === item.claim_id} onClick={() => { setSelectedId(item.claim_id); setDecisionError(""); }}>
                    <span className="queue-entry"><strong>{incidentLabels[item.submission.incident_type]}</strong><small>{item.claim_id}</small><Badge claim={item} /></span>
                    <ArrowRight size={16} />
                  </button>
                </li>
              ))}
            </ul>
          ) : <p className="queue-empty" role="status">{loading ? "Chargement des dossiers…" : "Aucun dossier dans cette vue."}</p>}
        </section>

        {selected ? (
          <section className="card review-card" aria-labelledby="review-title" key={selected.claim_id}>
            <div className="card-heading review-heading">
              <div><p className="reference-code">{selected.claim_id}</p><h2 id="review-title">{incidentLabels[selected.submission.incident_type]}</h2></div>
              <Badge claim={selected} />
            </div>
            <dl className="case-facts">
              <div><dt>Police</dt><dd>{selected.submission.policy_id}</dd></div>
              <div><dt>Date de l’incident</dt><dd>{formatDate(selected.submission.incident_date)}</dd></div>
              <div><dt>Montant déclaré</dt><dd>{formatMoney(selected.submission.estimated_amount_eur)}</dd></div>
            </dl>
            <div className="case-section"><h3>Déclaration du client</h3><p>{selected.submission.description}</p></div>
            <div className="case-section">
              <h3>Pièces jointes</h3>
              {selected.attachments.length ? <ul className="file-list">
                {selected.attachments.map((file) => (
                  <li key={file.id}><FileText size={16} /><span>{file.name}</span>
                    <a className="icon-button" href={`/api/portal/reviews/${encodeURIComponent(selected.claim_id)}/attachments/${file.id}`} download aria-label={`Télécharger ${file.name}`}><ArrowDownToLine size={17} /></a>
                  </li>
                ))}
              </ul> : <p>Aucune pièce jointe.</p>}
            </div>
            {selected.status === "decided" ? (
              <div className="decision-note" aria-live="polite">
                <h3>Décision enregistrée</h3><p>{selected.reason}</p>
                {selected.decided_at && <small>{formatDate(selected.decided_at)}</small>}
              </div>
            ) : (
              <form className="form-stack decision-form" onSubmit={(event) => decide(event, selected)}>
                <fieldset><legend>Décision de prise en charge</legend>
                  <div className="choice-row">
                    <label><input type="radio" name="decision" value="covered" required />Prendre en charge</label>
                    <label><input type="radio" name="decision" value="not_covered" required />Refuser la prise en charge</label>
                  </div>
                </fieldset>
                <label>Motif communiqué au client<textarea name="reason" minLength={5} maxLength={1500} rows={3} required placeholder="Indiquez le motif de votre décision." /></label>
                {decisionError && <p className="notice error" role="alert">{decisionError}</p>}
                <button type="submit" className="button primary self-start" disabled={saving}>{saving ? "Enregistrement…" : "Enregistrer la décision"}<CheckCircle2 size={17} /></button>
              </form>
            )}
          </section>
        ) : (
          <section className="card review-empty">
            <span className="section-icon"><ListChecks size={25} /></span>
            <h2>Aucun dossier sélectionné</h2><p>Les déclarations déposées apparaissent dans la file de revue.</p>
          </section>
        )}
      </div>
    </>
  );
}
