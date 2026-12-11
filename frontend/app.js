const $ = (id) => document.getElementById(id);
const dataUrl = new URL("../data/", import.meta.url);
const money = new Intl.NumberFormat("en-IE", { style: "currency", currency: "EUR", maximumFractionDigits: 2 });
const labels = {
  covered: "Covered", not_covered: "Not covered", review: "Needs review",
  low: "Low", medium: "Medium", high: "High", unknown: "Unknown",
  automatic: "Automatic decision", human_review: "Human review", fraud_review: "Fraud review",
};
const sourceLabels = { form: "Claim form", pdf: "Document", image: "Image", audio: "Audio", contract: "Policy" };
const records = new Map();
const clauses = new Map();
let selectedId;
let service;

function html(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[character]);
}

function badge(value) {
  return `<span class="badge ${html(value)}">${html(labels[value] ?? value)}</span>`;
}

function outcome(result) {
  return result.route === "automatic" ? result.coverage_decision : "review";
}

function list(items, empty) {
  return items.length ? `<ul>${items.map((item) => `<li>${item}</li>`).join("")}</ul>` : `<p>${html(empty)}</p>`;
}

function showNotice(message) {
  $("notice").textContent = message;
  $("notice").hidden = !message;
}

function renderQueue() {
  const all = [...records.values()];
  const counts = [
    ["Total claims", all.length, "▤", ""],
    ["Covered", all.filter(({ result }) => outcome(result) === "covered").length, "✓", "green"],
    ["Needs review", all.filter(({ result }) => outcome(result) === "review").length, "◷", "amber"],
    ["Not covered", all.filter(({ result }) => outcome(result) === "not_covered").length, "×", "red"],
  ];
  $("stats").innerHTML = counts.map(([label, count, icon, color]) =>
    `<article class="stat"><span class="stat-icon ${color}" aria-hidden="true">${icon}</span><p>${label}</p><strong>${count}</strong></article>`
  ).join("");
  const query = $("search").value.trim().toLowerCase();
  const status = $("status-filter").value;
  const visible = all.filter(({ claim, result }) =>
    [claim.claim_id, claim.policy_id, claim.incident?.type, claim.incident?.description]
      .some((field) => field?.toLowerCase().replaceAll("_", " ").includes(query)) &&
    (!status || outcome(result) === status)
  );
  $("queue-count").textContent = `${visible.length} of ${all.length} claims`;
  $("claim-rows").innerHTML = visible.map(({ claim, result, fixture }) => `
    <tr class="${selectedId === claim.claim_id ? "selected" : ""}">
      <td><button class="claim-link" type="button" data-claim="${html(claim.claim_id)}" aria-controls="detail">${html(claim.claim_id)}</button>
        <small>${html(claim.incident?.type?.replaceAll("_", " ") ?? "Auto claim")} · ${html(fixture)}</small></td>
      <td>${html(claim.incident?.date ?? "—")}</td>
      <td>${claim.estimated_amount_eur == null ? "—" : money.format(claim.estimated_amount_eur)}</td>
      <td>${badge(result.fraud_risk)}</td>
      <td>${badge(outcome(result))}</td>
      <td aria-hidden="true">›</td>
    </tr>`).join("") || '<tr><td colspan="6">No matching claims.</td></tr>';
}

function renderDetail() {
  const detail = $("detail");
  const entry = records.get(selectedId);
  detail.hidden = !entry;
  if (!entry) return;
  const { claim, result, store, fixture, base, uploads } = entry;
  const attachments = (claim.attachments ?? []).map((path) =>
    `<a target="_blank" rel="noopener" href="${html(new URL(path, base).href)}">${html(path.split("/").at(-1))}</a>`
  );
  if (uploads) attachments.push(...uploads.map(html));
  const evidence = (store?.evidences ?? []).map((item) =>
    `${html(item.claim)}<small class="source">${html(sourceLabels[item.source_type])} · ${html(item.evidence_id)}${result.evidence_citations?.includes(item.evidence_id) ? " · Cited in decision" : ""}${item.source_ref ? ` · ${html(item.source_ref)}` : ""}</small>`
  );
  const citations = result.required_citations.map((id) =>
    clauses.has(id) ? `<a href="#policy/${html(id)}">${html(clauses.get(id).title)}</a>` : html(id)
  );
  const signals = (store?.fraud.signals ?? []).map(html);
  const issues = (store?.consistency.issues ?? []).map(html);
  detail.innerHTML = `
    <div class="panel-heading"><div><h2>${html(claim.claim_id)}</h2><p>${html(claim.incident?.description ?? "Imported analysis result")}</p></div>${badge(outcome(result))}</div>
    <div class="detail-body">
      <article class="detail-card"><h3>Decision</h3><p>${html(labels[result.route])} · ${html(fixture)}${claim.policy_id ? ` · ${html(claim.policy_id)}` : ""}</p>
        ${result.explanation ? `<p>${html(result.explanation)}</p>` : ""}
        ${result.eligible_amount_eur != null ? `<p>Eligible amount after deductible · ${money.format(result.eligible_amount_eur)}</p>` : ""}</article>
      <article class="detail-card"><h3>Fraud risk</h3><p>${badge(result.fraud_risk)}${store ? ` · Score ${Math.round(store.fraud.score * 100)} / 100` : ""}</p>
        ${list(signals, "No fraud signals supplied.")}</article>
      <article class="detail-card"><h3>Evidence</h3>${list(evidence, "No structured evidence supplied.")}</article>
      <article class="detail-card"><h3>Policy clauses</h3>${list(citations, "No policy citations supplied.")}
        ${result.policy_note ? `<p><strong>Groq policy note</strong> · ${html(result.policy_note.citations.join(", "))}<br>${html(result.policy_note.explanation)}</p>` : ""}
        ${result.provider_notice ? `<p>${html(result.provider_notice)}</p>` : ""}</article>
      <article class="detail-card"><h3>Source documents</h3>${list(attachments, "No source files supplied.")}</article>
      <article class="detail-card"><h3>Consistency check</h3>
        ${store ? `<p>${html(store.consistency.status)}</p>` : ""}${list(issues, store ? "No issues recorded." : "No consistency check supplied.")}</article>
    </div>`;
}

function route() {
  const [page, clause] = location.hash.slice(1).split("/");
  const policy = page === "policy";
  $("claims-view").hidden = policy;
  $("policy-view").hidden = !policy;
  $("breadcrumb").textContent = policy ? "Policy library" : "Claims overview";
  document.querySelectorAll("[data-nav]").forEach((link) => {
    if (link.dataset.nav === (policy ? "policy" : "claims")) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  if (policy && clause) $(clause)?.scrollIntoView({ block: "nearest" });
}

async function read(path, type = "json") {
  const response = await fetch(new URL(path, dataUrl));
  if (!response.ok) throw new Error(`Could not load ${path}.`);
  return response[type]();
}

function isStringList(value) {
  return Array.isArray(value) && value.every((item) => typeof item === "string");
}

function isScore(value) {
  return Number.isFinite(value) && value >= 0 && value <= 1;
}

function validateStore(store) {
  return store?.domain === "auto" && Array.isArray(store.evidences) && store.evidences.every((item) =>
    item && typeof item.evidence_id === "string" && /^ev-[a-z0-9-]+$/.test(item.evidence_id) &&
    Object.hasOwn(sourceLabels, item.source_type) && typeof item.claim === "string" && isScore(item.confidence) &&
    (item.source_ref === undefined || typeof item.source_ref === "string")
  ) && isScore(store.fraud?.score) && isStringList(store.fraud.signals) &&
    ["consistent", "ambiguous", "inconsistent"].includes(store.consistency?.status) && isStringList(store.consistency.issues);
}

function validateImport(payload, replaceExisting = false) {
  const { result, evidence_store: store } = payload ?? {};
  if (typeof result?.claim_id !== "string" || !result.claim_id.trim() ||
     !["covered", "not_covered", "undetermined"].includes(result.coverage_decision) ||
     !["automatic", "human_review", "fraud_review"].includes(result.route) ||
     (result.route === "automatic" && result.coverage_decision === "undetermined") ||
     !["low", "medium", "high", "unknown"].includes(result.fraud_risk) ||
     !isStringList(result.required_citations) ||
     (result.explanation !== undefined && typeof result.explanation !== "string") ||
     (result.policy_note !== undefined && (typeof result.policy_note?.explanation !== "string" ||
       !isStringList(result.policy_note?.citations)))) {
    throw new Error("The file must contain a valid result object with a claim ID, coverage decision, route, fraud risk and citations.");
  }
  if (!validateStore(store) || store.claim_id !== result.claim_id) {
    throw new Error("Provide a valid evidence_store object with the same claim ID as the result.");
  }
  if (!replaceExisting && records.has(result.claim_id)) throw new Error("A result with this claim ID is already open.");
  return { claim: { claim_id: result.claim_id }, result, store, fixture: "Imported result" };
}

async function checkService() {
  try {
    const response = await fetch("/api/health", { cache: "no-store", signal: AbortSignal.timeout(4000) });
    service = response.ok ? await response.json() : null;
    if (service?.service !== "vericlaim") service = null;
  } catch {
    service = null;
  }
  $("connection").textContent = !service ? "Analysis service unavailable" :
    service.gemini_configured ? "Analysis service connected" : "Connected · Gemini unconfigured";
}

const uploadDialog = $("upload-dialog");
const uploadForm = $("upload-form");
const uploadStatus = $("upload-status");

$("upload-button").addEventListener("click", async () => {
  uploadStatus.textContent = "";
  uploadDialog.showModal();
  await checkService();
  if (!service) uploadStatus.textContent = "Open this dashboard through FastAPI to analyze a claim.";
});
$("load-example").addEventListener("click", async () => {
  const button = $("load-example");
  button.disabled = true;
  $("submit-upload").disabled = true;
  try {
    await checkService();
    const samples = [
      ["claim_file", ["claim.json"]], ["estimate", ["repair-estimate.txt"]],
      ["photos", service?.gemini_configured ? ["vehicle-left-side.png", "vehicle-damage-closeup.png"] : []],
    ];
    const inputs = await Promise.all(samples.map(async ([name, filenames]) => {
      const transfer = new DataTransfer();
      for (const filename of filenames) {
        const response = await fetch(new URL(`upload-demo/${filename}`, dataUrl));
        if (!response.ok) throw new Error(`Could not load ${filename}.`);
        const blob = await response.blob();
        transfer.items.add(new File([blob], filename, { type: blob.type }));
      }
      return [name, transfer.files];
    }));
    for (const [name, files] of inputs) uploadForm.elements[name].files = files;
    uploadStatus.textContent = !service ? "Example loaded. Start FastAPI to analyze it." :
      service.gemini_configured ? "Example files loaded." : "Example form and estimate loaded. Configure Gemini to include photos.";
  } catch (error) {
    uploadStatus.textContent = error.message;
  } finally {
    button.disabled = false;
    $("submit-upload").disabled = false;
  }
});
$("close-upload").addEventListener("click", () => uploadDialog.close());
uploadDialog.addEventListener("cancel", (event) => {
  if ($("submit-upload").disabled) event.preventDefault();
});
uploadForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const files = new FormData(uploadForm);
  if (uploadForm.elements.photos.files.length > 3) {
    uploadStatus.textContent = "Choose up to three photos.";
    return;
  }
  for (const name of ["estimate", "photos"]) {
    if (!files.get(name)?.name) files.delete(name);
  }
  $("submit-upload").disabled = true;
  $("close-upload").disabled = true;
  $("load-example").disabled = true;
  uploadStatus.textContent = "Analyzing claim…";
  try {
    const response = await fetch("/api/claims/analyze", { method: "POST", body: files });
    const payload = await response.json().catch(() => null);
    if (!response.ok) {
      throw new Error(typeof payload?.detail === "string" ? payload.detail :
        "Analysis failed. Open the dashboard from the FastAPI server and try again.");
    }
    const entry = validateImport(payload, true);
    entry.claim = payload.claim;
    entry.fixture = "Analyzed claim";
    entry.uploads = [...files.values()].map((file) => file.name);
    records.set(entry.claim.claim_id, entry);
    selectedId = entry.claim.claim_id;
    $("search").value = "";
    $("status-filter").value = "";
    renderQueue();
    renderDetail();
    uploadForm.reset();
    uploadDialog.close();
    showNotice(`Analysis complete for ${selectedId}.`);
    $("detail").focus();
  } catch (error) {
    uploadStatus.textContent = error.message;
  } finally {
    $("submit-upload").disabled = false;
    $("close-upload").disabled = false;
    $("load-example").disabled = false;
  }
});

$("import-button").addEventListener("click", () => $("import-file").click());
$("import-file").addEventListener("change", async ({ target }) => {
  const file = target.files[0];
  if (!file) return;
  target.value = "";
  try {
    const entry = validateImport(JSON.parse(await file.text()));
    records.set(entry.claim.claim_id, entry);
    selectedId = entry.claim.claim_id;
    $("search").value = "";
    $("status-filter").value = "";
    renderQueue();
    renderDetail();
    showNotice(`Opened ${selectedId}. Imported results are kept until the page reloads.`);
  } catch (error) {
    showNotice(error instanceof SyntaxError ? "This file contains invalid JSON." : error.message);
  }
});
$("search").addEventListener("input", renderQueue);
$("status-filter").addEventListener("change", renderQueue);
$("claim-rows").addEventListener("click", ({ target }) => {
  const button = target.closest("[data-claim]");
  if (!button) return;
  selectedId = button.dataset.claim;
  renderQueue();
  renderDetail();
  $("detail").focus();
});
window.addEventListener("hashchange", route);

async function start() {
  route();
  try {
    const [claims, expected, sample, demoStore, policy] = await Promise.all([
      read("synthetic-dataset/claims.json"), read("synthetic-dataset/expected-results.json"),
      read("sample-claim/claim.json"), read("sample-claim/expected-evidence-store.json"),
      read("synthetic-dataset/contracts/auto-policy-synthetic.md", "text"),
    ]);
    for (const [, id, title, description] of policy.matchAll(/^## Clause (C-\d+) - (.+)\r?\n\s*([^\r\n]+)/gm)) {
      clauses.set(id, { title: `${id} · ${title}`, description: description.replaceAll(String.fromCharCode(96), "") });
    }
    $("policy-clauses").innerHTML = Array.from(clauses, ([id, clause]) =>
      `<article id="${id}"><h3>${html(clause.title)}</h3><p>${html(clause.description)}</p></article>`
    ).join("");
    for (const claim of claims) {
      const result = expected.find((item) => item.claim_id === claim.claim_id);
      if (records.has(claim.claim_id)) continue;
      records.set(claim.claim_id, { claim, result, fixture: "Expected synthetic outcome", base: new URL("synthetic-dataset/", dataUrl) });
    }
    const demoClaim = {
      ...sample,
      policy_id: sample.policy.policy_id,
      estimated_amount_eur: sample.incident.estimated_amount_eur,
      attachments: sample.attachments.map(({ path }) => path),
    };
    const result = {
      coverage_decision: "covered", route: "automatic", fraud_risk: "low", required_citations: ["C-01", "C-05"],
      explanation: "The example EvidenceStore records active collision coverage and consistent evidence.",
    };
    if (!records.has(demoClaim.claim_id)) records.set(demoClaim.claim_id, {
      claim: demoClaim, result, store: demoStore, fixture: "Illustrative demo decision", base: new URL("sample-claim/", dataUrl),
    });
    if (!selectedId) selectedId = demoClaim.claim_id;
  } catch (error) {
    showNotice(error.message);
  }
  renderQueue();
  renderDetail();
  route();
}

start();
checkService();
