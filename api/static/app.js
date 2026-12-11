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
  themeToggle.textContent = dark ? "☀ Light mode" : "☾ Dark mode";
  themeToggle.setAttribute("aria-pressed", String(dark));
}

applyTheme(localStorage.getItem("vericlaim-theme") || "light");
themeToggle.addEventListener("click", () => {
  const nextTheme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  localStorage.setItem("vericlaim-theme", nextTheme);
  applyTheme(nextTheme);
});

function showLastClaim(run) {
  const decision = run.decision || null;
  document.querySelector("#last-claim-id").textContent = run.claim_id;
  document.querySelector("#last-claim-decision").textContent = decision?.coverage_decision?.replaceAll("_", " ") || "Needs attention";
  document.querySelector("#last-claim-route").textContent = decision?.route?.replaceAll("_", " ") || run.status.replaceAll("_", " ");
  document.querySelector("#last-claim-confidence").textContent = decision?.confidence == null
    ? "Confidence unavailable"
    : `Confidence ${Math.round(Number(decision.confidence) * 100)}%`;
  document.querySelector("#last-claim-time").textContent = new Date(run.processed_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  lastClaimCard.hidden = false;
}

const savedLastClaim = localStorage.getItem("vericlaim-last-claim");
if (savedLastClaim) {
  try {
    showLastClaim(JSON.parse(savedLastClaim));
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
  runButton.disabled = busy || !activeClaimId;
  runButton.innerHTML = busy
    ? '<span class="spinner"></span> Processing claim'
    : '<span class="run-symbol">↗</span> Process selected claim';
}

async function loadPolicyOptions() {
  const select = document.querySelector("#new-policy");
  if (select.options.length > 1) return;
  const policies = await requestJson("/policies");
  for (const policy of policies) {
    const option = document.createElement("option");
    option.value = policy.policy_id;
    const coverages = Array.isArray(policy.coverage) ? policy.coverage : [policy.coverage];
    option.textContent = `${policy.policy_id} · ${coverages.join(", ").replaceAll("_", " ")} · €${policy.deductible_eur} deductible`;
    select.append(option);
  }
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
    error.textContent = "Attach up to 5 files, 10 MB each and 20 MB total.";
    error.hidden = false;
    return;
  }

  submit.disabled = true;
  submit.textContent = "Submitting…";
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
    notice.textContent = `${created.claim_id} was submitted and added to the claims overview. Select it to review details and start processing.`;
    notice.hidden = false;
  } catch (submitError) {
    error.textContent = submitError.message;
    error.hidden = false;
  } finally {
    submit.disabled = false;
    submit.textContent = "Submit claim";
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
  ready: "Not started",
  "in-progress": "In progress",
  review: "Under review",
  done: "Complete",
  attention: "Needs attention",
};

function renderHomeDashboard(claims, visibleClaims) {
  const reviewCount = claims.filter(({ claim_id, dataset }) => claimStatuses[claimKey(claim_id, dataset)] === "review").length;
  const completeCount = claims.filter(({ claim_id, dataset }) => claimStatuses[claimKey(claim_id, dataset)] === "done").length;
  document.querySelector("#home-total").textContent = String(claims.length).padStart(2, "0");
  document.querySelector("#home-review-count").textContent = String(reviewCount).padStart(2, "0");
  document.querySelector("#home-complete-count").textContent = String(completeCount).padStart(2, "0");
  document.querySelector("#home-queue-note").textContent = claimSearch.value.trim()
    ? `${visibleClaims.length} of ${claims.length} matching`
    : `${claims.length} case${claims.length === 1 ? "" : "s"} · select one to inspect`;
  document.querySelector("#home-no-results").hidden = visibleClaims.length > 0 || claims.length === 0;
  homeClaimList.replaceChildren();

  for (const claim of visibleClaims) {
    const { claim_id: claimId, dataset } = claim;
    const status = claimStatuses[claimKey(claimId, dataset)] || "ready";
    const sourceLabel = dataset === "user-claims" ? "SUBMITTED" : dataset === "custom-test" ? "CUSTOM DEMO" : "STANDARD DEMO";
    const card = document.createElement("button");
    card.type = "button";
    card.className = `home-claim-card ${status}`;
    card.setAttribute("aria-label", `Open ${claimId}, ${claimStatusLabels[status]}`);
    card.innerHTML = `
      <span class="home-card-top"><span class="home-card-id">${escapeHtml(claimId)}</span><span class="home-source-pill">${sourceLabel}</span><span class="home-status-pill">${claimStatusLabels[status]}</span></span>
      <span class="home-card-caption">${status === "review" ? "Decision needs a human review" : status === "in-progress" ? "Evidence and decision are being prepared" : status === "done" ? "Decision is ready to view" : status === "attention" ? "Processing needs attention" : "Ready to begin claim processing"}</span>
      <span class="home-progress-track" aria-hidden="true"><span class="home-progress-fill"></span></span>
      <span class="home-card-foot"><span>${status === "done" ? "DECISION READY" : status === "review" ? "REVIEW PENDING" : status === "in-progress" ? "PROCESSING" : status === "attention" ? "ACTION NEEDED" : "AWAITING INTAKE"}</span><span class="home-card-arrow">↗</span></span>`;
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
    button.setAttribute("aria-label", `${claimId}, ${claimStatusLabels[status]}`);
    button.innerHTML = `
      <span class="claim-item-head">
        <span class="claim-id">${escapeHtml(claimId)}</span>
        <span class="claim-status-label">${claimStatusLabels[status]}</span>
      </span>
      <span class="claim-progress" role="progressbar" aria-label="${claimStatusLabels[status]}${progress == null ? "" : `: ${progress}%`}" aria-valuemin="0" aria-valuemax="100" ${progress == null ? "aria-valuetext=\"Processing\"" : `aria-valuenow="${progress}"`}>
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
  selectionLabel.textContent = `SELECTED · ${claim.claim_id}`;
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
  routeBadge.textContent = route.replaceAll("_", " ");
  routeBadge.className = `route-badge ${route === "automatic" ? "" : "review"}`;
  document.querySelector("#decision-value").textContent = (decision.coverage_decision || "undetermined").replaceAll("_", " ");
  document.querySelector("#decision-explanation").textContent = decision.explanation || "No explanation was saved for this decision.";
  document.querySelector("#fraud-risk").textContent = decision.fraud_risk || "unknown";
  document.querySelector("#fraud-score").textContent = store?.fraud?.score == null ? "Score unavailable" : `Score ${Number(store.fraud.score).toFixed(2)}`;
  document.querySelector("#confidence").textContent = decision.confidence == null ? "—" : `${Math.round(Number(decision.confidence) * 100)}%`;
  document.querySelector("#human-review").textContent = decision.needs_human_review == null ? (route === "automatic" ? "No" : "Yes") : (decision.needs_human_review ? "Yes" : "No");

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
  document.querySelector("#evidence-count").textContent = `${evidence.length} ITEM${evidence.length === 1 ? "" : "S"}`;
  const list = document.querySelector("#evidence-list");
  list.replaceChildren();
  for (const item of evidence) {
    const card = document.createElement("article");
    card.className = "evidence-card";
    card.innerHTML = `
      <div class="evidence-meta">
        <span class="evidence-id">${escapeHtml(item.evidence_id)}</span>
        <span class="source-tag">${escapeHtml(item.source_type)}</span>
      </div>
      <p>${escapeHtml(item.claim)}</p>
      <div class="evidence-foot"><span>${escapeHtml(item.source_ref || "source reference unavailable")}</span><span>${Math.round(Number(item.confidence || 0) * 100)}% conf.</span></div>`;
    list.append(card);
  }
}

function renderErrors(errors) {
  const panel = document.querySelector("#error-panel");
  panel.hidden = !errors?.length;
  if (!errors?.length) return;
  const entries = errors.flatMap((record) => record.errors || []);
  document.querySelector("#error-title").textContent = "This claim could not be completed";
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
  decisionButton.textContent = "Show decision JSON";
  evidenceButton.textContent = "Show evidences JSON";
}

function toggleJson(kind) {
  const viewer = document.querySelector("#json-viewer");
  const button = document.querySelector(kind === "decision" ? "#show-decision-json" : "#show-evidence-json");
  if (activeJsonKind === kind) {
    activeJsonKind = null;
    viewer.hidden = true;
    button.textContent = kind === "decision" ? "Show decision JSON" : "Show evidences JSON";
    return;
  }
  activeJsonKind = kind;
  document.querySelector("#json-content").textContent = JSON.stringify(activeJsonData[kind], null, 2);
  viewer.hidden = false;
  document.querySelector("#show-decision-json").textContent = kind === "decision" ? "Hide decision JSON" : "Show decision JSON";
  document.querySelector("#show-evidence-json").textContent = kind === "store" ? "Hide evidences JSON" : "Show evidences JSON";
}

function renderResults(result) {
  const store = result.evidence_stores?.[0];
  const decision = result.decisions?.[0];
  renderDecision(decision, store);
  renderEvidence(store);
  renderJsonFiles(decision, store);
  renderErrors(result.errors);
  if (result.status === "completed") setStatus("Claim processed successfully.", "success");
  else if (result.status === "completed_with_errors") setStatus("Processing finished with an issue. See the error details below.", "failure");
  else if (result.status === "failed") setStatus(result.stderr || "The claim run failed.", "failure");
  else if (!decision && !store && !result.errors?.length) setStatus("This claim has not been processed yet.", "info");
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
      ? "Standard claims"
      : item.dataset === "custom-test" ? "Missing attachment demo" : "Submitted claims";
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
    selectionLabel.textContent = "NO CLAIM SELECTED";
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
  setStatus("Working through source extraction, evidence aggregation, and adjudication…", "info");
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
    apiState.textContent = "connected";
    apiState.style.color = "#9ed0a2";
    await loadDatasets("synthetic-dataset");
  } catch (error) {
    apiState.textContent = "offline";
    setStatus(error.message, "failure");
  }
}

start();
