import React, { useEffect, useState } from 'react';
import {
  FileSearch,
  Upload,
  BarChart3,
  CheckCircle2,
  AlertTriangle,
  UserCheck,
  Loader2,
  Code2,
  Globe,
} from 'lucide-react';

function AxaLogo() {
  return (
    <svg width="46" height="46" viewBox="0 0 100 100" role="img" aria-label="Logo AXA">
      <rect width="100" height="100" fill="#00008f" />
      <polygon points="87,0 100,0 56,100 43,100" fill="#ff1721" />
      <text
        x="8"
        y="84"
        fill="#ffffff"
        fontFamily="Arial Black, Helvetica, sans-serif"
        fontWeight="900"
        fontSize="36"
        letterSpacing="-1"
      >
        AXA
      </text>
    </svg>
  );
}

function ResultPanel({ result, onReviewSaved }) {
  const [reviewAction, setReviewAction] = useState('Demander des pieces complementaires');
  const [reviewNote, setReviewNote] = useState('');
  const [reviewMsg, setReviewMsg] = useState('');
  const [showJson, setShowJson] = useState(false);

  if (!result) return null;

  const { decision, evidence_store: store, citations_valid: citsOk, invalid_citations: invalidCits } = result;

  const decisionBadgeClass =
    decision.decision === 'covered'
      ? 'ok'
      : decision.decision === 'not_covered'
      ? 'danger'
      : 'warn';

  const fraudBadgeClass =
    decision.fraud_risk === 'high'
      ? 'danger'
      : decision.fraud_risk === 'low'
      ? 'ok'
      : 'warn';

  async function handleSaveReview() {
    setReviewMsg('');
    try {
      const res = await fetch('/api/human-review', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ claim_id: decision.claim_id, revision: result.revision,
          action: reviewAction, note: reviewNote }),
      });
      if (!res.ok) throw new Error((await res.json()).detail || 'Enregistrement impossible.');
      setReviewMsg('Decision humaine enregistree.');
      setReviewNote('');
      onReviewSaved?.();
    } catch (error) {
      setReviewMsg(error.message);
    }
  }

  function citationLink(ref) {
    const evidence = store.evidences.find(e => e.evidence_id === ref || e.attributes?.clause_id === ref);
    return evidence ? <a className="citation-chip" key={ref} href={`#row-${evidence.evidence_id}`}>{ref}</a> : ref;
  }

  return (
    <div>
      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
          <h2 style={{ margin: 0 }}>Resultat de l&apos;arbitrage : {decision.claim_id}</h2>
          <span className={`pill ${decisionBadgeClass}`}>
            {decision.decision.toUpperCase()} — {decision.route}
          </span>
        </div>

        <div className="kpi-grid" style={{ marginTop: 16 }}>
          <div className="kpi">
            <div className="kpi-label">Decision</div>
            <div className="kpi-value">{decision.decision.toUpperCase()}</div>
          </div>
          <div className="kpi">
            <div className="kpi-label">Routage</div>
            <div className="kpi-value">{decision.route}</div>
          </div>
          <div className="kpi">
            <div className="kpi-label">Montant eligible</div>
            <div className="kpi-value">
              {decision.eligible_amount_eur !== null && decision.eligible_amount_eur !== undefined
                ? `${decision.eligible_amount_eur} EUR`
                : 'A determiner'}
            </div>
          </div>
          <div className="kpi">
            <div className="kpi-label">Score fraude</div>
            <div className="kpi-value">
              <span className={`pill ${fraudBadgeClass}`}>
                {decision.fraud_score.toFixed(2)} ({decision.fraud_risk})
              </span>
            </div>
          </div>
          <div className="kpi">
            <div className="kpi-label">Latence / Mode</div>
            <div className="kpi-value" style={{ fontSize: '1rem' }}>
              {decision.latency_ms} ms ({decision.mode})
            </div>
          </div>
        </div>

        {citsOk ? (
          <div className="alert ok">
            <CheckCircle2 size={16} style={{ verticalAlign: 'middle', marginRight: 6 }} />
            <strong>Citations verifiees (100 % presentes dans l&apos;EvidenceStore) :</strong>
            <div className="citation-list">
              {decision.citations.map(citationLink)}
            </div>
          </div>
        ) : (
          <div className="alert danger">
            <AlertTriangle size={16} style={{ verticalAlign: 'middle', marginRight: 6 }} />
            <strong>Citations invalides detectees :</strong> {invalidCits.join(', ')}
          </div>
        )}

        {result.inputs && <details><summary>Declaration et pieces recues</summary>
          <p>{result.inputs.incident?.date} · {result.inputs.incident?.type} · {result.inputs.incident?.description}</p>
          <p>{result.inputs.attachments.join(', ') || 'Aucune piece jointe'}</p></details>}
        {decision.trace && <details open><summary>Trace de traitement</summary>
          <ol>{decision.trace.map((step, i) => <li key={i}>{step.step} · <strong>{step.status}</strong>
            {' · '}{step.elapsed_ms} ms {step.event} {step.attempt && (' · essai ' + step.attempt)}</li>)}</ol></details>}
        {decision.checklist?.length > 0 && <section><h3>Controles a effectuer</h3><ul>
          {decision.checklist.map((item, i) => <li key={i}>{item.action} {item.evidence_ids.map(citationLink)}</li>)}
        </ul></section>}
        {store.fraud.scorecard && <section><h3>Calcul du risque · {store.fraud.total_points}/100</h3>
          <p>Base {store.fraud.base_points} points</p>
          {store.fraud.scorecard.map(item => <p key={item.evidence_id}>+{item.points} · {item.reason} {item.sources.map(citationLink)}</p>)}
        </section>}
        <div className="two-col">
          <div>
            <h3>Explication de l&apos;arbitre aveugle</h3>
            <div className="alert info">{decision.explanation}</div>

            <h3>Signaux de fraude &amp; Coherence</h3>
            <p style={{ marginTop: 0, fontSize: '0.9rem' }}>
              Statut de coherence : <strong>{store.consistency.status}</strong>
            </p>
            {decision.fraud_signals.length > 0 ? (
              decision.fraud_signals.map((sig, i) => (
                <div key={i} className="alert danger">
                  {sig}
                </div>
              ))
            ) : store.consistency.issues.length > 0 ? (
              store.consistency.issues.map((iss, i) => (
                <div key={i} className="alert warn">
                  {iss}
                </div>
              ))
            ) : (
              <div className="alert ok">Aucune incoherence detectee entre les pieces.</div>
            )}
          </div>

          <div>
            <h3>Projet de lettre client</h3>
            <textarea className="letter-box" readOnly value={decision.letter_draft || '(Aucun brouillon)'} />
          </div>
        </div>
      </div>

      {decision.needs_human_review && (
        <div className="card" style={{ borderColor: '#f59e0b' }}>
          <h3 style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <UserCheck size={20} /> Portail de Revue Humaine (Human-in-the-Loop)
          </h3>
          <div className="alert warn">
            Ce dossier requiert une validation humaine avant toute decision finale (regle de securite VeriClaim).
          </div>
          <div className="controls-row">
            <div className="field">
              <label>Decision du gestionnaire</label>
              <select value={reviewAction} onChange={(e) => setReviewAction(e.target.value)}>
                <option>Demander des pieces complementaires</option>
                <option value="approve">Approuver la prise en charge manuellement</option>
                <option>Escalader vers l&apos;equipe enquete fraude</option>
                <option value="deny">Refuser la prise en charge</option>
              </select>
            </div>
            <div className="field">
              <label>Note d&apos;audit</label>
              <input
                type="text"
                placeholder="Ex: Devis recu par email et verifie."
                value={reviewNote}
                onChange={(e) => setReviewNote(e.target.value)}
              />
            </div>
            <button className="btn btn-primary" disabled={['approve', 'deny'].includes(reviewAction) && !reviewNote.trim()} onClick={handleSaveReview}>
              Enregistrer
            </button>
          </div>
          {reviewMsg && (
            <div className="alert ok" style={{ marginTop: 12 }}>
              {reviewMsg}
            </div>
          )}
        </div>
      )}

      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
          <h3 style={{ margin: 0 }}>EvidenceStore (seule source lue par l&apos;arbitre)</h3>
          <button
            className="btn btn-outline"
            onClick={() => setShowJson((v) => !v)}
          >
            <Code2 size={15} /> {showJson ? 'Masquer JSON brut' : 'Voir JSON brut'}
          </button>
        </div>

        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>evidence_id</th>
                <th>Type</th>
                <th>Reference</th>
                <th>Confiance</th>
                <th>Conclusion extraite</th>
              </tr>
            </thead>
            <tbody>
              {store.evidences.map((ev) => (
                <tr key={ev.evidence_id} id={`row-${ev.evidence_id}`} tabIndex={-1}>
                  <td>
                    <code>{ev.evidence_id}</code>
                  </td>
                  <td>{ev.source_type}</td>
                  <td>{ev.source_ref}</td>
                  <td>{(ev.confidence * 100).toFixed(0)} %</td>
                  <td>{ev.claim}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {showJson && <pre className="json-view">{JSON.stringify(store, null, 2)}</pre>}
      </div>
    </div>
  );
}

function ReviewQueue() {
  const [cases, setCases] = useState([]);
  const [selected, setSelected] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  async function refresh() {
    setLoading(true);
    setError('');
    try {
      const response = await fetch('/api/review-queue');
      if (!response.ok) throw new Error('Impossible de charger la file.');
      const rows = await response.json();
      setCases(rows);
      setSelected(value => rows.some(row => row.decision.claim_id === value) ? value : rows[0]?.decision.claim_id || '');
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => { refresh(); }, []);
  const result = cases.find(row => row.decision.claim_id === selected);
  return <section><div className="card"><h2>File de revue humaine</h2>
    <button className="btn btn-outline" disabled={loading} onClick={refresh}>Actualiser</button>
    {error && <p role="alert">{error}</p>}
    {loading ? <p>Chargement...</p> : cases.length ? <label> Dossier en attente <select value={selected}
      onChange={e => setSelected(e.target.value)}>{cases.map(row => <option key={row.decision.claim_id}>
        {row.decision.claim_id}</option>)}</select></label> : !error && <p>Aucun dossier en attente.</p>}
    </div>{result && <ResultPanel key={result.revision || selected} result={result} onReviewSaved={refresh} />}</section>;
}


export default function App() {
  const [tab, setTab] = useState('demo');
  const [health, setHealth] = useState(null);
  const [offline, setOffline] = useState(false);

  // Tab 1 state
  const [cases, setCases] = useState([]);
  const [selectedCaseId, setSelectedCaseId] = useState('CLM-SYN-001');
  const [simulateMissing, setSimulateMissing] = useState(false);
  const [demoLoading, setDemoLoading] = useState(false);
  const [demoResult, setDemoResult] = useState(null);
  const [demoError, setDemoError] = useState('');

  // Tab 2 state
  const [customForm, setCustomForm] = useState({
    claim_id: 'CLM-CUSTOM-001',
    incident_date: '2026-11-17',
    incident_type: 'collision',
    description: 'Choc lateral sur la portiere avant gauche dans un parking.',
    estimated_amount_eur: 1850,
    coverage: 'collision_damage',
    deductible_eur: 300,
  });
  const [uploadImage, setUploadImage] = useState(null);
  const [uploadDoc, setUploadDoc] = useState(null);
  const [uploadLoading, setUploadLoading] = useState(false);
  const [uploadResult, setUploadResult] = useState(null);
  const [uploadError, setUploadError] = useState('');

  // Tab 3 state
  const [evalLoading, setEvalLoading] = useState(false);
  const [evalMetrics, setEvalMetrics] = useState(null);
  const [evalError, setEvalError] = useState('');

  useEffect(() => {
    fetch('/api/health')
      .then((r) => r.json())
      .then((data) => {
        setHealth(data);
        if (!data.has_gemini_key) setOffline(true);
      })
      .catch(() => setHealth({ status: 'offline' }));

    fetch('/api/cases')
      .then((r) => r.json())
      .then((data) => setCases(data))
      .catch(() => {});
  }, []);

  async function runDemoAnalysis() {
    setDemoLoading(true);
    setDemoError('');
    try {
      const res = await fetch('/api/analyze-case', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          case_id: selectedCaseId,
          simulate_missing_file: simulateMissing,
          offline,
        }),
      });
      if (!res.ok) throw new Error(`Erreur serveur (${res.status})`);
      setDemoResult(await res.json());
    } catch (err) {
      setDemoError(err.message);
    } finally {
      setDemoLoading(false);
    }
  }

  async function runCustomUpload(e) {
    e.preventDefault();
    setUploadLoading(true);
    setUploadError('');
    try {
      const fd = new FormData();
      Object.entries(customForm).forEach(([k, v]) => fd.append(k, String(v)));
      fd.append('offline', String(offline));
      if (uploadImage) fd.append('image', uploadImage);
      if (uploadDoc) fd.append('document', uploadDoc);

      const res = await fetch('/api/analyze-upload', { method: 'POST', body: fd });
      if (!res.ok) throw new Error(`Erreur serveur (${res.status})`);
      setUploadResult(await res.json());
    } catch (err) {
      setUploadError(err.message);
    } finally {
      setUploadLoading(false);
    }
  }

  async function runBenchmark() {
    setEvalLoading(true);
    setEvalError('');
    try {
      const res = await fetch('/api/evaluate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ offline }),
      });
      if (!res.ok) throw new Error(`Erreur serveur (${res.status})`);
      setEvalMetrics(await res.json());
    } catch (err) {
      setEvalError(err.message);
    } finally {
      setEvalLoading(false);
    }
  }

  return (
    <div>
      {/* AXA Top Blue Utility Strip */}
      <div className="axa-top-strip">
        HackShield Graduate Hackathon 2026 — Prototype VeriClaim (donnees 100 % synthetiques) ·
        <a href="http://127.0.0.1:8000/docs" target="_blank" rel="noreferrer">
          Documentation API FastAPI
        </a>
      </div>

      {/* AXA White Navigation Bar */}
      <header className="axa-navbar">
        <div className="axa-navbar-inner">
          <div className="axa-nav-left">
            <div className="axa-logo-wrap" onClick={() => setTab('demo')}>
              <AxaLogo />
              <div className="axa-logo-subtitle">
                <strong>VeriClaim</strong>
                <span>Tri &amp; Arbitrage Auto</span>
              </div>
            </div>

            <nav className="axa-nav-links" aria-label="Navigation principale">
              <button
                className={`axa-nav-link ${tab === 'demo' ? 'active' : ''}`}
                onClick={() => setTab('demo')}
              >
                Dossiers Demo
              </button>
              <span className="axa-nav-divider" />
              <button
                className={`axa-nav-link ${tab === 'upload' ? 'active' : ''}`}
                onClick={() => setTab('upload')}
              >
                Nouveau Dossier
              </button>
              <span className="axa-nav-divider" />
              <button
                className={`axa-nav-link ${tab === 'eval' ? 'active' : ''}`}
                onClick={() => setTab('eval')}
              >
                Evaluation &amp; Metriques
              </button>
              <button className={'axa-nav-link ' + (tab === 'queue' ? 'active' : '')}
                onClick={() => setTab('queue')}>File de revue</button>
            </nav>
          </div>

          <div className="axa-nav-right">
            {health?.status === 'ok' ? (
              <span className={`pill ${health.has_gemini_key && !offline ? 'ok' : 'warn'}`}>
                {health.has_gemini_key && !offline
                  ? `GEMINI (${health.gemini_model})`
                  : 'MODE LOCAL'}
              </span>
            ) : (
              <span className="pill danger">API HORS LIGNE</span>
            )}

            {health?.has_gemini_key && (
              <label className="toggle-label">
                <input
                  type="checkbox"
                  checked={offline}
                  onChange={(e) => setOffline(e.target.checked)}
                />
                Local
              </label>
            )}

            <span className="axa-nav-divider" />
            <span className="axa-lang">
              <Globe size={16} /> FRANCAIS
            </span>
          </div>
        </div>
      </header>

      <main className="app-shell">
        {tab === 'queue' && <ReviewQueue />}
        <section className="hero-banner">
          <div>
            <h1>VeriClaim — Tri &amp; Arbitrage Traceable des Sinistres Automobiles</h1>
            <p>
              Orchestrateur deterministe · Extraction multimodale · EvidenceStore valide · Arbitre aveugle avec citations verifiees
            </p>
          </div>
        </section>

      {tab === 'demo' && (
        <div>
          <div className="card">
            <h2>Selectionner un dossier de test</h2>
            <div className="controls-row">
              <div className="field">
                <label>Dossier de sinistre</label>
                <select value={selectedCaseId} onChange={(e) => setSelectedCaseId(e.target.value)}>
                  {cases.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.label}
                    </option>
                  ))}
                </select>
              </div>

              <label className="toggle-label" style={{ paddingBottom: 10 }}>
                <input
                  type="checkbox"
                  checked={simulateMissing}
                  onChange={(e) => setSimulateMissing(e.target.checked)}
                />
                Simuler perturbation : devis manquant
              </label>

              <button className="btn btn-primary" onClick={runDemoAnalysis} disabled={demoLoading}>
                {demoLoading ? <Loader2 size={17} className="spin" /> : <FileSearch size={17} />}
                {demoLoading ? 'Analyse en cours...' : 'Analyser le dossier'}
              </button>
            </div>
            {demoError && (
              <div className="alert danger" style={{ marginTop: 12 }}>
                {demoError}
              </div>
            )}
          </div>

          <ResultPanel key={demoResult?.revision} result={demoResult} />
        </div>
      )}

      {tab === 'upload' && (
        <div>
          <form className="card" onSubmit={runCustomUpload}>
            <h2>Tester un nouveau dossier (Gemini Vision + PDF)</h2>
            <div className="form-grid">
              <div className="field">
                <label>ID Dossier</label>
                <input
                  value={customForm.claim_id}
                  onChange={(e) => setCustomForm({ ...customForm, claim_id: e.target.value })}
                />
              </div>
              <div className="field">
                <label>Date de l&apos;incident</label>
                <input
                  type="date"
                  value={customForm.incident_date}
                  onChange={(e) => setCustomForm({ ...customForm, incident_date: e.target.value })}
                />
              </div>
              <div className="field">
                <label>Type de sinistre</label>
                <select
                  value={customForm.incident_type}
                  onChange={(e) => setCustomForm({ ...customForm, incident_type: e.target.value })}
                >
                  <option value="collision">collision</option>
                  <option value="mechanical_failure">mechanical_failure</option>
                </select>
              </div>
              <div className="field">
                <label>Montant estime declare (EUR)</label>
                <input
                  type="number"
                  value={customForm.estimated_amount_eur}
                  onChange={(e) =>
                    setCustomForm({ ...customForm, estimated_amount_eur: Number(e.target.value) })
                  }
                />
              </div>
              <div className="field">
                <label>Garantie police</label>
                <select
                  value={customForm.coverage}
                  onChange={(e) => setCustomForm({ ...customForm, coverage: e.target.value })}
                >
                  <option value="collision_damage">collision_damage</option>
                  <option value="third_party_liability">third_party_liability</option>
                </select>
              </div>
              <div className="field">
                <label>Franchise (EUR)</label>
                <input
                  type="number"
                  value={customForm.deductible_eur}
                  onChange={(e) =>
                    setCustomForm({ ...customForm, deductible_eur: Number(e.target.value) })
                  }
                />
              </div>
            </div>

            <div className="field" style={{ marginBottom: 14 }}>
              <label>Description du sinistre</label>
              <textarea
                rows={2}
                value={customForm.description}
                onChange={(e) => setCustomForm({ ...customForm, description: e.target.value })}
              />
            </div>

            <div className="form-grid">
              <div className="field">
                <label>Photo du vehicule (JPG, PNG, SVG)</label>
                <input
                  type="file"
                  accept=".jpg,.jpeg,.png,.svg,.webp"
                  onChange={(e) => setUploadImage(e.target.files?.[0] || null)}
                />
              </div>
              <div className="field">
                <label>Devis de reparation (PDF ou TXT)</label>
                <input
                  type="file"
                  accept=".pdf,.txt"
                  onChange={(e) => setUploadDoc(e.target.files?.[0] || null)}
                />
              </div>
            </div>

            <button type="submit" className="btn btn-primary" disabled={uploadLoading}>
              {uploadLoading ? <Loader2 size={17} /> : <Upload size={17} />}
              {uploadLoading ? 'Extraction multimodale en cours...' : 'Analyser ce dossier'}
            </button>

            {uploadError && (
              <div className="alert danger" style={{ marginTop: 12 }}>
                {uploadError}
              </div>
            )}
          </form>

          <ResultPanel key={uploadResult?.revision} result={uploadResult} />
        </div>
      )}

      {tab === 'eval' && (
        <div>
          <div className="card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
              <div>
                <h2 style={{ margin: 0 }}>Benchmark &amp; Metriques (RESULTS_EXPECTATIONS.md)</h2>
                <p style={{ margin: '4px 0 0', color: 'var(--muted)', fontSize: '0.9rem' }}>
                  Execute les 4 cas synthetiques obligatoires + 3 perturbations et met a jour results/evaluation-report.md.
                </p>
              </div>
              <button className="btn btn-primary" onClick={runBenchmark} disabled={evalLoading}>
                {evalLoading ? <Loader2 size={17} /> : <BarChart3 size={17} />}
                {evalLoading ? 'Evaluation en cours...' : 'Lancer le benchmark'}
              </button>
            </div>
            {evalError && (
              <div className="alert danger" style={{ marginTop: 12 }}>
                {evalError}
              </div>
            )}
          </div>

          {evalMetrics && (
            <div>
              <div className="kpi-grid">
                <div className="kpi">
                  <div className="kpi-label">Exactitude decisions</div>
                  <div className="kpi-value">
                    {(evalMetrics.decision_and_routing.decision_accuracy * 100).toFixed(1)} %
                  </div>
                </div>
                <div className="kpi">
                  <div className="kpi-label">Citations valides</div>
                  <div className="kpi-value">
                    {(evalMetrics.decision_and_routing.citation_existence_rate * 100).toFixed(1)} %
                  </div>
                </div>
                <div className="kpi">
                  <div className="kpi-label">Latence moy. / p95</div>
                  <div className="kpi-value" style={{ fontSize: '1.05rem' }}>
                    {evalMetrics.operational.mean_latency_ms} / {evalMetrics.operational.p95_latency_ms} ms
                  </div>
                </div>
                <div className="kpi">
                  <div className="kpi-label">Cout estime / dossier</div>
                  <div className="kpi-value" style={{ fontSize: '1.05rem' }}>
                    ${evalMetrics.operational.mean_estimated_cost_usd.toFixed(6)}
                  </div>
                </div>
              </div>

              <div className="card">
                <h3>Detail par cas synthetique</h3>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Claim ID</th>
                        <th>Decision</th>
                        <th>Route</th>
                        <th>Fraude</th>
                        <th>Citations</th>
                        <th>Latence</th>
                      </tr>
                    </thead>
                    <tbody>
                      {evalMetrics.cases.map((c) => (
                        <tr key={c.claim_id}>
                          <td><code>{c.claim_id}</code></td>
                          <td>{c.actual_decision}</td>
                          <td>{c.actual_route}</td>
                          <td>{c.fraud_score} ({c.actual_fraud_risk})</td>
                          <td>{c.actual_citations.join(', ')}</td>
                          <td>{c.latency_ms} ms</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="two-col">
                <div className="card">
                  <h3>Detection de fraude (seuil &ge; 0.60)</h3>
                  <pre className="json-view">{JSON.stringify(evalMetrics.fraud_detection, null, 2)}</pre>
                </div>
                <div className="card">
                  <h3>Tests de robustesse (Perturbations)</h3>
                  <pre className="json-view">{JSON.stringify(evalMetrics.robustness_perturbations, null, 2)}</pre>
                </div>
              </div>
            </div>
          )}
        </div>
      )}
      </main>
    </div>
  );
}
