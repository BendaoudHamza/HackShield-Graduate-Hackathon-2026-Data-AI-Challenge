const datasetSelect = document.querySelector("#dataset");
const claimList = document.querySelector("#claim-list");
const homeClaimList = document.querySelector("#home-claim-list");
const claimSearch = document.querySelector("#claim-search");
const claimCount = document.querySelector("#claim-count");
const runButton = document.querySelector("#run-button");
const emptyState = document.querySelector("#empty-state");
const workspace = document.querySelector("#workspace");
const apiState = document.querySelector("#api-state");
const selectionLabel = document.querySelector("#selection-label");
const themeToggle = document.querySelector("#theme-toggle");
const lastClaimCard = document.querySelector("#last-claim-card");
const createClaimDialog = document.querySelector("#create-claim-dialog");
const createClaimForm = document.querySelector("#create-claim-form");
const languageToggle = document.querySelector("#language-toggle");
const translations = {
  en: {
    claims_desk: "CLAIMS DESK", claim_queue: "CLAIM QUEUE", operations: "OPERATIONS", triage: "TRIAGE",
    document_title: "VeriClaim — Claims desk",
    synthetic_only: "Synthetic claims only", dark_mode: "☾ Dark mode", light_mode: "☀ Light mode",
    intro_eyebrow: "AUTOMOBILE · EVIDENCE-LED REVIEW", workbench_title: "Claim workbench",
    intro_copy: "Choose one case to assemble its evidence and review the resulting decision.",
    no_claim_selected: "NO CLAIM SELECTED", process_claim: "Process selected claim", processing: "Processing claim",
    selected_prefix: "SELECTED ·", score: "Score", items: "items", item: "item", search_placeholder: "Search claim ID",
    overview_eyebrow: "CLAIMS OVERVIEW · LIVE STATUS", overview_title: "Your claims, at a glance.",
    overview_copy: "Follow each case from intake through evidence review to its final decision.",
    create_claim_button: "＋ Create a claim", all_claims: "ALL CLAIMS", in_review: "IN REVIEW", completed: "COMPLETED",
    work_queue: "YOUR WORK QUEUE", claim_progress: "Claim progress", select_case: "Select a case to inspect",
    matching: "matching", cases: "cases", case: "case", no_search_results: "No claims match that ID. Try another search.",
    submitted: "SUBMITTED", custom_demo: "CUSTOM DEMO", standard_demo: "STANDARD DEMO",
    decision_needs_review: "Decision needs a human review", evidence_preparing: "Evidence and decision are being prepared",
    decision_ready: "Decision is ready to view", processing_attention: "Processing needs attention",
    ready_to_process: "Ready to begin claim processing", decision_ready_label: "DECISION READY",
    review_pending: "REVIEW PENDING", processing_label: "PROCESSING", action_needed: "ACTION NEEDED",
    awaiting_intake: "AWAITING INTAKE", new_submission: "NEW SUBMISSION", create_claim_title: "Create a claim",
    generated_fields: "Claim ID and submission date are generated when you submit.",
    policy_coverage: "Policy and coverage", choose_policy: "Choose a supported policy", incident_date: "Incident date",
    estimated_amount: "Estimated amount (€)", incident_location: "Incident location", city_placeholder: "City or area",
    what_happened: "What happened?", description_placeholder: "Describe the incident", attachments: "Attachments",
    optional_files: "Optional · up to 5 files", file_help: "TXT, MD, CSV, PNG, JPG, WEBP, or SVG. Maximum 10 MB per file, 20 MB total.",
    processing_note: "Details and files are saved locally, then sent to configured AI providers when you process the claim.",
    cancel: "Cancel", submit_claim: "Submit claim", submitting: "Submitting…",
    upload_limits: "Attach up to 5 files, 10 MB each and 20 MB total.",
    selected_file: "SELECTED FILE", incident: "INCIDENT", policy: "POLICY", arbitrator_output: "ARBITRATOR OUTPUT",
    decision: "Decision", coverage: "COVERAGE", fraud_risk: "FRAUD RISK", confidence: "CONFIDENCE",
    model_assessment: "Model assessment", human_review: "HUMAN REVIEW", routing_flag: "Routing flag",
    citations: "CITATIONS", fraud_signals: "FRAUD SIGNALS", specialist_findings: "SPECIALIST FINDINGS",
    evidence_store: "EvidenceStore", processing_issue: "CLAIM PROCESSING ISSUE", claim_needs_attention: "Claim needs attention",
    local_demo: "LOCAL DEMONSTRATION", footer_tagline: "Evidence first. Decisions traceable.",
    last_processed: "LAST PROCESSED", route: "ROUTE", confidence_unavailable: "Confidence unavailable",
    last_submitted: "submitted and added to the claims overview. Select it to review details and start processing.",
    successful: "Claim processed successfully.", finished_issue: "Processing finished with an issue. See the error details below.",
    not_processed: "This claim has not been processed yet.", working: "Working through source extraction, evidence aggregation, and adjudication…",
    choose_policy_label: "Choose a supported policy", policy_deductible: "deductible", amount_placeholder: "e.g. 1850",
    dark_label: "Switch to dark mode", light_label: "Switch to light mode",
    covered: "covered", not_covered: "not covered", undetermined: "undetermined", automatic: "automatic",
    fraud_review: "fraud review", human_review_route: "human review", low: "low", medium: "medium", high: "high", unknown: "unknown", yes: "Yes", no: "No",
    show_decision_json: "Show decision JSON", hide_decision_json: "Hide decision JSON",
    show_evidence_json: "Show evidences JSON", hide_evidence_json: "Hide evidences JSON",
    close_form: "Close form", form: "form", image: "image", pdf: "PDF", audio: "audio", contract: "contract",
    confidence_short: "conf.", no_explanation: "No explanation was saved for this decision.",
    source_unavailable: "source reference unavailable", run_failed: "The claim run failed.",
    status_completed_with_errors: "completed with errors", status_failed: "failed",
    standard_dataset: "Standard claims", custom_dataset: "Missing attachment demo", user_dataset: "Submitted claims",
    switch_english: "Switch to English", switch_french: "Switch to French", complete_status: "Complete",
    checking: "checking", connected: "connected", offline: "offline",
  },
  fr: {
    claims_desk: "GESTION DES SINISTRES", claim_queue: "FILE DES SINISTRES", operations: "OPÉRATIONS", triage: "TRIAGE",
    document_title: "VeriClaim — Gestion des sinistres",
    synthetic_only: "Dossiers fictifs uniquement", dark_mode: "☾ Mode sombre", light_mode: "☀ Mode clair",
    intro_eyebrow: "AUTO · EXAMEN FONDÉ SUR LES PREUVES", workbench_title: "Espace sinistres",
    intro_copy: "Choisissez un dossier pour examiner les preuves et la décision proposée.",
    no_claim_selected: "AUCUN DOSSIER SÉLECTIONNÉ", process_claim: "Traiter le dossier", processing: "Traitement en cours",
    selected_prefix: "SÉLECTIONNÉ ·", score: "Score", items: "éléments", item: "élément", search_placeholder: "Rechercher un identifiant",
    overview_eyebrow: "VUE D’ENSEMBLE · ÉTAT EN DIRECT", overview_title: "Vos dossiers, en un coup d’œil.",
    overview_copy: "Suivez chaque dossier, de sa réception à l’analyse des preuves et à la décision.",
    create_claim_button: "＋ Créer un dossier", all_claims: "TOUS LES DOSSIERS", in_review: "EN EXAMEN", completed: "TRAITÉS",
    work_queue: "VOTRE FILE DE TRAVAIL", claim_progress: "Suivi des dossiers", select_case: "Sélectionnez un dossier",
    matching: "correspondances", cases: "dossiers", case: "dossier", no_search_results: "Aucun dossier ne correspond à cet identifiant. Essayez une autre recherche.",
    submitted: "SOUMIS", custom_demo: "DÉMO PERSONNALISÉE", standard_demo: "DÉMO STANDARD",
    decision_needs_review: "Une vérification humaine est requise", evidence_preparing: "Préparation des preuves et de la décision",
    decision_ready: "Décision prête à consulter", processing_attention: "Le traitement nécessite votre attention",
    ready_to_process: "Prêt à être traité", decision_ready_label: "DÉCISION PRÊTE",
    review_pending: "EXAMEN EN ATTENTE", processing_label: "TRAITEMENT EN COURS", action_needed: "ACTION REQUISE",
    awaiting_intake: "EN ATTENTE DE TRAITEMENT", new_submission: "NOUVELLE DÉCLARATION", create_claim_title: "Créer un dossier",
    generated_fields: "L’identifiant et la date de déclaration seront générés à l’envoi.",
    policy_coverage: "Contrat et garanties", choose_policy: "Choisissez un contrat pris en charge", incident_date: "Date du sinistre",
    estimated_amount: "Montant estimé (€)", incident_location: "Lieu du sinistre", city_placeholder: "Ville ou secteur",
    what_happened: "Que s’est-il passé ?", description_placeholder: "Décrivez le sinistre", attachments: "Pièces jointes",
    optional_files: "Facultatives · 5 fichiers maximum", file_help: "TXT, MD, CSV, PNG, JPG, WEBP ou SVG. 10 Mo maximum par fichier, 20 Mo au total.",
    processing_note: "Les informations et fichiers sont enregistrés localement, puis envoyés aux fournisseurs d’IA configurés lors du traitement.",
    cancel: "Annuler", submit_claim: "Soumettre le dossier", submitting: "Envoi en cours…",
    upload_limits: "Ajoutez jusqu’à 5 fichiers (10 Mo chacun, 20 Mo au total).",
    selected_file: "DOSSIER SÉLECTIONNÉ", incident: "SINISTRE", policy: "CONTRAT", arbitrator_output: "SORTIE DE L’ARBITRE",
    decision: "Décision", coverage: "GARANTIE", fraud_risk: "RISQUE DE FRAUDE", confidence: "CONFIANCE",
    model_assessment: "Évaluation du modèle", human_review: "EXAMEN HUMAIN", routing_flag: "Orientation du dossier",
    citations: "RÉFÉRENCES", fraud_signals: "INDICES DE FRAUDE", specialist_findings: "ÉLÉMENTS EXTRAITS",
    evidence_store: "Registre des preuves", processing_issue: "PROBLÈME DE TRAITEMENT", claim_needs_attention: "Dossier à vérifier",
    local_demo: "DÉMONSTRATION LOCALE", footer_tagline: "Les preuves d’abord. Des décisions traçables.",
    last_processed: "DERNIER DOSSIER TRAITÉ", route: "ORIENTATION", confidence_unavailable: "Confiance indisponible",
    last_submitted: "a été soumis et ajouté à la vue d’ensemble. Sélectionnez-le pour consulter les détails et lancer le traitement.",
    successful: "Dossier traité avec succès.", finished_issue: "Le traitement est terminé avec un problème. Consultez les détails ci-dessous.",
    not_processed: "Ce dossier n’a pas encore été traité.", working: "Extraction des sources, agrégation des preuves et arbitrage en cours…",
    choose_policy_label: "Choisissez un contrat pris en charge", policy_deductible: "franchise",
    amount_placeholder: "ex. 1850", dark_label: "Activer le mode sombre", light_label: "Activer le mode clair",
    covered: "couvert", not_covered: "non couvert", undetermined: "indéterminé", automatic: "automatique",
    fraud_review: "examen fraude", human_review_route: "examen humain", low: "faible", medium: "modéré", high: "élevé", unknown: "inconnu", yes: "Oui", no: "Non",
    show_decision_json: "Afficher le JSON de décision", hide_decision_json: "Masquer le JSON de décision",
    show_evidence_json: "Afficher le JSON des preuves", hide_evidence_json: "Masquer le JSON des preuves",
    close_form: "Fermer le formulaire", form: "formulaire", image: "image", pdf: "PDF", audio: "audio", contract: "contrat",
    confidence_short: "conf.", no_explanation: "Aucune explication n’a été enregistrée pour cette décision.",
    source_unavailable: "référence de source indisponible", run_failed: "Le traitement du dossier a échoué.",
    status_completed_with_errors: "terminé avec des erreurs", status_failed: "échec",
    standard_dataset: "Dossiers standard", custom_dataset: "Démo avec pièce manquante", user_dataset: "Dossiers soumis",
    switch_english: "Passer en anglais", switch_french: "Passer en français", complete_status: "Traité",
    checking: "connexion…", connected: "connecté", offline: "hors ligne",
  },
};
let currentLanguage = localStorage.getItem("vericlaim-language") === "fr" ? "fr" : "en";
let currentResult = null;
let lastRunData = null;
let lastSubmittedId = null;
let runBusy = false;
let activeClaimId = null;
let activeClaim = null;
let claimStatuses = {};
let activeJsonKind = null;
let activeJsonData = null;
let allClaimIds = [];
let datasetClaimIds = {};
let homeClaims = [];

function applyTheme(theme) {
  const dark = theme === "dark";
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  themeToggle.textContent = t(dark ? "light_mode" : "dark_mode");
  themeToggle.setAttribute("aria-pressed", String(dark));
  themeToggle.setAttribute("aria-label", t(dark ? "light_label" : "dark_label"));
}

function t(key) {
  return translations[currentLanguage][key] || translations.en[key] || key;
}

function applyLanguage(language) {
  currentLanguage = language === "fr" ? "fr" : "en";
  localStorage.setItem("vericlaim-language", currentLanguage);
  document.documentElement.lang = currentLanguage;
  document.title = t("document_title");
  document.querySelectorAll("[data-i18n]").forEach((node) => {
    node.textContent = t(node.dataset.i18n);
  });
  document.querySelectorAll("[data-i18n-placeholder]").forEach((node) => {
    node.placeholder = t(node.dataset.i18nPlaceholder);
  });
  document.querySelectorAll("[data-i18n-aria-label]").forEach((node) => {
    node.setAttribute("aria-label", t(node.dataset.i18nAriaLabel));
  });
  document.querySelectorAll("#new-policy option[data-policy-id]").forEach((option) => {
    option.textContent = policyOptionLabel(option.dataset);
  });
  languageToggle.textContent = currentLanguage === "fr" ? "EN" : "FR";
  languageToggle.setAttribute("aria-label", t(currentLanguage === "fr" ? "switch_english" : "switch_french"));
  if (apiState.dataset.connection) apiState.textContent = t(apiState.dataset.connection);
  applyTheme(document.documentElement.dataset.theme);
  setBusy(runBusy);
  if (currentResult && !runBusy) renderResults(currentResult);
  if (runBusy) setStatus(t("working"), "info");
  if (activeClaim) renderClaimSummary(activeClaim);
  if (lastRunData) showLastClaim(lastRunData);
  if (lastSubmittedId) {
    document.querySelector("#home-claim-notice").textContent = `${lastSubmittedId} ${t("last_submitted")}`;
  }
  const claimSubmit = document.querySelector("#submit-create-claim");
  if (claimSubmit.disabled) claimSubmit.textContent = t("submitting");
  renderClaimQueue();
}

applyTheme(localStorage.getItem("vericlaim-theme") || "light");
themeToggle.addEventListener("click", () => {
  const nextTheme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  localStorage.setItem("vericlaim-theme", nextTheme);
  applyTheme(nextTheme);
});

languageToggle.addEventListener("click", () => applyLanguage(currentLanguage === "fr" ? "en" : "fr"));

function showLastClaim(run) {
  const decision = run.decision || null;
  document.querySelector("#last-claim-id").textContent = run.claim_id;
  document.querySelector("#last-claim-decision").textContent = decision ? t(decision.coverage_decision) : t("processing_attention");
  document.querySelector("#last-claim-route").textContent = decision
    ? t(decision.route === "human_review" ? "human_review_route" : decision.route)
    : t(run.status === "failed" ? "status_failed" : "status_completed_with_errors");
  document.querySelector("#last-claim-confidence").textContent = decision?.confidence == null
    ? t("confidence_unavailable")
    : `${t("confidence")} ${Math.round(Number(decision.confidence) * 100)}%`;
  document.querySelector("#last-claim-time").textContent = new Date(run.processed_at).toLocaleTimeString(currentLanguage === "fr" ? "fr-FR" : "en-US", { hour: "2-digit", minute: "2-digit" });
  lastClaimCard.hidden = false;
}

const savedLastClaim = localStorage.getItem("vericlaim-last-claim");
if (savedLastClaim) {
  try {
    lastRunData = JSON.parse(savedLastClaim);
    showLastClaim(lastRunData);
  } catch {
    localStorage.removeItem("vericlaim-last-claim");
  }
}

document.querySelector("#last-claim-toggle").addEventListener("click", (event) => {
  const button = event.currentTarget;
  const expanded = button.getAttribute("aria-expanded") === "true";
  button.setAttribute("aria-expanded", String(!expanded));
  document.querySelector("#last-claim-details").hidden = expanded;
  document.querySelector("#last-claim-chevron").textContent = expanded ? "⌃" : "⌄";
});

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
}

async function requestJson(url, options) {
  const response = await fetch(url, options);
  const payload = await response.json();
  if (!response.ok) {
    throw new Error(payload.detail || `Request failed (${response.status})`);
  }
  return payload;
}

function setStatus(message, kind = "info") {
  const node = document.querySelector("#run-status");
  node.className = `run-status ${kind}`;
  node.textContent = message;
  node.hidden = false;
}

function setBusy(busy) {
  runBusy = busy;
  runButton.disabled = busy || !activeClaimId;
  runButton.innerHTML = busy
    ? `<span class="spinner"></span> ${t("processing")}`
    : `<span class="run-symbol">↗</span> ${t("process_claim")}`;
}

async function loadPolicyOptions() {
  const select = document.querySelector("#new-policy");
  if (select.options.length > 1) return;
  const policies = await requestJson("/policies");
  for (const policy of policies) {
    const option = document.createElement("option");
    option.value = policy.policy_id;
    const coverages = Array.isArray(policy.coverage) ? policy.coverage : [policy.coverage];
    option.dataset.policyId = policy.policy_id;
    option.dataset.coverages = coverages.join(", ").replaceAll("_", " ");
    option.dataset.deductible = policy.deductible_eur;
    option.textContent = policyOptionLabel(option.dataset);
    select.append(option);
  }
}

function policyOptionLabel(policy) {
  return `${policy.policyId} · ${policy.coverages} · €${policy.deductible} ${t("policy_deductible")}`;
}

function readUpload(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve({
      filename: file.name,
      content_base64: String(reader.result).split(",", 2)[1],
    });
    reader.onerror = () => reject(new Error(`Could not read ${file.name}.`));
    reader.readAsDataURL(file);
  });
}

document.querySelector("#open-create-claim").addEventListener("click", async () => {
  const error = document.querySelector("#create-claim-error");
  error.hidden = true;
  try {
    await loadPolicyOptions();
    createClaimDialog.showModal();
  } catch (loadError) {
    error.textContent = loadError.message;
    error.hidden = false;
    createClaimDialog.showModal();
  }
});

document.querySelector("#close-create-claim").addEventListener("click", () => createClaimDialog.close());
document.querySelector("#cancel-create-claim").addEventListener("click", () => createClaimDialog.close());
createClaimDialog.addEventListener("click", (event) => {
  if (event.target === createClaimDialog) createClaimDialog.close();
});

createClaimForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const error = document.querySelector("#create-claim-error");
  const submit = document.querySelector("#submit-create-claim");
  const files = [...document.querySelector("#new-attachments").files];
  const totalBytes = files.reduce((total, file) => total + file.size, 0);
  error.hidden = true;
  if (files.length > 5 || files.some((file) => file.size > 10 * 1024 * 1024) || totalBytes > 20 * 1024 * 1024) {
    error.textContent = t("upload_limits");
    error.hidden = false;
    return;
  }

  submit.disabled = true;
  submit.textContent = t("submitting");
  try {
    const payload = {
      policy_id: document.querySelector("#new-policy").value,
      incident_date: document.querySelector("#new-incident-date").value,
      location: document.querySelector("#new-location").value.trim(),
      description: document.querySelector("#new-description").value.trim(),
      estimated_amount_eur: Number(document.querySelector("#new-estimated-amount").value),
      attachments: await Promise.all(files.map(readUpload)),
    };
    const created = await requestJson("/claims", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    createClaimDialog.close();
    createClaimForm.reset();
    const currentDataset = datasetSelect.value;
    activeClaimId = null;
    activeClaim = null;
    claimSearch.value = "";
    await loadDatasets(currentDataset);
    const notice = document.querySelector("#home-claim-notice");
    lastSubmittedId = created.claim_id;
    notice.textContent = `${lastSubmittedId} ${t("last_submitted")}`;
    notice.hidden = false;
  } catch (submitError) {
    error.textContent = submitError.message;
    error.hidden = false;
  } finally {
    submit.disabled = false;
    submit.textContent = t("submit_claim");
  }
});

function claimStatusFromResult(result) {
  if (result.errors?.length || result.status === "failed") return "attention";
  const decision = result.decisions?.[0];
  if (!decision) return "ready";
  if (
    decision.needs_human_review
    || decision.coverage_decision === "undetermined"
    || ["human_review", "fraud_review"].includes(decision.route)
  ) return "review";
  return "done";
}

function claimKey(claimId, dataset) {
  return `${dataset}:${claimId}`;
}

const claimStatusLabels = {
  ready: () => t("awaiting_intake"),
  "in-progress": () => t("processing_label"),
  review: () => t("review_pending"),
  done: () => t("complete_status"),
  attention: () => t("action_needed"),
};

function renderHomeDashboard(claims, visibleClaims) {
  const reviewCount = claims.filter(({ claim_id, dataset }) => claimStatuses[claimKey(claim_id, dataset)] === "review").length;
  const completeCount = claims.filter(({ claim_id, dataset }) => claimStatuses[claimKey(claim_id, dataset)] === "done").length;
  document.querySelector("#home-total").textContent = String(claims.length).padStart(2, "0");
  document.querySelector("#home-review-count").textContent = String(reviewCount).padStart(2, "0");
  document.querySelector("#home-complete-count").textContent = String(completeCount).padStart(2, "0");
  document.querySelector("#home-queue-note").textContent = claimSearch.value.trim()
    ? `${visibleClaims.length} ${t("matching")}`
    : `${claims.length} ${claims.length === 1 ? t("case") : t("cases")} · ${t("select_case")}`;
  document.querySelector("#home-no-results").hidden = visibleClaims.length > 0 || claims.length === 0;
  homeClaimList.replaceChildren();

  for (const claim of visibleClaims) {
    const { claim_id: claimId, dataset } = claim;
    const status = claimStatuses[claimKey(claimId, dataset)] || "ready";
    const sourceLabel = dataset === "user-claims" ? t("submitted") : dataset === "custom-test" ? t("custom_demo") : t("standard_demo");
    const card = document.createElement("button");
    card.type = "button";
    card.className = `home-claim-card ${status}`;
    card.setAttribute("aria-label", `${claimId}, ${claimStatusLabels[status]()}`);
    card.innerHTML = `
      <span class="home-card-top"><span class="home-card-id">${escapeHtml(claimId)}</span><span class="home-source-pill">${sourceLabel}</span><span class="home-status-pill">${claimStatusLabels[status]()}</span></span>
      <span class="home-card-caption">${status === "review" ? t("decision_needs_review") : status === "in-progress" ? t("evidence_preparing") : status === "done" ? t("decision_ready") : status === "attention" ? t("processing_attention") : t("ready_to_process")}</span>
      <span class="home-progress-track" aria-hidden="true"><span class="home-progress-fill"></span></span>
      <span class="home-card-foot"><span>${status === "done" ? t("decision_ready_label") : status === "review" ? t("review_pending") : status === "in-progress" ? t("processing_label") : status === "attention" ? t("action_needed") : t("awaiting_intake")}</span><span class="home-card-arrow">↗</span></span>`;
    card.addEventListener("click", () => selectClaim(claimId, dataset));
    homeClaimList.append(card);
  }
}

function renderClaimQueue(claimIds) {
  if (claimIds) allClaimIds = claimIds;
  const query = claimSearch.value.trim().toLowerCase();
  const visibleClaimIds = allClaimIds.filter((claimId) => claimId.toLowerCase().includes(query));
  claimCount.textContent = String(visibleClaimIds.length).padStart(2, "0");
  claimList.replaceChildren();
  for (const claimId of visibleClaimIds) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "claim-item";
    button.setAttribute("aria-current", String(claimId === activeClaimId));
    const status = claimStatuses[claimKey(claimId, datasetSelect.value)] || "ready";
    const progress = status === "done" || status === "attention" ? 100 : status === "review" ? 85 : status === "in-progress" ? null : 0;
    button.classList.add(status);
    button.setAttribute("aria-label", `${claimId}, ${claimStatusLabels[status]()}`);
    button.innerHTML = `
      <span class="claim-item-head">
        <span class="claim-id">${escapeHtml(claimId)}</span>
        <span class="claim-status-label">${claimStatusLabels[status]()}</span>
      </span>
      <span class="claim-progress" role="progressbar" aria-label="${claimStatusLabels[status]() }${progress == null ? "" : `: ${progress}%`}" aria-valuemin="0" aria-valuemax="100" ${progress == null ? `aria-valuetext="${t("processing")}"` : `aria-valuenow="${progress}"`}>
        <span class="claim-progress-fill"></span>
      </span>`;
    button.addEventListener("click", () => selectClaim(claimId));
    claimList.append(button);
  }
  const visibleHomeClaims = homeClaims.filter(({ claim_id }) => claim_id.toLowerCase().includes(query));
  renderHomeDashboard(homeClaims, visibleHomeClaims);
}

function renderClaimSummary(claim) {
  document.querySelector("#claim-title").textContent = claim.claim_id;
  document.querySelector("#incident-date").textContent = claim.incident?.date || "—";
  document.querySelector("#policy-id").textContent = claim.policy_id || "—";
  document.querySelector("#attachment-count").textContent = String(claim.attachments?.length ?? 0);
  selectionLabel.textContent = `${t("selected_prefix")} ${claim.claim_id}`;
  runButton.disabled = false;
  emptyState.hidden = true;
  workspace.hidden = false;
}

function renderDecision(decision, store) {
  const panel = document.querySelector("#decision-panel");
  if (!decision) {
    panel.hidden = true;
    return;
  }
  panel.hidden = false;
  const route = decision.route || "unknown";
  const routeBadge = document.querySelector("#decision-route");
  routeBadge.textContent = t(route === "human_review" ? "human_review_route" : route);
  routeBadge.className = `route-badge ${route === "automatic" ? "" : "review"}`;
  document.querySelector("#decision-value").textContent = t(decision.coverage_decision || "undetermined");
  document.querySelector("#decision-explanation").textContent = decision.explanation || t("no_explanation");
  document.querySelector("#fraud-risk").textContent = t(decision.fraud_risk || "unknown");
  document.querySelector("#fraud-score").textContent = store?.fraud?.score == null ? `${t("score")} —` : `${t("score")} ${Number(store.fraud.score).toFixed(2)}`;
  document.querySelector("#confidence").textContent = decision.confidence == null ? "—" : `${Math.round(Number(decision.confidence) * 100)}%`;
  document.querySelector("#human-review").textContent = decision.needs_human_review == null ? (route === "automatic" ? t("no") : t("yes")) : (decision.needs_human_review ? t("yes") : t("no"));

  const citations = document.querySelector("#citations");
  citations.replaceChildren();
  for (const citation of decision.required_citations || []) {
    const chip = document.createElement("span");
    chip.className = "chip";
    chip.textContent = citation;
    citations.append(chip);
  }

  const signals = store?.fraud?.signals || [];
  const signalsWrap = document.querySelector("#fraud-signals-wrap");
  signalsWrap.hidden = signals.length === 0;
  const signalsList = document.querySelector("#fraud-signals");
  signalsList.replaceChildren();
  for (const signal of signals) {
    const item = document.createElement("li");
    item.textContent = signal;
    signalsList.append(item);
  }
}

function renderEvidence(store) {
  const panel = document.querySelector("#evidence-panel");
  const evidence = store?.evidences || [];
  panel.hidden = !store;
  if (!store) return;
  document.querySelector("#evidence-count").textContent = `${evidence.length} ${evidence.length === 1 ? t("item") : t("items")}`;
  const list = document.querySelector("#evidence-list");
  list.replaceChildren();
  for (const item of evidence) {
    const card = document.createElement("article");
    card.className = "evidence-card";
    card.innerHTML = `
      <div class="evidence-meta">
        <span class="evidence-id">${escapeHtml(item.evidence_id)}</span>
        <span class="source-tag">${escapeHtml(t(item.source_type))}</span>
      </div>
      <p>${escapeHtml(item.claim)}</p>
      <div class="evidence-foot"><span>${escapeHtml(item.source_ref || t("source_unavailable"))}</span><span>${Math.round(Number(item.confidence || 0) * 100)}% ${t("confidence_short")}</span></div>`;
    list.append(card);
  }
}

function renderErrors(errors) {
  const panel = document.querySelector("#error-panel");
  panel.hidden = !errors?.length;
  if (!errors?.length) return;
  const entries = errors.flatMap((record) => record.errors || []);
  document.querySelector("#error-title").textContent = t("claim_needs_attention");
  const list = document.querySelector("#error-list");
  list.replaceChildren();
  for (const error of entries) {
    const row = document.createElement("div");
    row.className = "error-item";
    row.innerHTML = `<span class="error-code">${escapeHtml(error.code)}</span>${escapeHtml(error.source_ref ? `${error.source_ref} — ` : "")}${escapeHtml(error.message)}`;
    list.append(row);
  }
}

function renderJsonFiles(decision, store) {
  const tools = document.querySelector("#json-tools");
  const viewer = document.querySelector("#json-viewer");
  const decisionButton = document.querySelector("#show-decision-json");
  const evidenceButton = document.querySelector("#show-evidence-json");
  const available = Boolean(decision || store);
  tools.hidden = !available;
  decisionButton.hidden = !decision;
  evidenceButton.hidden = !store;
  activeJsonData = { decision, store };
  activeJsonKind = null;
  viewer.hidden = true;
  decisionButton.textContent = t("show_decision_json");
  evidenceButton.textContent = t("show_evidence_json");
}

function toggleJson(kind) {
  const viewer = document.querySelector("#json-viewer");
  const button = document.querySelector(kind === "decision" ? "#show-decision-json" : "#show-evidence-json");
  if (activeJsonKind === kind) {
    activeJsonKind = null;
    viewer.hidden = true;
    button.textContent = t(kind === "decision" ? "show_decision_json" : "show_evidence_json");
    return;
  }
  activeJsonKind = kind;
  document.querySelector("#json-content").textContent = JSON.stringify(activeJsonData[kind], null, 2);
  viewer.hidden = false;
  document.querySelector("#show-decision-json").textContent = t(kind === "decision" ? "hide_decision_json" : "show_decision_json");
  document.querySelector("#show-evidence-json").textContent = t(kind === "store" ? "hide_evidence_json" : "show_evidence_json");
}

function renderResults(result) {
  currentResult = result;
  const store = result.evidence_stores?.[0];
  const decision = result.decisions?.[0];
  renderDecision(decision, store);
  renderEvidence(store);
  renderJsonFiles(decision, store);
  renderErrors(result.errors);
  if (result.status === "completed") setStatus(t("successful"), "success");
  else if (result.status === "completed_with_errors") setStatus(t("finished_issue"), "failure");
  else if (result.status === "failed") setStatus(result.stderr || t("run_failed"), "failure");
  else if (!decision && !store && !result.errors?.length) setStatus(t("not_processed"), "info");
}

async function selectClaim(claimId, dataset = datasetSelect.value) {
  activeClaimId = claimId;
  datasetSelect.value = dataset;
  renderClaimQueue(datasetClaimIds[dataset] || allClaimIds);
  document.querySelector("#home-claim-notice").hidden = true;
  runButton.disabled = false;
  document.querySelector("#decision-panel").hidden = true;
  document.querySelector("#evidence-panel").hidden = true;
  document.querySelector("#error-panel").hidden = true;
  document.querySelector("#json-tools").hidden = true;
  document.querySelector("#json-viewer").hidden = true;
  document.querySelector("#run-status").hidden = true;
  claimList.querySelectorAll(".claim-item").forEach((button) => {
    button.setAttribute("aria-current", String(button.querySelector(".claim-id").textContent === claimId));
  });
  try {
    const [claim, results] = await Promise.all([
      requestJson(`/datasets/${dataset}/claims/${encodeURIComponent(claimId)}`),
      requestJson(`/results?dataset=${encodeURIComponent(dataset)}&claim_id=${encodeURIComponent(claimId)}`),
    ]);
    activeClaim = claim;
    renderClaimSummary(claim);
    renderResults(results);
    claimStatuses[claimKey(claimId, dataset)] = claimStatusFromResult(results);
    renderClaimQueue(datasetClaimIds[dataset] || []);
  } catch (error) {
    setStatus(error.message, "failure");
  }
}

async function loadDatasets(selectedDataset) {
  const datasets = await requestJson("/datasets");
  datasetSelect.replaceChildren();
  for (const item of datasets) {
    const option = document.createElement("option");
    option.value = item.dataset;
    option.textContent = item.dataset === "synthetic-dataset"
      ? t("standard_dataset")
      : item.dataset === "custom-test" ? t("custom_dataset") : t("user_dataset");
    datasetSelect.append(option);
  }
  if (selectedDataset && datasets.some((item) => item.dataset === selectedDataset)) {
    datasetSelect.value = selectedDataset;
  }
  await loadClaimQueue();
}

async function loadClaimQueue() {
  const datasets = await requestJson("/datasets");
  datasetClaimIds = Object.fromEntries(datasets.map((item) => [item.dataset, item.claim_ids || []]));
  homeClaims = datasets.flatMap((item) => (item.claim_ids || []).map((claim_id) => ({ claim_id, dataset: item.dataset })));
  claimStatuses = Object.fromEntries(homeClaims.map(({ claim_id, dataset }) => [claimKey(claim_id, dataset), "ready"]));
  const existing = await Promise.all(datasets.map(async ({ dataset }) => {
    try {
      return [dataset, await requestJson(`/results?dataset=${encodeURIComponent(dataset)}`)];
    } catch {
      return [dataset, null];
    }
  }));
  for (const [dataset, result] of existing) {
    if (!result) continue;
    for (const record of result.errors || []) claimStatuses[claimKey(record.claim_id, dataset)] = "attention";
    for (const decision of result.decisions || []) {
      claimStatuses[claimKey(decision.claim_id, dataset)] = claimStatusFromResult({ decisions: [decision] });
    }
  }
  const claimIds = datasetClaimIds[datasetSelect.value] || [];
  if (!claimIds.includes(activeClaimId)) {
    activeClaimId = null;
    activeClaim = null;
    workspace.hidden = true;
    emptyState.hidden = false;
    runButton.disabled = true;
    selectionLabel.textContent = t("no_claim_selected");
  }
  renderClaimQueue(claimIds);
  if (activeClaimId) await selectClaim(activeClaimId);
}

runButton.addEventListener("click", async () => {
  if (!activeClaimId || !activeClaim) return;
  document.querySelector("#home-claim-notice").hidden = true;
  setBusy(true);
  claimStatuses[claimKey(activeClaimId, datasetSelect.value)] = "in-progress";
  renderClaimQueue();
  setStatus(t("working"), "info");
  document.querySelector("#error-panel").hidden = true;
  try {
    const result = await requestJson("/runs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dataset: datasetSelect.value, claim_id: activeClaimId }),
    });
    renderResults(result);
    const lastRun = {
      claim_id: result.claim_id,
      decision: result.decisions?.[0] || null,
      status: result.status,
      processed_at: new Date().toISOString(),
    };
    lastRunData = lastRun;
    localStorage.setItem("vericlaim-last-claim", JSON.stringify(lastRun));
    showLastClaim(lastRun);
    claimStatuses[claimKey(activeClaimId, datasetSelect.value)] = claimStatusFromResult(result);
    renderClaimQueue((await requestJson("/datasets")).find((entry) => entry.dataset === datasetSelect.value)?.claim_ids || []);
  } catch (error) {
    claimStatuses[claimKey(activeClaimId, datasetSelect.value)] = "attention";
    renderClaimQueue();
    setStatus(error.message, "failure");
  } finally {
    setBusy(false);
  }
});

document.querySelector("#show-decision-json").addEventListener("click", () => toggleJson("decision"));
document.querySelector("#show-evidence-json").addEventListener("click", () => toggleJson("store"));

datasetSelect.addEventListener("change", () => {
  activeClaimId = null;
  activeClaim = null;
  claimSearch.value = "";
  loadClaimQueue().catch((error) => setStatus(error.message, "failure"));
});

claimSearch.addEventListener("input", () => renderClaimQueue());

async function start() {
  try {
    await requestJson("/health");
    apiState.dataset.connection = "connected";
    apiState.textContent = t("connected");
    apiState.style.color = "#9ed0a2";
    await loadDatasets("synthetic-dataset");
  } catch (error) {
    apiState.dataset.connection = "offline";
    apiState.textContent = t("offline");
    setStatus(error.message, "failure");
  }
}

applyLanguage(currentLanguage);
start();
