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
  RefreshCw,
} from 'lucide-react';

function generateClaimId() {
  let suffix = '';
  if (typeof window !== 'undefined' && window.crypto?.getRandomValues) {
    const bytes = new Uint8Array(2);
    window.crypto.getRandomValues(bytes);
    suffix = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('').toUpperCase();
  } else {
    suffix = Math.floor(Math.random() * 0x10000).toString(16).padStart(4, '0').toUpperCase();
  }
  return `CLM-2026-${suffix}`;
}

const I18N = {
  fr: {
    topNotice: 'HackShield Graduate Hackathon 2026 — Prototype VeriClaim (données 100 % synthétiques)',
    apiDocs: 'Documentation API FastAPI',
    subtitle: 'Tri & Arbitrage Auto',
    navDemo: 'Dossiers Démo',
    navUpload: 'Nouveau Dossier',
    navEval: 'Évaluation & Métriques',
    navQueue: 'File de revue',
    localMode: 'MODE LOCAL',
    apiOffline: 'API HORS LIGNE',
    localLabel: 'Local',
    heroTitle: 'VeriClaim — Tri & Arbitrage Traçable des Sinistres Automobiles',
    heroSub: 'Orchestrateur déterministe · Extraction multimodale · EvidenceStore validé · Arbitre aveugle avec citations vérifiées',
    selectTestTitle: 'Sélectionner un dossier de test',
    claimDossier: 'Dossier de sinistre',
    simMissing: 'Simuler perturbation : devis manquant',
    analyzing: 'Analyse en cours...',
    analyzeBtn: 'Analyser le dossier',
    uploadTitle: 'Tester un nouveau dossier (Gemini Vision + PDF)',
    claimId: 'ID Dossier',
    regenId: 'Régénérer ID',
    incidentDate: "Date de l'incident",
    incidentType: 'Type de sinistre',
    declaredAmount: 'Montant estimé déclaré (EUR)',
    coverage: 'Garantie police',
    deductible: 'Franchise (EUR)',
    description: 'Description du sinistre',
    photoLabel: 'Photo du véhicule (JPG, PNG, SVG)',
    docLabel: 'Devis de réparation (PDF ou TXT)',
    extracting: 'Extraction multimodale en cours...',
    analyzeCustomBtn: 'Analyser ce dossier',
    benchTitle: 'Benchmark & Métriques (RESULTS_EXPECTATIONS.md)',
    benchSub: 'Exécute les 4 cas synthétiques obligatoires, 16 cas limites étendus et 4 perturbations (dont injection de prompt PDF), et met à jour results/evaluation-report.md.',
    evaluating: 'Évaluation en cours...',
    runBenchBtn: 'Lancer le benchmark',
    kpiDecisionAcc: 'Exactitude décisions',
    kpiValidCits: 'Citations valides',
    kpiLatency: 'Latence moy. / p95',
    kpiCost: 'Coût estimé / dossier',
    syntheticDetail: 'Détail par cas synthétique',
    fraudDetection: 'Détection de fraude (seuil ≥ 0,60)',
    robustnessTitle: 'Tests de robustesse (Perturbations & Injection)',
    queueTitle: 'File de revue humaine',
    refresh: 'Actualiser',
    loading: 'Chargement...',
    pendingClaim: 'Dossier en attente',
    noPending: 'Aucun dossier en attente.',
    missingFraud: 'N/A (pièce manquante)',
  },
  en: {
    topNotice: 'HackShield Graduate Hackathon 2026 — VeriClaim Prototype (100% synthetic data)',
    apiDocs: 'FastAPI API Docs',
    subtitle: 'Auto Triage & Arbitration',
    navDemo: 'Demo Claims',
    navUpload: 'New Claim',
    navEval: 'Evaluation & Metrics',
    navQueue: 'Review Queue',
    localMode: 'LOCAL MODE',
    apiOffline: 'API OFFLINE',
    localLabel: 'Local',
    heroTitle: 'VeriClaim — Traceable Auto Claims Triage & Arbitration',
    heroSub: 'Deterministic orchestrator · Multimodal extraction · Validated EvidenceStore · Blind arbiter with verified citations',
    selectTestTitle: 'Select a test claim',
    claimDossier: 'Claim dossier',
    simMissing: 'Simulate perturbation: missing estimate',
    analyzing: 'Analyzing...',
    analyzeBtn: 'Analyze claim',
    uploadTitle: 'Test a new claim (Gemini Vision + PDF)',
    claimId: 'Claim ID',
    regenId: 'Regenerate ID',
    incidentDate: 'Incident date',
    incidentType: 'Incident type',
    declaredAmount: 'Declared estimated amount (EUR)',
    coverage: 'Policy coverage',
    deductible: 'Deductible (EUR)',
    description: 'Incident description',
    photoLabel: 'Vehicle photo (JPG, PNG, SVG)',
    docLabel: 'Repair estimate (PDF or TXT)',
    extracting: 'Multimodal extraction running...',
    analyzeCustomBtn: 'Analyze this claim',
    benchTitle: 'Benchmark & Metrics (RESULTS_EXPECTATIONS.md)',
    benchSub: 'Runs the 4 mandatory synthetic cases, 16 extended edge cases, and 4 perturbations (including PDF prompt injection), and updates results/evaluation-report.md.',
    evaluating: 'Evaluating...',
    runBenchBtn: 'Run benchmark',
    kpiDecisionAcc: 'Decision accuracy',
    kpiValidCits: 'Valid citations',
    kpiLatency: 'Mean / p95 latency',
    kpiCost: 'Est. cost / claim',
    syntheticDetail: 'Synthetic cases breakdown',
    fraudDetection: 'Fraud detection (threshold ≥ 0.60)',
    robustnessTitle: 'Robustness tests (Perturbations & Injection)',
    queueTitle: 'Human review queue',
    refresh: 'Refresh',
    loading: 'Loading...',
    pendingClaim: 'Pending claim',
    noPending: 'No pending claims.',
    missingFraud: 'N/A (missing document)',
  },
};

function formatFraudDisplay(score, risk, missingLabel = 'N/A (pièce manquante)') {
  if (risk === 'unknown') {
    return missingLabel;
  }
  const num = typeof score === 'number' ? score.toFixed(2) : score;
  return `${num} (${risk})`;
}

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

function ResultPanel({ result, onReviewSaved, uploadedImagePreview = null }) {
  const [reviewAction, setReviewAction] = useState('Demander des pieces complementaires');
  const [reviewNote, setReviewNote] = useState('');
  const [reviewMsg, setReviewMsg] = useState('');
  const [showJson, setShowJson] = useState(false);
  const [highlightedEvidenceId, setHighlightedEvidenceId] = useState(null);

  if (!result) return null;

  const { decision, evidence_store: store, citations_valid: citsOk, invalid_citations: invalidCits } = result;
  const highlightedEvidence = store.evidences.find((e) => e.evidence_id === highlightedEvidenceId) || null;
  const comparison = result.comparison || null;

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

  function handleCitationClick(e, evidence) {
    e.preventDefault();
    setHighlightedEvidenceId(evidence.evidence_id);
    const row = document.getElementById(`row-${evidence.evidence_id}`);
    if (row) {
      row.scrollIntoView({ behavior: 'smooth', block: 'center' });
      row.focus({ preventScroll: true });
    }
  }

  function citationLink(ref) {
    const evidence = store.evidences.find((e) => e.evidence_id === ref || e.attributes?.clause_id === ref);
    if (!evidence) return <span className="citation-chip" key={ref}>{ref}</span>;
    const isActive = highlightedEvidenceId === evidence.evidence_id;
    const preview = `[${evidence.source_type}] ${evidence.claim}`;
    return (
      <a
        className={`citation-chip ${isActive ? 'active' : ''}`}
        key={ref}
        href={`#row-${evidence.evidence_id}`}
        title={preview}
        onClick={(e) => handleCitationClick(e, evidence)}
      >
        {ref}
      </a>
    );
  }

  const comparisonStatusBadge = (status) => {
    if (status === 'conflict') return <span className="pill danger">Écart</span>;
    if (status === 'missing') return <span className="pill warn">Manquant</span>;
    return <span className="pill ok">Cohérent</span>;
  };

  const formatSideValue = (field, side) => {
    if (!side) return <span style={{ color: 'var(--muted)' }}>—</span>;
    const val = field === 'amount' ? `${side.value} EUR` : String(side.value);
    return (
      <span>
        <strong>{val}</strong>{' '}
        {citationLink(side.evidence_id)}
      </span>
    );
  };

  const previewImages = [];
  if (uploadedImagePreview) {
    previewImages.push({
      src: uploadedImagePreview,
      label: result.inputs?.uploads?.find((u) => u.kind === 'image')?.original_name || 'Photo téléversée',
      meta: comparison?.images?.[0] || null,
    });
  } else if (result.inputs?.case_id && comparison?.images?.length) {
    comparison.images.forEach((img) => {
      previewImages.push({
        src: `/api/case-attachment/${encodeURIComponent(result.inputs.case_id)}/${encodeURIComponent(img.file)}`,
        label: img.file,
        meta: img,
      });
    });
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
                {formatFraudDisplay(decision.fraud_score, decision.fraud_risk)}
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
            <strong>Citations verifiees (100 % presentes dans l&apos;EvidenceStore — cliquez pour inspecter) :</strong>
            <div className="citation-list">
              {decision.citations.map(citationLink)}
            </div>
            {highlightedEvidence && (
              <div className="citation-preview-box">
                <strong><code>{highlightedEvidence.evidence_id}</code></strong>{' '}
                <span className="pill info" style={{ marginRight: 6 }}>{highlightedEvidence.source_type}</span>
                {highlightedEvidence.source_ref && (
                  <span style={{ color: 'var(--muted)', marginRight: 8 }}>({highlightedEvidence.source_ref})</span>
                )}
                <span>{highlightedEvidence.claim}</span>
              </div>
            )}
          </div>
        ) : (
          <div className="alert danger">
            <AlertTriangle size={16} style={{ verticalAlign: 'middle', marginRight: 6 }} />
            <strong>Citations invalides detectees :</strong> {invalidCits.join(', ')}
          </div>
        )}

        {(result.inputs || comparison) && (
          <details open className="comparison-section">
            <summary>Déclaration &amp; pièces reçues — Déclaré vs. Extrait</summary>
            {result.inputs && (
              <p style={{ margin: '10px 0 8px', fontSize: '0.88rem', color: 'var(--muted)' }}>
                <strong>Incident :</strong> {result.inputs.incident?.date} · {result.inputs.incident?.type} · {result.inputs.incident?.description}
                {' · '}
                <strong>Pièces jointes :</strong>{' '}
                {result.inputs.attachments?.length ? result.inputs.attachments.join(', ') : 'Aucune pièce jointe'}
              </p>
            )}
            {comparison?.image_missing && (
              <div className="alert warn" style={{ marginBottom: 10 }}>
                <strong>Image manquante :</strong> aucune photo des dommages n&apos;a été fournie (aucune image par défaut substituée).{' '}
                {comparison.image_missing_ref && citationLink(comparison.image_missing_ref)}
              </div>
            )}
            <div className={previewImages.length > 0 ? 'comparison-grid' : ''}>
              {comparison?.rows?.length > 0 && (
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Champ</th>
                        <th>Déclaré par l&apos;assuré</th>
                        <th>Extrait du PDF / Image</th>
                        <th>Statut</th>
                      </tr>
                    </thead>
                    <tbody>
                      {comparison.rows.map((row) => (
                        <tr key={row.field}>
                          <td><strong>{row.label}</strong></td>
                          <td>{formatSideValue(row.field, row.declared)}</td>
                          <td>
                            {row.extracted?.length ? (
                              <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                                {row.extracted.map((side) => (
                                  <div key={side.evidence_id}>{formatSideValue(row.field, side)}</div>
                                ))}
                              </div>
                            ) : (
                              <span style={{ color: 'var(--muted)' }}>Non extrait / absent</span>
                            )}
                          </td>
                          <td>
                            {comparisonStatusBadge(row.status)}{' '}
                            {row.conflict_ref && citationLink(row.conflict_ref)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {previewImages.length > 0 && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                  {previewImages.map((img, idx) => (
                    <div key={idx} className="image-preview-card">
                      <img src={img.src} alt={img.label} />
                      <div style={{ marginTop: 6, fontSize: '0.8rem', color: 'var(--muted)' }}>
                        <strong>{img.label}</strong>
                        {img.meta && (
                          <div>
                            Zone : {img.meta.zone || '—'} · Gravité : {img.meta.severity || '—'}
                          </div>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </details>
        )}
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
                <tr
                  key={ev.evidence_id}
                  id={`row-${ev.evidence_id}`}
                  tabIndex={-1}
                  className={highlightedEvidenceId === ev.evidence_id ? 'row-highlighted' : ''}
                  onClick={() => setHighlightedEvidenceId(ev.evidence_id)}
                >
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

function ReviewQueue({ t = I18N.fr }) {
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
  return <section><div className="card"><h2>{t.queueTitle}</h2>
    <button className="btn btn-outline" disabled={loading} onClick={refresh}>{t.refresh}</button>
    {error && <p role="alert">{error}</p>}
    {loading ? <p>{t.loading}</p> : cases.length ? <label> {t.pendingClaim} <select value={selected}
      onChange={e => setSelected(e.target.value)}>{cases.map(row => <option key={row.decision.claim_id}>
        {row.decision.claim_id}</option>)}</select></label> : !error && <p>{t.noPending}</p>}
    </div>{result && <ResultPanel key={result.revision || selected} result={result} onReviewSaved={refresh} />}</section>;
}


export default function App() {
  const [tab, setTab] = useState('demo');
  const [lang, setLang] = useState('fr');
  const [health, setHealth] = useState(null);
  const [offline, setOffline] = useState(false);
  const t = I18N[lang];

  // Tab 1 state
  const [cases, setCases] = useState([]);
  const [selectedCaseId, setSelectedCaseId] = useState('CLM-SYN-001');
  const [simulateMissing, setSimulateMissing] = useState(false);
  const [demoLoading, setDemoLoading] = useState(false);
  const [demoResult, setDemoResult] = useState(null);
  const [demoError, setDemoError] = useState('');

  // Tab 2 state
  const [customForm, setCustomForm] = useState(() => ({
    claim_id: generateClaimId(),
    incident_date: '2026-11-17',
    incident_type: 'collision',
    description: 'Choc lateral sur la portiere avant gauche dans un parking.',
    estimated_amount_eur: 1850,
    coverage: 'collision_damage',
    deductible_eur: 300,
  }));
  const [uploadImage, setUploadImage] = useState(null);
  const [uploadDoc, setUploadDoc] = useState(null);
  const [uploadLoading, setUploadLoading] = useState(false);
  const [uploadResult, setUploadResult] = useState(null);
  const [uploadImagePreview, setUploadImagePreview] = useState(null);
  const [uploadError, setUploadError] = useState('');

  useEffect(() => {
    return () => {
      if (uploadImagePreview) URL.revokeObjectURL(uploadImagePreview);
    };
  }, [uploadImagePreview]);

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
      const data = await res.json();
      setUploadResult(data);
      setUploadImagePreview((prev) => {
        if (prev) URL.revokeObjectURL(prev);
        return uploadImage ? URL.createObjectURL(uploadImage) : null;
      });
      setCustomForm((prev) => ({ ...prev, claim_id: generateClaimId() }));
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
        <div className="axa-top-strip-inner">
          <div className="axa-top-left">
            <span>{t.topNotice} ·</span>
            <a href="http://127.0.0.1:8000/docs" target="_blank" rel="noreferrer">
              {t.apiDocs}
            </a>
          </div>

          <div className="axa-top-right">
            {health?.status === 'ok' ? (
              <span className={`pill ${health.has_gemini_key && !offline ? 'ok' : 'warn'}`}>
                {health.has_gemini_key && !offline
                  ? `GEMINI (${health.gemini_model})`
                  : t.localMode}
              </span>
            ) : (
              <span className="pill danger">{t.apiOffline}</span>
            )}

            {health?.has_gemini_key && (
              <label className="toggle-label">
                <input
                  type="checkbox"
                  checked={offline}
                  onChange={(e) => setOffline(e.target.checked)}
                />
                {t.localLabel}
              </label>
            )}

            <span className="axa-nav-divider" />
            <div className="lang-toggle" role="group" aria-label="Language switcher">
              <Globe size={15} />
              <button
                type="button"
                className={`lang-btn ${lang === 'fr' ? 'active' : ''}`}
                onClick={() => setLang('fr')}
              >
                FR
              </button>
              <span aria-hidden="true">|</span>
              <button
                type="button"
                className={`lang-btn ${lang === 'en' ? 'active' : ''}`}
                onClick={() => setLang('en')}
              >
                EN
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* AXA White Navigation Bar */}
      <header className="axa-navbar">
        <div className="axa-navbar-inner">
          <div className="axa-nav-left">
            <div className="axa-logo-wrap" onClick={() => setTab('demo')}>
              <AxaLogo />
              <div className="axa-logo-subtitle">
                <strong>VeriClaim</strong>
                <span>{t.subtitle}</span>
              </div>
            </div>

            <nav className="axa-nav-links" aria-label="Navigation principale">
              <button
                className={`axa-nav-link ${tab === 'demo' ? 'active' : ''}`}
                onClick={() => setTab('demo')}
              >
                {t.navDemo}
              </button>
              <span className="axa-nav-divider" />
              <button
                className={`axa-nav-link ${tab === 'upload' ? 'active' : ''}`}
                onClick={() => setTab('upload')}
              >
                {t.navUpload}
              </button>
              <span className="axa-nav-divider" />
              <button
                className={`axa-nav-link ${tab === 'eval' ? 'active' : ''}`}
                onClick={() => setTab('eval')}
              >
                {t.navEval}
              </button>
              <span className="axa-nav-divider" />
              <button
                className={`axa-nav-link ${tab === 'queue' ? 'active' : ''}`}
                onClick={() => setTab('queue')}
              >
                {t.navQueue}
              </button>
            </nav>
          </div>
        </div>
      </header>

      <main className="app-shell">
        {tab === 'queue' && <ReviewQueue t={t} />}
        <section className="hero-banner">
          <div>
            <h1>{t.heroTitle}</h1>
            <p>{t.heroSub}</p>
          </div>
        </section>

      {tab === 'demo' && (
        <div>
          <div className="card">
            <h2>{t.selectTestTitle}</h2>
            <div className="controls-row">
              <div className="field">
                <label>{t.claimDossier}</label>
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
                {t.simMissing}
              </label>

              <button className="btn btn-primary" onClick={runDemoAnalysis} disabled={demoLoading}>
                {demoLoading ? <Loader2 size={17} className="spin" /> : <FileSearch size={17} />}
                {demoLoading ? t.analyzing : t.analyzeBtn}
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
            <h2>{t.uploadTitle}</h2>
            <div className="form-grid">
              <div className="field">
                <label>{t.claimId}</label>
                <div className="input-with-action">
                  <input
                    value={customForm.claim_id}
                    onChange={(e) => setCustomForm({ ...customForm, claim_id: e.target.value })}
                  />
                  <button
                    type="button"
                    className="btn btn-outline"
                    title={t.regenId}
                    onClick={() => setCustomForm((prev) => ({ ...prev, claim_id: generateClaimId() }))}
                  >
                    <RefreshCw size={14} /> {t.regenId}
                  </button>
                </div>
              </div>
              <div className="field">
                <label>{t.incidentDate}</label>
                <input
                  type="date"
                  value={customForm.incident_date}
                  onChange={(e) => setCustomForm({ ...customForm, incident_date: e.target.value })}
                />
              </div>
              <div className="field">
                <label>{t.incidentType}</label>
                <select
                  value={customForm.incident_type}
                  onChange={(e) => setCustomForm({ ...customForm, incident_type: e.target.value })}
                >
                  <option value="collision">collision</option>
                  <option value="mechanical_failure">mechanical_failure</option>
                </select>
              </div>
              <div className="field">
                <label>{t.declaredAmount}</label>
                <input
                  type="number"
                  value={customForm.estimated_amount_eur}
                  onChange={(e) =>
                    setCustomForm({ ...customForm, estimated_amount_eur: Number(e.target.value) })
                  }
                />
              </div>
              <div className="field">
                <label>{t.coverage}</label>
                <select
                  value={customForm.coverage}
                  onChange={(e) => setCustomForm({ ...customForm, coverage: e.target.value })}
                >
                  <option value="collision_damage">collision_damage</option>
                  <option value="third_party_liability">third_party_liability</option>
                </select>
              </div>
              <div className="field">
                <label>{t.deductible}</label>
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
              <label>{t.description}</label>
              <textarea
                rows={2}
                value={customForm.description}
                onChange={(e) => setCustomForm({ ...customForm, description: e.target.value })}
              />
            </div>

            <div className="form-grid">
              <div className="field">
                <label>{t.photoLabel}</label>
                <input
                  type="file"
                  accept=".jpg,.jpeg,.png,.svg,.webp"
                  onChange={(e) => setUploadImage(e.target.files?.[0] || null)}
                />
              </div>
              <div className="field">
                <label>{t.docLabel}</label>
                <input
                  type="file"
                  accept=".pdf,.txt"
                  onChange={(e) => setUploadDoc(e.target.files?.[0] || null)}
                />
              </div>
            </div>

            <button type="submit" className="btn btn-primary" disabled={uploadLoading}>
              {uploadLoading ? <Loader2 size={17} /> : <Upload size={17} />}
              {uploadLoading ? t.extracting : t.analyzeCustomBtn}
            </button>

            {uploadError && (
              <div className="alert danger" style={{ marginTop: 12 }}>
                {uploadError}
              </div>
            )}
          </form>

          <ResultPanel
            key={uploadResult?.revision}
            result={uploadResult}
            uploadedImagePreview={uploadImagePreview}
          />
        </div>
      )}

      {tab === 'eval' && (
        <div>
          <div className="card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
              <div>
                <h2 style={{ margin: 0 }}>{t.benchTitle}</h2>
                <p style={{ margin: '4px 0 0', color: 'var(--muted)', fontSize: '0.9rem' }}>
                  {t.benchSub}
                </p>
              </div>
              <button className="btn btn-primary" onClick={runBenchmark} disabled={evalLoading}>
                {evalLoading ? <Loader2 size={17} /> : <BarChart3 size={17} />}
                {evalLoading ? t.evaluating : t.runBenchBtn}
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
                  <div className="kpi-label">{t.kpiDecisionAcc}</div>
                  <div className="kpi-value">
                    {(evalMetrics.decision_and_routing.decision_accuracy * 100).toFixed(1)} %
                  </div>
                </div>
                <div className="kpi">
                  <div className="kpi-label">{t.kpiValidCits}</div>
                  <div className="kpi-value">
                    {(evalMetrics.decision_and_routing.citation_existence_rate * 100).toFixed(1)} %
                  </div>
                </div>
                <div className="kpi">
                  <div className="kpi-label">{t.kpiLatency}</div>
                  <div className="kpi-value" style={{ fontSize: '1.05rem' }}>
                    {evalMetrics.operational.mean_latency_ms} / {evalMetrics.operational.p95_latency_ms} ms
                  </div>
                </div>
                <div className="kpi">
                  <div className="kpi-label">{t.kpiCost}</div>
                  <div className="kpi-value" style={{ fontSize: '1.05rem' }}>
                    ${evalMetrics.operational.mean_estimated_cost_usd.toFixed(6)}
                  </div>
                </div>
              </div>

              <div className="card">
                <h3>{t.syntheticDetail}</h3>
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
                          <td>{formatFraudDisplay(c.fraud_score, c.actual_fraud_risk, t.missingFraud)}</td>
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
                  <h3>{t.fraudDetection}</h3>
                  <pre className="json-view">{JSON.stringify(evalMetrics.fraud_detection, null, 2)}</pre>
                </div>
                <div className="card">
                  <h3>{t.robustnessTitle}</h3>
                  <div className="robustness-list">
                    {[
                      ['missing_file_routes_to_human', 'Fichier manquant → revue humaine'],
                      ['hallucinated_citation_rejected', 'Citation inventée rejetée'],
                      ['invalid_input_handled', 'Dossier entrant invalide géré'],
                      ['prompt_injection_blocked', 'Injection de prompt PDF bloquée (prompt_injection_blocked)'],
                    ].map(([key, label]) => {
                      const passed = Boolean(evalMetrics.robustness_perturbations?.[key]);
                      return (
                        <div key={key} className="robustness-item">
                          <span>{label}</span>
                          <span className={`pill ${passed ? 'ok' : 'danger'}`}>
                            {passed ? 'PASS' : 'FAIL'}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              </div>

              {evalMetrics.edge_cases?.cases?.length > 0 && (
                <div className="card">
                  <h3>
                    Cas limites étendus ({evalMetrics.edge_cases.dataset_size} dossiers — analyse d&apos;erreurs &amp; faux positifs)
                  </h3>
                  <p style={{ marginTop: 0, color: 'var(--muted)', fontSize: '0.88rem' }}>
                    Exactitude décision :{' '}
                    <strong>{(evalMetrics.edge_cases.summary.decision_accuracy * 100).toFixed(1)} %</strong> ·
                    Citations valides :{' '}
                    <strong>{(evalMetrics.edge_cases.summary.citation_validity_rate * 100).toFixed(1)} %</strong> ·
                    Erreurs / cas limites : <strong>{evalMetrics.edge_cases.summary.errors_count}</strong> ·
                    Faux drapeaux fraude : <strong>{evalMetrics.edge_cases.summary.false_positive_flags}</strong>
                  </p>
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>Case</th>
                          <th>Catégorie</th>
                          <th>Attendu</th>
                          <th>Observé</th>
                          <th>Statut</th>
                        </tr>
                      </thead>
                      <tbody>
                        {evalMetrics.edge_cases.cases.map((row) => {
                          const ok = row.decision_ok && row.route_ok;
                          const badgeClass = ok ? 'ok' : row.false_positive_flag ? 'warn' : 'danger';
                          const badgeLabel = ok ? 'OK' : row.false_positive_flag ? 'FALSE FLAG' : 'MISS';
                          return (
                            <tr key={row.claim_id} title={row.rationale}>
                              <td><code>{row.claim_id}</code></td>
                              <td>{row.category}</td>
                              <td>{row.expected_decision} / {row.expected_route}</td>
                              <td>
                                {row.actual_decision} / {row.actual_route} ({formatFraudDisplay(row.fraud_score, row.actual_fraud_risk)})
                              </td>
                              <td><span className={`pill ${badgeClass}`}>{badgeLabel}</span></td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}
      </main>
    </div>
  );
}
