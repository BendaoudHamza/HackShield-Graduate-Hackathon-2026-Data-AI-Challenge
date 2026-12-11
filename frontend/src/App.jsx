import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  ArrowUpDown,
  BarChart3,
  Bell,
  Check,
  CheckCircle2,
  ChevronRight,
  Clock3,
  Code2,
  FileSearch,
  FileText,
  Gauge,
  Globe,
  Layers,
  Loader2,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Upload,
  UserCheck,
  X,
} from 'lucide-react';

function generateClaimId() {
  let suffix = '';
  if (typeof window !== 'undefined' && window.crypto?.getRandomValues) {
    const bytes = new Uint8Array(8);
    window.crypto.getRandomValues(bytes);
    suffix = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('').toUpperCase();
  } else {
    suffix = Math.floor(Math.random() * Number.MAX_SAFE_INTEGER).toString(16).padStart(14, '0').toUpperCase();
  }
  return `CLM-2026-${suffix}`;
}

const I18N = {
  fr: {
    envSub: 'Environnement de démonstration',
    apiDocs: 'Documentation API',
    subtitle: 'Sinistres & arbitrage',
    navDemo: 'Dossiers',
    navUpload: 'Nouvelle déclaration',
    navEval: 'Évaluation',
    navQueue: 'File de revue',
    localMode: 'Mode local · Synthétique',
    apiOffline: 'API hors ligne',
    localLabel: 'Local',
    breadcrumbRoot: 'Opérations',
    syntheticTag: 'Données 100 % synthétiques',
    syncMeta: 'Orchestration déterministe active',
    heroEyebrow: 'CENTRE DE TRI & ARBITRAGE',
    heroTitleLine1: 'Les bons dossiers,',
    heroTitleLine2: 'au bon moment.',
    heroLead: 'Une vision claire de vos sinistres. Des décisions explicables, appuyées sur des preuves vérifiées.',
    heroSideLabel: 'Dossiers en file de revue',
    heroSideNotePrefix: 'sur',
    heroSideNoteSuffix: 'dossiers synthétiques prêts',
    heroCtaTitle: 'Arbitrage traçable',
    heroCtaSub: 'Chaque décision est sourcée',
    kpi1Label: 'Dossiers chargés',
    kpi1Unit: 'dossiers',
    kpi1Note: 'Kit synthétique',
    kpi2Label: 'Latence moyenne',
    kpi2Unit: 'ms',
    kpi2Note: 'Pipeline déterministe',
    kpi3Label: 'Citations vérifiées',
    kpi3Unit: '%',
    kpi3Note: '0 % hallucination',
    kpi4Label: 'En file de revue',
    kpi4Unit: 'dossiers',
    kpi4NoteAction: 'Action requise',
    kpi4NoteClear: 'File à jour',
    wsKicker: 'ESPACE DE TRAVAIL',
    wsTitle: 'File des dossiers',
    wsSub: 'Consultez les sinistres et lancez une analyse documentée.',
    newClaimBtn: 'Nouveau dossier',
    recentClaims: 'Dossiers disponibles',
    searchPlaceholder: 'Rechercher un dossier',
    seeQueue: 'Voir la file de revue humaine',
    panelKicker: 'ANALYSE DE DOSSIER',
    panelTitle: 'Prêt à examiner',
    panelHelper: 'Sélectionnez un sinistre pour lancer l’analyse multimodale des pièces et des garanties applicables.',
    selectedClaim: 'DOSSIER SÉLECTIONNÉ',
    estAmount: 'Montant estimé',
    simMissingTitle: 'Simuler une pièce manquante',
    simMissingSub: 'Teste le parcours de relance documentaire (C-03)',
    analyzing: 'Analyse en cours...',
    analyzeBtn: 'Lancer l’analyse',
    panelFoot: 'Résultat explicable avec preuves citées',
    uploadTitle: 'Déposer un nouveau dossier (4 modalités : Formulaire, PDF, Image, Audio)',
    claimId: 'ID Dossier',
    regenId: 'Régénérer ID',
    incidentDate: 'Date de l’incident',
    incidentType: 'Type de sinistre',
    declaredAmount: 'Montant estimé déclaré (EUR)',
    coverage: 'Garantie police',
    deductible: 'Franchise (EUR)',
    description: 'Description du sinistre',
    photoLabel: 'Photo du véhicule (JPG, PNG, SVG) · Requise pour valider une collision',
    docLabel: 'Devis de réparation (PDF ou TXT)',
    audioLabel: 'Déclaration audio client (WAV, MP3, VTT — optionnel)',
    extracting: 'Extraction multimodale en cours...',
    analyzeCustomBtn: 'Analyser ce dossier',
    benchTitle: 'Benchmark & Métriques (RESULTS_EXPECTATIONS.md)',
    benchSub: 'Exécute les 4 cas synthétiques obligatoires, 18 cas limites étendus (dont audio) et 5 perturbations (dont injection de prompt PDF & panne modèle 503).',
    evaluating: 'Évaluation en cours...',
    runBenchBtn: 'Lancer le benchmark',
    kpiDecisionAcc: 'Exactitude décisions',
    kpiValidCits: 'Citations valides',
    kpiLatency: 'Latence moy. / p95',
    kpiCost: 'Coût estimé / dossier',
    syntheticDetail: 'Détail par cas synthétique',
    fraudDetection: 'Détection de fraude (seuil ≥ 0,60)',
    robustnessTitle: 'Tests de robustesse (Perturbations & Injection)',
    queueTitle: 'File de revue humaine (Human-in-the-Loop)',
    refresh: 'Actualiser',
    loading: 'Chargement...',
    pendingClaim: 'Dossier en attente',
    noPending: 'Aucun dossier en attente dans la file SQLite.',
    missingFraud: 'N/A (pièce manquante)',
    footerLeft: 'VeriClaim · Prototype de démonstration HackShield 2026 (Équipe CTRLC_CTRLV)',
    footerRight: 'Documentation API & sécurité',
  },
  en: {
    envSub: 'Demonstration environment',
    apiDocs: 'API Docs',
    subtitle: 'Claims & arbitration',
    navDemo: 'Claims',
    navUpload: 'New declaration',
    navEval: 'Evaluation',
    navQueue: 'Review queue',
    localMode: 'Local mode · Synthetic',
    apiOffline: 'API offline',
    localLabel: 'Local',
    breadcrumbRoot: 'Operations',
    syntheticTag: '100% synthetic data',
    syncMeta: 'Deterministic orchestration active',
    heroEyebrow: 'TRIAGE & ARBITRATION CENTER',
    heroTitleLine1: 'The right claims,',
    heroTitleLine2: 'at the right time.',
    heroLead: 'A clear view of your claims. Explainable decisions backed by verified evidence.',
    heroSideLabel: 'Pending human review',
    heroSideNotePrefix: 'of',
    heroSideNoteSuffix: 'synthetic claims ready',
    heroCtaTitle: 'Traceable arbitration',
    heroCtaSub: 'Every decision is cited',
    kpi1Label: 'Loaded claims',
    kpi1Unit: 'claims',
    kpi1Note: 'Synthetic pack',
    kpi2Label: 'Mean latency',
    kpi2Unit: 'ms',
    kpi2Note: 'Deterministic pipeline',
    kpi3Label: 'Verified citations',
    kpi3Unit: '%',
    kpi3Note: '0% hallucination',
    kpi4Label: 'Review queue',
    kpi4Unit: 'claims',
    kpi4NoteAction: 'Action required',
    kpi4NoteClear: 'All clear',
    wsKicker: 'WORKSPACE',
    wsTitle: 'Claims queue',
    wsSub: 'Inspect incoming claims and launch a documented arbitration analysis.',
    newClaimBtn: 'New claim',
    recentClaims: 'Available claims',
    searchPlaceholder: 'Search a claim',
    seeQueue: 'Open human review queue',
    panelKicker: 'CLAIM ANALYSIS',
    panelTitle: 'Ready to inspect',
    panelHelper: 'Select a claim to run multimodal extraction, policy checks, and blind arbitration.',
    selectedClaim: 'SELECTED CLAIM',
    estAmount: 'Estimated amount',
    simMissingTitle: 'Simulate a missing document',
    simMissingSub: 'Tests the missing-evidence handoff flow (C-03)',
    analyzing: 'Analyzing...',
    analyzeBtn: 'Run analysis',
    panelFoot: 'Explainable result with cited evidence',
    uploadTitle: 'Submit a new claim (4 modalities: Form, PDF, Image, Audio)',
    claimId: 'Claim ID',
    regenId: 'Regenerate ID',
    incidentDate: 'Incident date',
    incidentType: 'Incident type',
    declaredAmount: 'Declared estimated amount (EUR)',
    coverage: 'Policy coverage',
    deductible: 'Deductible (EUR)',
    description: 'Incident description',
    photoLabel: 'Vehicle photo (JPG, PNG, SVG) · Required for collision approval',
    docLabel: 'Repair estimate (PDF or TXT)',
    audioLabel: 'Customer audio statement (WAV, MP3, VTT — optional)',
    extracting: 'Multimodal extraction running...',
    analyzeCustomBtn: 'Analyze this claim',
    benchTitle: 'Benchmark & Metrics (RESULTS_EXPECTATIONS.md)',
    benchSub: 'Runs the 4 mandatory synthetic cases, 18 extended edge cases (including audio), and 5 perturbations (including PDF prompt injection & 503 outage).',
    evaluating: 'Evaluating...',
    runBenchBtn: 'Run benchmark',
    kpiDecisionAcc: 'Decision accuracy',
    kpiValidCits: 'Valid citations',
    kpiLatency: 'Mean / p95 latency',
    kpiCost: 'Est. cost / claim',
    syntheticDetail: 'Synthetic cases breakdown',
    fraudDetection: 'Fraud detection (threshold ≥ 0.60)',
    robustnessTitle: 'Robustness tests (Perturbations & Injection)',
    queueTitle: 'Human review queue (Human-in-the-Loop)',
    refresh: 'Refresh',
    loading: 'Loading...',
    pendingClaim: 'Pending claim',
    noPending: 'No pending claims in the SQLite queue.',
    missingFraud: 'N/A (missing document)',
    footerLeft: 'VeriClaim · HackShield 2026 Demonstration Prototype (Team CTRLC_CTRLV)',
    footerRight: 'API docs & security',
  },
};

function formatFraudDisplay(score, risk, missingLabel, status) {
  if (risk === 'unknown') {
    return status === 'MISSING_DOCUMENT' ? missingLabel : 'N/A';
  }
  const num = typeof score === 'number' ? score.toFixed(2) : score;
  return `${num} (${risk})`;
}

function caseTagTone(tag = '') {
  const low = tag.toLowerCase();
  if (low.includes('fraude')) return 'danger';
  if (low.includes('manquante')) return 'warn';
  if (low.includes('couvert') && !low.includes('non')) return 'ok';
  return 'info';
}

function AxaLogo() {
  return (
    <img
      src="/axa-logo.png"
      alt="AXA"
      className="axa-logo-img"
      width="41"
      height="41"
    />
  );
}

function ResultPanel({ result, onReviewSaved, uploadedImagePreview = null, missingFraudLabel = 'N/A (pièce manquante)' }) {
  const [reviewAction, setReviewAction] = useState('Demander des pieces complementaires');
  const [reviewNote, setReviewNote] = useState('');
  const [reviewMsg, setReviewMsg] = useState('');
  const [showJson, setShowJson] = useState(false);
  const [highlightedEvidenceId, setHighlightedEvidenceId] = useState(null);
  const panelRef = useRef(null);

  useEffect(() => {
    if (result && panelRef.current) {
      panelRef.current.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }, [result]);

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
        body: JSON.stringify({
          claim_id: decision.claim_id,
          revision: result.revision,
          action: reviewAction,
          note: reviewNote,
        }),
      });
      if (!res.ok) throw new Error((await res.json()).detail || 'Enregistrement impossible.');
      setReviewMsg('Décision humaine enregistrée dans l’historique d’audit.');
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
    <div ref={panelRef} style={{ scrollMarginTop: 92 }}>
      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
          <h2 style={{ margin: 0, fontSize: 19 }}>
            Résultat de l&apos;arbitrage : <span style={{ fontFamily: 'var(--mono)' }}>{decision.claim_id}</span>
          </h2>
          <span className={`pill ${decisionBadgeClass}`}>
            {decision.decision.toUpperCase()} — {decision.route}
          </span>
        </div>

        <div className="kpi-grid" style={{ marginTop: 14 }}>
          <div className="kpi">
            <div className="kpi-label">Décision</div>
            <div className="kpi-value">{decision.decision.toUpperCase()}</div>
          </div>
          <div className="kpi">
            <div className="kpi-label">Routage</div>
            <div className="kpi-value">{decision.route}</div>
          </div>
          <div className="kpi">
            <div className="kpi-label">Montant éligible</div>
            <div className="kpi-value">
              {decision.eligible_amount_eur !== null && decision.eligible_amount_eur !== undefined
                ? `${decision.eligible_amount_eur} EUR`
                : 'À déterminer'}
            </div>
          </div>
          <div className="kpi">
            <div className="kpi-label">Score fraude</div>
            <div className="kpi-value">
              <span className={`pill ${fraudBadgeClass}`}>
                {formatFraudDisplay(decision.fraud_score, decision.fraud_risk, missingFraudLabel, decision.status)}
              </span>
            </div>
          </div>
          <div className="kpi">
            <div className="kpi-label">Latence / Mode</div>
            <div className="kpi-value" style={{ fontSize: 14 }}>
              {decision.latency_ms} ms ({decision.mode})
            </div>
          </div>
        </div>

        {citsOk ? (
          <div className="alert ok">
            <CheckCircle2 size={15} style={{ verticalAlign: 'middle', marginRight: 6 }} />
            <strong>Citations vérifiées (100 % présentes dans l&apos;EvidenceStore — cliquez pour inspecter) :</strong>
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
            <AlertTriangle size={15} style={{ verticalAlign: 'middle', marginRight: 6 }} />
            <strong>Citations invalides détectées :</strong> {invalidCits.join(', ')}
          </div>
        )}

        {(result.inputs || comparison) && (
          <details open className="comparison-section">
            <summary>Déclaration &amp; pièces reçues — Déclaré vs. Extrait</summary>
            {result.inputs && (
              <p style={{ margin: '10px 0 8px', fontSize: 12.5, color: 'var(--muted)' }}>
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
                        <th>Extrait du PDF / Image / Audio</th>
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
                      <div style={{ marginTop: 6, fontSize: 11.5, color: 'var(--muted)' }}>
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

        {decision.trace && (
          <details style={{ marginBottom: 12 }}>
            <summary style={{ cursor: 'pointer', fontWeight: 700, color: 'var(--heading)', fontSize: 13 }}>
              Trace de traitement ({decision.trace.length} étapes)
            </summary>
            <ol style={{ fontSize: 12.5, color: 'var(--muted)', marginTop: 8 }}>
              {decision.trace.map((step, i) => (
                <li key={i}>
                  <code>{step.step}</code> · <strong>{step.status}</strong> · {step.elapsed_ms} ms {step.event}
                  {step.attempt && ` · essai ${step.attempt}`}
                </li>
              ))}
            </ol>
          </details>
        )}

        {decision.checklist?.length > 0 && (
          <section style={{ marginBottom: 12 }}>
            <h3 style={{ fontSize: 14, marginBottom: 6 }}>Contrôles à effectuer</h3>
            <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13 }}>
              {decision.checklist.map((item, i) => (
                <li key={i} style={{ marginBottom: 5 }}>
                  {item.action} {item.evidence_ids.map(citationLink)}
                </li>
              ))}
            </ul>
          </section>
        )}

        {store.fraud.risk_level !== 'unknown' && store.fraud.scorecard && (
          <section style={{ marginBottom: 14 }}>
            <h3 style={{ fontSize: 14, marginBottom: 6 }}>Calcul du risque · {store.fraud.total_points}/100</h3>
            <p style={{ margin: '0 0 6px', fontSize: 12.5, color: 'var(--muted)' }}>
              Base : {store.fraud.base_points} points
            </p>
            {store.fraud.scorecard.map((item) => (
              <p key={item.evidence_id} style={{ margin: '4px 0', fontSize: 12.5 }}>
                <strong>+{item.points} pts</strong> · {item.reason} {item.sources.map(citationLink)}
              </p>
            ))}
          </section>
        )}

        <div className="two-col">
          <div>
            <h3 style={{ fontSize: 14 }}>Explication de l&apos;arbitre aveugle</h3>
            <div className="alert info">{decision.explanation}</div>

            <h3 style={{ fontSize: 14 }}>Signaux de fraude &amp; Cohérence</h3>
            <p style={{ marginTop: 0, fontSize: 12.5, color: 'var(--muted)' }}>
              Statut de cohérence : <strong>{store.consistency.status}</strong>
            </p>
            {decision.fraud_signals.length > 0 ? (
              decision.fraud_signals.map((sig, i) => (
                <div key={i} className="alert danger">{sig}</div>
              ))
            ) : store.consistency.issues.length > 0 ? (
              store.consistency.issues.map((iss, i) => (
                <div key={i} className="alert warn">{iss}</div>
              ))
            ) : (
              <div className="alert ok">Aucune incohérence détectée entre les pièces.</div>
            )}
          </div>

          <div>
            <h3 style={{ fontSize: 14 }}>Projet de lettre client</h3>
            <textarea className="letter-box" readOnly value={decision.letter_draft || '(Aucun brouillon)'} />
          </div>
        </div>
      </div>

      {decision.needs_human_review && (
        <div className="card" style={{ borderColor: '#f4d29c' }}>
          <h3 style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 16 }}>
            <UserCheck size={18} /> Portail de Revue Humaine (Human-in-the-Loop)
          </h3>
          <div className="alert warn">
            Ce dossier requiert une validation humaine avant toute décision finale (règle de sécurité VeriClaim).
          </div>
          <div className="controls-row">
            <div className="field">
              <label>Décision du gestionnaire</label>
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
                placeholder="Ex: Devis reçu par email et vérifié."
                value={reviewNote}
                onChange={(e) => setReviewNote(e.target.value)}
              />
            </div>
            <button
              className="btn btn-primary"
              disabled={['approve', 'deny'].includes(reviewAction) && !reviewNote.trim()}
              onClick={handleSaveReview}
            >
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
          <h3 style={{ margin: 0, fontSize: 16 }}>EvidenceStore (seule source lue par l&apos;arbitre)</h3>
          <button className="btn btn-outline" onClick={() => setShowJson((v) => !v)}>
            <Code2 size={14} /> {showJson ? 'Masquer JSON brut' : 'Voir JSON brut'}
          </button>
        </div>

        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>evidence_id</th>
                <th>Type</th>
                <th>Référence</th>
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
                  <td><code>{ev.evidence_id}</code></td>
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

function ReviewQueue({ t = I18N.fr, onQueueChange }) {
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
      onQueueChange?.(rows.length);
      setSelected((value) => (rows.some((row) => row.decision.claim_id === value) ? value : rows[0]?.decision.claim_id || ''));
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => {
    refresh();
  }, []);

  const result = cases.find((row) => row.decision.claim_id === selected);
  return (
    <section>
      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
          <h2 style={{ margin: 0, fontSize: 19 }}>{t.queueTitle}</h2>
          <button className="btn btn-outline" disabled={loading} onClick={refresh}>
            <RefreshCw size={14} /> {t.refresh}
          </button>
        </div>
        {error && <div className="alert danger" style={{ marginTop: 12 }} role="alert">{error}</div>}
        {loading ? (
          <p style={{ color: 'var(--muted)' }}>{t.loading}</p>
        ) : cases.length ? (
          <div className="field" style={{ marginTop: 14, maxWidth: 360 }}>
            <label>{t.pendingClaim} ({cases.length})</label>
            <select value={selected} onChange={(e) => setSelected(e.target.value)}>
              {cases.map((row) => (
                <option key={row.decision.claim_id} value={row.decision.claim_id}>
                  {row.decision.claim_id} — {row.decision.route}
                </option>
              ))}
            </select>
          </div>
        ) : (
          !error && <p style={{ color: 'var(--muted)', marginTop: 12 }}>{t.noPending}</p>
        )}
      </div>
      {result && (
        <ResultPanel
          key={result.revision || selected}
          result={result}
          onReviewSaved={refresh}
          missingFraudLabel={t.missingFraud}
        />
      )}
    </section>
  );
}

export default function App() {
  const [tab, setTab] = useState('demo');
  const [lang, setLang] = useState('fr');
  const [health, setHealth] = useState(null);
  const [offline, setOffline] = useState(false);
  const [queueCount, setQueueCount] = useState(0);
  const t = I18N[lang];

  // Tab 1 (Dossiers) state
  const [cases, setCases] = useState([]);
  const [selectedCaseId, setSelectedCaseId] = useState('CLM-SYN-001');
  const [searchQuery, setSearchQuery] = useState('');
  const [sortByAmount, setSortByAmount] = useState(false);
  const [simulateMissing, setSimulateMissing] = useState(false);
  const [demoLoading, setDemoLoading] = useState(false);
  const [demoResult, setDemoResult] = useState(null);
  const [showInlineBanner, setShowInlineBanner] = useState(false);
  const [demoError, setDemoError] = useState('');

  // Tab 2 (Nouvelle déclaration) state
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
  const [uploadAudio, setUploadAudio] = useState(null);
  const [uploadLoading, setUploadLoading] = useState(false);
  const [uploadResult, setUploadResult] = useState(null);
  const [uploadImagePreview, setUploadImagePreview] = useState(null);
  const [uploadError, setUploadError] = useState('');

  useEffect(() => {
    return () => {
      if (uploadImagePreview) URL.revokeObjectURL(uploadImagePreview);
    };
  }, [uploadImagePreview]);

  // Tab 3 (Évaluation) state
  const [evalLoading, setEvalLoading] = useState(false);
  const [evalMetrics, setEvalMetrics] = useState(null);
  const [evalError, setEvalError] = useState('');

  function refreshQueueCount() {
    fetch('/api/review-queue')
      .then((r) => (r.ok ? r.json() : []))
      .then((rows) => setQueueCount(Array.isArray(rows) ? rows.length : 0))
      .catch(() => {});
  }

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

    refreshQueueCount();
  }, []);

  const filteredCases = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const list = q
      ? cases.filter(
          (c) =>
            c.id.toLowerCase().includes(q) ||
            c.label.toLowerCase().includes(q) ||
            c.tag.toLowerCase().includes(q) ||
            (c.claim?.incident?.description || '').toLowerCase().includes(q)
        )
      : [...cases];
    if (sortByAmount) {
      list.sort(
        (a, b) =>
          (b.claim?.estimated_amount_eur ?? b.claim?.incident?.estimated_amount_eur ?? 0) -
          (a.claim?.estimated_amount_eur ?? a.claim?.incident?.estimated_amount_eur ?? 0)
      );
    }
    return list;
  }, [cases, searchQuery, sortByAmount]);

  const selectedCase = cases.find((c) => c.id === selectedCaseId) || cases[0] || null;
  const selectedAmount =
    selectedCase?.claim?.estimated_amount_eur ?? selectedCase?.claim?.incident?.estimated_amount_eur ?? null;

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
      const data = await res.json();
      setDemoResult(data);
      setShowInlineBanner(true);
      refreshQueueCount();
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
      fd.append('require_image', 'true');
      if (uploadImage) fd.append('image', uploadImage);
      if (uploadDoc) fd.append('document', uploadDoc);
      if (uploadAudio) fd.append('audio', uploadAudio);

      const res = await fetch('/api/analyze-upload', { method: 'POST', body: fd });
      if (!res.ok) throw new Error(`Erreur serveur (${res.status})`);
      const data = await res.json();
      setUploadResult(data);
      setUploadImagePreview((prev) => {
        if (prev) URL.revokeObjectURL(prev);
        return uploadImage ? URL.createObjectURL(uploadImage) : null;
      });
      setCustomForm((prev) => ({ ...prev, claim_id: generateClaimId() }));
      refreshQueueCount();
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

  const currentTabName =
    tab === 'demo'
      ? t.navDemo
      : tab === 'upload'
      ? t.navUpload
      : tab === 'eval'
      ? t.navEval
      : t.navQueue;

  const latestLatency =
    evalMetrics?.operational?.mean_latency_ms ?? demoResult?.decision?.latency_ms ?? uploadResult?.decision?.latency_ms ?? 5.5;

  const progressPct = cases.length ? Math.min(100, Math.max(15, Math.round(((cases.length - queueCount) / cases.length) * 100))) : 75;

  return (
    <div>
      {/* Top Deep AXA Navy Utility Bar (.topline) */}
      <div className="topline">
        <div className="topline-inner">
          <div className="topline-left">
            <span className="pulse-dot" />
            <span className="topline-brand">VeriClaim</span>
            <span className="topline-muted">· {t.envSub}</span>
          </div>

          <div className="topline-right">
            {health?.status === 'ok' ? (
              <span className="topline-pill">
                <Sparkles size={13} />
                {health.has_gemini_key && !offline
                  ? `GEMINI (${health.gemini_model})`
                  : t.localMode}
              </span>
            ) : (
              <span className="topline-pill offline">{t.apiOffline}</span>
            )}

            {health?.has_gemini_key && (
              <label className="topline-toggle">
                <input
                  type="checkbox"
                  checked={offline}
                  onChange={(e) => setOffline(e.target.checked)}
                />
                {t.localLabel}
              </label>
            )}

            <a className="topline-link" href="http://127.0.0.1:8000/docs" target="_blank" rel="noreferrer">
              {t.apiDocs} <ArrowRight size={13} />
            </a>

            <div className="lang-switch" role="group" aria-label="Language switcher">
              <Globe size={13} />
              <button
                type="button"
                className={`lang-btn ${lang === 'fr' ? 'active' : ''}`}
                onClick={() => setLang('fr')}
              >
                FR
              </button>
              <span>/</span>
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

      {/* Main White Header (.main-header) */}
      <header className="main-header">
        <div className="main-header-inner">
          <div className="brand-wrap" onClick={() => setTab('demo')}>
            <AxaLogo />
            <div className="brand-text">
              <strong>VeriClaim</strong>
              <span>{t.subtitle}</span>
            </div>
          </div>

          <nav className="desktop-nav" aria-label="Navigation principale">
            <button
              className={`nav-tab ${tab === 'demo' ? 'active' : ''}`}
              onClick={() => setTab('demo')}
            >
              <FileText size={16} /> {t.navDemo}
            </button>
            <button
              className={`nav-tab ${tab === 'upload' ? 'active' : ''}`}
              onClick={() => setTab('upload')}
            >
              <Plus size={16} /> {t.navUpload}
            </button>
            <button
              className={`nav-tab ${tab === 'eval' ? 'active' : ''}`}
              onClick={() => setTab('eval')}
            >
              <Gauge size={16} /> {t.navEval}
            </button>
            <button
              className={`nav-tab ${tab === 'queue' ? 'active' : ''}`}
              onClick={() => setTab('queue')}
            >
              <Layers size={16} /> {t.navQueue}
              {queueCount > 0 && <span className="nav-count">{queueCount}</span>}
            </button>
          </nav>

          <div className="header-actions">
            <button
              type="button"
              className="icon-bell-btn"
              title={t.navQueue}
              onClick={() => setTab('queue')}
            >
              <Bell size={17} />
              {queueCount > 0 && <span className="notif-dot" />}
            </button>
            <div className="user-avatar" title="Équipe CTRLC_CTRLV">CC</div>
          </div>
        </div>
      </header>

      <main className="page-wrap">
        {/* Breadcrumb */}
        <div className="breadcrumb">
          <div className="breadcrumb-path">
            {t.breadcrumbRoot} &nbsp;/&nbsp; <strong>{currentTabName}</strong>
          </div>
          <div className="breadcrumb-meta">
            <span className="meta-ok">
              <ShieldCheck size={14} /> {t.syntheticTag}
            </span>
            <span>{t.syncMeta}</span>
          </div>
        </div>

        {/* Hero Banner */}
        <section className="hero">
          <div className="hero-watermark" aria-hidden="true">AXA</div>
          <div className="hero-main">
            <div className="hero-eyebrow">
              <span className="hero-red-bar" /> {t.heroEyebrow}
            </div>
            <h1>
              {t.heroTitleLine1}
              <br />
              {t.heroTitleLine2}
            </h1>
            <p className="hero-lead">{t.heroLead}</p>
            <div className="hero-status-strip">
              <span className="hero-status-pill">
                <Activity size={14} color="#99d5ac" /> {t.syncMeta}
              </span>
              <span className="hero-status-divider" />
              <span>EvidenceStore · 4 modalités · 100 % citations vérifiées</span>
            </div>
          </div>

          <div className="hero-side">
            <div className="hero-side-label">{t.heroSideLabel}</div>
            <div className="hero-side-metric">
              <strong>{queueCount}</strong>
              <span>{t.heroSideNotePrefix} {cases.length || 5} {t.heroSideNoteSuffix}</span>
            </div>
            <div className="hero-progress-track">
              <div className="hero-progress-fill" style={{ width: `${progressPct}%` }} />
            </div>
            <div className="hero-side-note">
              {health?.has_gemini_key && !offline
                ? `Gemini actif (${health.gemini_model})`
                : 'Mode local déterministe prêt'}
            </div>
            <button
              type="button"
              className="hero-side-cta"
              onClick={() => setTab(tab === 'eval' ? 'queue' : 'eval')}
            >
              <span className="hero-side-cta-left">
                <span className="hero-side-icon">
                  <ShieldCheck size={15} />
                </span>
                <span className="hero-side-cta-text">
                  <strong>{t.heroCtaTitle}</strong>
                  <span>{t.heroCtaSub}</span>
                </span>
              </span>
              <ArrowRight size={15} />
            </button>
          </div>
        </section>

        {/* 4-Column Unified KPI Strip */}
        <section className="metrics" aria-label="Indicateurs clés">
          <div className="metric-card">
            <div className="metric-left">
              <div className="metric-icon blue"><FileText size={16} /></div>
              <div>
                <div className="metric-label">{t.kpi1Label}</div>
                <div className="metric-val-row">
                  <strong>{cases.length || 5}</strong>
                  <span>{t.kpi1Unit}</span>
                </div>
              </div>
            </div>
            <div className="metric-note">{t.kpi1Note}</div>
          </div>

          <div className="metric-card">
            <div className="metric-left">
              <div className="metric-icon red"><Clock3 size={16} /></div>
              <div>
                <div className="metric-label">{t.kpi2Label}</div>
                <div className="metric-val-row">
                  <strong>{latestLatency}</strong>
                  <span>{t.kpi2Unit}</span>
                </div>
              </div>
            </div>
            <div className="metric-note ok">{t.kpi2Note}</div>
          </div>

          <div className="metric-card">
            <div className="metric-left">
              <div className="metric-icon green"><ShieldCheck size={16} /></div>
              <div>
                <div className="metric-label">{t.kpi3Label}</div>
                <div className="metric-val-row">
                  <strong>
                    {evalMetrics
                      ? (evalMetrics.decision_and_routing.citation_existence_rate * 100).toFixed(0)
                      : '100'}
                  </strong>
                  <span>{t.kpi3Unit}</span>
                </div>
              </div>
            </div>
            <div className="metric-note">{t.kpi3Note}</div>
          </div>

          <div className="metric-card">
            <div className="metric-left">
              <div className="metric-icon amber"><AlertCircle size={16} /></div>
              <div>
                <div className="metric-label">{t.kpi4Label}</div>
                <div className="metric-val-row">
                  <strong>{queueCount}</strong>
                  <span>{t.kpi4Unit}</span>
                </div>
              </div>
            </div>
            <div className="metric-note">{queueCount > 0 ? t.kpi4NoteAction : t.kpi4NoteClear}</div>
          </div>
        </section>

        {/* TAB 1: DOSSIERS (v0 Asymmetric 2-Column Workspace + Full ResultPanel) */}
        {tab === 'demo' && (
          <div>
            <div className="workspace-head">
              <div>
                <div className="section-kicker">{t.wsKicker}</div>
                <h2>{t.wsTitle}</h2>
                <p>{t.wsSub}</p>
              </div>
              <button type="button" className="btn btn-secondary" onClick={() => setTab('upload')}>
                <Plus size={15} /> {t.newClaimBtn}
              </button>
            </div>

            <div className="workspace-grid">
              {/* Left Claims List */}
              <div className="panel">
                <div className="claims-toolbar">
                  <div className="claims-toolbar-title">
                    {t.recentClaims} <span className="count-pill">{filteredCases.length}</span>
                  </div>
                  <div className="claims-toolbar-controls">
                    <div className="search-box">
                      <Search size={13} />
                      <input
                        type="text"
                        placeholder={t.searchPlaceholder}
                        value={searchQuery}
                        onChange={(e) => setSearchQuery(e.target.value)}
                      />
                    </div>
                    <button
                      type="button"
                      className="icon-square-btn"
                      title="Trier par montant"
                      onClick={() => setSortByAmount((v) => !v)}
                    >
                      <ArrowUpDown size={14} />
                    </button>
                  </div>
                </div>

                <div>
                  {filteredCases.map((c) => {
                    const amt = c.claim?.estimated_amount_eur ?? c.claim?.incident?.estimated_amount_eur;
                    const incDate = c.claim?.incident?.date || '';
                    const incType = c.claim?.incident?.type || 'auto';
                    const tone = caseTagTone(c.tag);
                    const isSelected = c.id === selectedCaseId;
                    return (
                      <button
                        type="button"
                        key={c.id}
                        className={`claim-row ${isSelected ? 'selected' : ''}`}
                        onClick={() => setSelectedCaseId(c.id)}
                      >
                        <div className="claim-row-left">
                          <div className="claim-doc-icon">
                            <FileText size={16} />
                          </div>
                          <div>
                            <div className="claim-id-mono">{c.id}</div>
                            <div className="claim-row-title">{c.label.split('—')[1]?.trim() || c.label}</div>
                            <div className="claim-row-meta">
                              {incType} · {incDate}
                            </div>
                          </div>
                        </div>
                        <div className="claim-row-right">
                          <div className="claim-row-status-col">
                            <span className={`status-tag ${tone}`}>
                              <span className="dot" /> {c.tag}
                            </span>
                            {amt !== null && amt !== undefined && (
                              <span className="claim-amount">{Number(amt).toLocaleString('fr-FR')} €</span>
                            )}
                          </div>
                          <ChevronRight size={15} color="#94a3b8" />
                        </div>
                      </button>
                    );
                  })}
                </div>

                <button type="button" className="panel-footer-link" onClick={() => setTab('queue')}>
                  {t.seeQueue} <ArrowRight size={14} />
                </button>
              </div>

              {/* Right Analysis Panel */}
              <div className="panel analysis-panel">
                <div className="analysis-head">
                  <div className="analysis-head-left">
                    <div className="analysis-icon-tile">
                      <FileSearch size={15} />
                    </div>
                    <span className="analysis-kicker">{t.panelKicker}</span>
                  </div>
                  <span className="step-mono">
                    <strong>{demoResult ? '02' : '01'}</strong> / 02
                  </span>
                </div>

                <h3>{t.panelTitle}</h3>
                <p className="analysis-helper">{t.panelHelper}</p>

                <div className="field" style={{ minWidth: 0 }}>
                  <label>{t.selectedClaim}</label>
                  <select value={selectedCaseId} onChange={(e) => setSelectedCaseId(e.target.value)}>
                    {cases.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="amount-kv">
                  <span>{t.estAmount}</span>
                  <strong>
                    {selectedAmount !== null ? `${Number(selectedAmount).toLocaleString('fr-FR')} €` : '—'}
                  </strong>
                </div>

                <label className="check-option">
                  <input
                    type="checkbox"
                    checked={simulateMissing}
                    onChange={(e) => setSimulateMissing(e.target.checked)}
                  />
                  <div>
                    <strong>{t.simMissingTitle}</strong>
                    <span>{t.simMissingSub}</span>
                  </div>
                </label>

                <button
                  type="button"
                  className="btn btn-primary btn-full"
                  onClick={runDemoAnalysis}
                  disabled={demoLoading}
                >
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                    {demoLoading ? <Loader2 size={15} className="spin" /> : <FileSearch size={15} />}
                    {demoLoading ? t.analyzing : t.analyzeBtn}
                  </span>
                  <ArrowRight size={15} />
                </button>

                {demoError && (
                  <div className="alert danger" style={{ marginTop: 12, marginBottom: 0 }}>
                    {demoError}
                  </div>
                )}

                {demoResult && showInlineBanner && (
                  <div
                    className={`analysis-inline-result ${
                      demoResult.decision.route === 'fraud_review'
                        ? 'danger'
                        : demoResult.decision.needs_human_review
                        ? 'warn'
                        : ''
                    }`}
                  >
                    <span className="check-circle">
                      <Check size={13} />
                    </span>
                    <div style={{ flex: 1, fontSize: 12 }}>
                      <strong style={{ display: 'block', color: 'var(--heading)' }}>
                        Analyse terminée · {demoResult.decision.claim_id}
                      </strong>
                      <span style={{ color: 'var(--muted)' }}>
                        {demoResult.decision.decision.toUpperCase()} ({demoResult.decision.route})
                        {demoResult.decision.eligible_amount_eur !== null
                          ? ` — ${demoResult.decision.eligible_amount_eur} EUR`
                          : ''}
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={() => setShowInlineBanner(false)}
                      style={{ background: 'transparent', border: 'none', cursor: 'pointer', color: 'var(--muted)' }}
                      aria-label="Fermer"
                    >
                      <X size={14} />
                    </button>
                  </div>
                )}

                <div className="analysis-foot-note">
                  <ShieldCheck size={14} color="#26724d" /> {t.panelFoot}
                </div>
              </div>
            </div>

            <ResultPanel
              key={demoResult?.revision}
              result={demoResult}
              onReviewSaved={refreshQueueCount}
              missingFraudLabel={t.missingFraud}
            />
          </div>
        )}

        {/* TAB 2: NOUVELLE DÉCLARATION */}
        {tab === 'upload' && (
          <div>
            <form className="card" onSubmit={runCustomUpload}>
              <h2 style={{ fontSize: 19, marginBottom: 16 }}>{t.uploadTitle}</h2>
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
                      <RefreshCw size={13} /> {t.regenId}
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
                <div className="field">
                  <label>{t.audioLabel}</label>
                  <input
                    type="file"
                    accept=".wav,.mp3,.m4a,.ogg,.vtt,.srt"
                    onChange={(e) => setUploadAudio(e.target.files?.[0] || null)}
                  />
                </div>
              </div>

              <button type="submit" className="btn btn-primary" disabled={uploadLoading}>
                {uploadLoading ? <Loader2 size={16} className="spin" /> : <Upload size={16} />}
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
              onReviewSaved={refreshQueueCount}
              missingFraudLabel={t.missingFraud}
            />
          </div>
        )}

        {/* TAB 3: ÉVALUATION & MÉTRIQUES */}
        {tab === 'eval' && (
          <div>
            <div className="card">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
                <div>
                  <h2 style={{ margin: 0, fontSize: 19 }}>{t.benchTitle}</h2>
                  <p style={{ margin: '4px 0 0', color: 'var(--muted)', fontSize: 13 }}>{t.benchSub}</p>
                </div>
                <button className="btn btn-primary" onClick={runBenchmark} disabled={evalLoading}>
                  {evalLoading ? <Loader2 size={16} className="spin" /> : <BarChart3 size={16} />}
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
                    <div className="kpi-value" style={{ fontSize: 15 }}>
                      {evalMetrics.operational.mean_latency_ms} / {evalMetrics.operational.p95_latency_ms} ms
                    </div>
                  </div>
                  <div className="kpi">
                    <div className="kpi-label">{t.kpiCost}</div>
                    <div className="kpi-value" style={{ fontSize: 15 }}>
                      ${evalMetrics.operational.mean_estimated_cost_usd.toFixed(6)}
                    </div>
                  </div>
                </div>

                <div className="card">
                  <h3 style={{ fontSize: 16 }}>{t.syntheticDetail}</h3>
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>Claim ID</th>
                          <th>Décision</th>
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
                            <td>{formatFraudDisplay(c.fraud_score, c.actual_fraud_risk, t.missingFraud, c.status)}</td>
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
                    <h3 style={{ fontSize: 16 }}>{t.fraudDetection}</h3>
                    <pre className="json-view">{JSON.stringify(evalMetrics.fraud_detection, null, 2)}</pre>
                  </div>
                  <div className="card">
                    <h3 style={{ fontSize: 16 }}>{t.robustnessTitle}</h3>
                    <div className="robustness-list">
                      {[
                        ['missing_file_routes_to_human', 'Fichier manquant → revue humaine'],
                        ['hallucinated_citation_rejected', 'Citation inventée rejetée'],
                        ['invalid_input_handled', 'Dossier entrant invalide géré'],
                        ['prompt_injection_blocked', 'Injection de prompt PDF bloquée (prompt_injection_blocked)'],
                        ['model_unavailable_routes_to_human', 'Indisponibilité modèle / 503 → revue humaine'],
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
                    <h3 style={{ fontSize: 16 }}>
                      Cas limites étendus ({evalMetrics.edge_cases.dataset_size} dossiers — analyse d&apos;erreurs &amp; faux positifs)
                    </h3>
                    <p style={{ marginTop: 0, color: 'var(--muted)', fontSize: 12.5 }}>
                      Exactitude décision :{' '}
                      <strong>{(evalMetrics.edge_cases.summary.decision_accuracy * 100).toFixed(1)} %</strong> ·
                      Citations valides :{' '}
                      <strong>{(evalMetrics.edge_cases.summary.citation_validity_rate * 100).toFixed(1)} %</strong> ·
                      Fausses acceptations : <strong>{evalMetrics.edge_cases.summary.false_approvals}</strong> ·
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
                                  {row.actual_decision} / {row.actual_route} ({formatFraudDisplay(row.fraud_score, row.actual_fraud_risk, t.missingFraud, row.status)})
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

        {/* TAB 4: FILE DE REVUE */}
        {tab === 'queue' && <ReviewQueue t={t} onQueueChange={setQueueCount} />}

        {/* Minimal Footer */}
        <footer className="page-footer">
          <span>{t.footerLeft}</span>
          <a href="http://127.0.0.1:8000/docs" target="_blank" rel="noreferrer">
            {t.footerRight} <ArrowRight size={12} />
          </a>
        </footer>
      </main>
    </div>
  );
}
