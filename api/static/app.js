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
let activeClaimId = null;
let activeClaim = null;
let claimStatuses = {};
let activeJsonKind = null;
let activeJsonData = null;
let allClaimIds = [];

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

const claimStatusLabels = {
  ready: "Not started",
  "in-progress": "In progress",
  review: "Under review",
  done: "Complete",
  attention: "Needs attention",
};

function renderHomeDashboard(claimIds, visibleClaimIds) {
  const reviewCount = claimIds.filter((id) => claimStatuses[id] === "review").length;
  const completeCount = claimIds.filter((id) => claimStatuses[id] === "done").length;
  document.querySelector("#home-total").textContent = String(claimIds.length).padStart(2, "0");
  document.querySelector("#home-review-count").textContent = String(reviewCount).padStart(2, "0");
  document.querySelector("#home-complete-count").textContent = String(completeCount).padStart(2, "0");
  document.querySelector("#home-queue-note").textContent = claimSearch.value.trim()
    ? `${visibleClaimIds.length} of ${claimIds.length} matching`
    : `${claimIds.length} case${claimIds.length === 1 ? "" : "s"} · select one to inspect`;
  document.querySelector("#home-no-results").hidden = !claimSearch.value.trim() || visibleClaimIds.length > 0;
  homeClaimList.replaceChildren();

  for (const claimId of visibleClaimIds) {
    const status = claimStatuses[claimId] || "ready";
    const card = document.createElement("button");
    card.type = "button";
    card.className = `home-claim-card ${status}`;
    card.setAttribute("aria-label", `Open ${claimId}, ${claimStatusLabels[status]}`);
    card.innerHTML = `
      <span class="home-card-top"><span class="home-card-id">${escapeHtml(claimId)}</span><span class="home-status-pill">${claimStatusLabels[status]}</span></span>
      <span class="home-card-caption">${status === "review" ? "Decision needs a human review" : status === "in-progress" ? "Evidence and decision are being prepared" : status === "done" ? "Decision is ready to view" : status === "attention" ? "Processing needs attention" : "Ready to begin claim processing"}</span>
      <span class="home-progress-track" aria-hidden="true"><span class="home-progress-fill"></span></span>
      <span class="home-card-foot"><span>${status === "done" ? "DECISION READY" : status === "review" ? "REVIEW PENDING" : status === "in-progress" ? "PROCESSING" : status === "attention" ? "ACTION NEEDED" : "AWAITING INTAKE"}</span><span class="home-card-arrow">↗</span></span>`;
    card.addEventListener("click", () => selectClaim(claimId));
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
    const status = claimStatuses[claimId] || "ready";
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
  renderHomeDashboard(allClaimIds, visibleClaimIds);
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

async function selectClaim(claimId) {
  activeClaimId = claimId;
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
      requestJson(`/datasets/${datasetSelect.value}/claims/${encodeURIComponent(claimId)}`),
      requestJson(`/results?dataset=${encodeURIComponent(datasetSelect.value)}&claim_id=${encodeURIComponent(claimId)}`),
    ]);
    activeClaim = claim;
    renderClaimSummary(claim);
    renderResults(results);
    claimStatuses[claimId] = claimStatusFromResult(results);
    renderClaimQueue((await requestJson("/datasets")).find((entry) => entry.dataset === datasetSelect.value)?.claim_ids || []);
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
    option.textContent = item.dataset === "synthetic-dataset" ? "Standard claims" : "Missing attachment demo";
    datasetSelect.append(option);
  }
  if (selectedDataset && datasets.some((item) => item.dataset === selectedDataset)) {
    datasetSelect.value = selectedDataset;
  }
  await loadClaimQueue();
}

async function loadClaimQueue() {
  const datasets = await requestJson("/datasets");
  const dataset = datasets.find((item) => item.dataset === datasetSelect.value);
  const claimIds = dataset?.claim_ids || [];
  claimStatuses = {};
  const existing = await Promise.all(claimIds.map(async (claimId) => {
    try {
      const result = await requestJson(`/results?dataset=${encodeURIComponent(datasetSelect.value)}&claim_id=${encodeURIComponent(claimId)}`);
      return [claimId, claimStatusFromResult(result)];
    } catch {
      return [claimId, "ready"];
    }
  }));
  claimStatuses = Object.fromEntries(existing);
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
  setBusy(true);
  claimStatuses[activeClaimId] = "in-progress";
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
    claimStatuses[activeClaimId] = claimStatusFromResult(result);
    renderClaimQueue((await requestJson("/datasets")).find((entry) => entry.dataset === datasetSelect.value)?.claim_ids || []);
  } catch (error) {
    claimStatuses[activeClaimId] = "attention";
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
