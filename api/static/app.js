const datasetSelect = document.querySelector("#dataset");
const claimList = document.querySelector("#claim-list");
const claimCount = document.querySelector("#claim-count");
const runButton = document.querySelector("#run-button");
const emptyState = document.querySelector("#empty-state");
const workspace = document.querySelector("#workspace");
const apiState = document.querySelector("#api-state");
const selectionLabel = document.querySelector("#selection-label");
let activeClaimId = null;
let activeClaim = null;
let claimStatuses = {};
let activeJsonKind = null;
let activeJsonData = null;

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

function renderClaimQueue(claimIds) {
  claimCount.textContent = String(claimIds.length).padStart(2, "0");
  claimList.replaceChildren();
  for (const claimId of claimIds) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "claim-item";
    button.setAttribute("aria-current", String(claimId === activeClaimId));
    const status = claimStatuses[claimId];
    button.innerHTML = `<span class="claim-id">${escapeHtml(claimId)}</span><span class="claim-state ${status || ""}"></span>`;
    button.addEventListener("click", () => selectClaim(claimId));
    claimList.append(button);
  }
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
    const state = results.errors?.length ? "failed" : results.decisions?.length ? "done" : "";
    claimStatuses[claimId] = state;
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
      return [claimId, result.errors?.length ? "failed" : result.decisions?.length ? "done" : ""];
    } catch {
      return [claimId, ""];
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
  setStatus("Working through source extraction, evidence aggregation, and adjudication…", "info");
  document.querySelector("#error-panel").hidden = true;
  try {
    const result = await requestJson("/runs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dataset: datasetSelect.value, claim_id: activeClaimId }),
    });
    renderResults(result);
    const state = result.errors?.length ? "failed" : result.decisions?.length ? "done" : "";
    claimStatuses[activeClaimId] = state;
    renderClaimQueue((await requestJson("/datasets")).find((entry) => entry.dataset === datasetSelect.value)?.claim_ids || []);
  } catch (error) {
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
  loadClaimQueue().catch((error) => setStatus(error.message, "failure"));
});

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
