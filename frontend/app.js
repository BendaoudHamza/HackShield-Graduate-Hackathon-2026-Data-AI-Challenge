import { renderThresholdSweepChart, renderVisionApChart } from "/charts.js";
import {
  LIMIT_PHRASE,
  DECISION_LABELS,
  REVIEW_LABELS,
  DAMAGE_TYPE_LABELS,
  CONSISTENCY_LABELS,
  SOURCE_TYPE_LABELS,
  CLAUSE_FR,
  riskBand,
  riskLevel,
  fmtEUR,
  fmtDateFR,
  fmtDateTimeFR,
  fmtRelative,
  translateSignal,
  translateIssue,
  translateCounterfactual,
  translateExplanation,
  translateEvidenceClaim,
  translateLetter,
  parseLetterParts,
} from "/i18n.js";

const state = {
  view: "queue",
  claims: [],
  filter: "all",
  search: "",
  selectedClaimId: null,
  selectedDetail: null,
  detailCache: new Map(),
  activeTab: "justification",
  showYoloOverlays: true,
  stagedImages: [],
  stagedDocs: [],
  dupRunCount: 0,
  executionMode: "offline",
  modeUserChosen: false,
  llmModel: "qwen3.5:2b",
  wizardStep: 1,
  pendingAction: null,
  metricsLoading: false,
  allowInvalidDemoSubmit: false,
  detailAbort: null,
  lastFocus: null,
  historyOpen: (() => {
    try {
      const saved = window.localStorage.getItem("vericlaim-history-open");
      if (saved !== null) return saved === "1";
    } catch {
      /* stockage indisponible */
    }
    return window.innerWidth > 1180;
  })(),
};

const REVIEW_ACTIONS = [
  { id: "approve_covered", label: "Approuver (couvert)", cls: "act-approve" },
  { id: "reject_not_covered", label: "Refuser (non couvert)", cls: "act-reject" },
  { id: "request_documents", label: "Demander des documents", cls: "act-docs" },
  { id: "escalate_siu", label: "Escalader (SIU)", cls: "act-siu" },
];

const RECOMMENDED_BY_DECISION = {
  covered: "approve_covered",
  not_covered: "reject_not_covered",
  human_review: "request_documents",
  fraud_review: "escalate_siu",
};

const ROUTE_LABELS = {
  automatic: "Automatique",
  human_review: "Revue humaine",
  fraud_review: "Revue fraude",
};

const ERROR_STATE_INFO = {
  invalid_input: {
    title: "Saisie invalide",
    body: "Des champs obligatoires sont manquants ou mal formés. Le dossier part en revue manuelle sans décision automatique.",
  },
  low_quality: {
    title: "Qualité insuffisante",
    body: "Une pièce jointe est illisible (image floue ou inexploitable). Il faut resoumettre un fichier net ; en attendant, le dossier reste en revue.",
  },
  extraction_failed: {
    title: "Lecture impossible",
    body: "Le montant, la zone ou la date n'ont pas pu être lus dans une pièce. Une revue manuelle est requise avant toute décision.",
  },
  citation_invalid: {
    title: "Citations invalides",
    body: "Les références citées ne correspondent pas aux preuves du dossier. La décision automatique est suspendue et part en revue.",
  },
  needs_human_review: {
    title: "Revue humaine requise",
    body: "Des signaux de risque ou une ambiguïté entre les pièces exigent l'avis d'un gestionnaire avant tout règlement.",
  },
};

function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function showToast(message, isError = false) {
  const toast = document.getElementById("toast");
  toast.setAttribute("role", isError ? "alert" : "status");
  toast.textContent = message;
  toast.classList.toggle("error", Boolean(isError));
  toast.classList.add("visible");
  window.clearTimeout(showToast._timer);
  showToast._timer = window.setTimeout(() => toast.classList.remove("visible"), isError ? 6000 : 3200);
}

async function apiJson(url, options = {}) {
  const { timeoutMs = 30000, ...fetchOptions } = options;
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  let resp;
  try {
    resp = await fetch(url, { ...fetchOptions, signal: controller.signal });
  } catch (err) {
    if (err?.name === "AbortError") throw new Error("Le service met trop de temps à répondre. Vérifiez qu'il est démarré, puis réessayez.");
    throw new Error("Service injoignable. Vérifiez que le serveur VeriClaim est démarré, puis réessayez.");
  } finally {
    window.clearTimeout(timer);
  }
  if (!resp.ok) {
    let detail = "";
    try {
      const body = await resp.json();
      detail = body?.detail || "";
    } catch {
      detail = await resp.text().catch(() => "");
    }
    if (resp.status === 404) throw new Error(detail ? `Élément introuvable : ${detail}` : "Élément introuvable.");
    if (resp.status === 413) throw new Error("Fichier trop lourd : la taille maximale autorisée est dépassée.");
    if (resp.status === 400) throw new Error(detail ? `Demande refusée : ${detail}` : "Demande refusée par le service.");
    throw new Error(detail || `Le service a renvoyé une erreur (${resp.status}).`);
  }
  return resp.json();
}

function fmtLatency(ms) {
  if (ms === null || ms === undefined || Number.isNaN(Number(ms))) return "-";
  const value = Number(ms);
  return value >= 1000 ? `${(value / 1000).toFixed(1).replace(".", ",")} s` : `${value.toFixed(1).replace(".", ",")} ms`;
}

function riskDotClass(score) {
  return riskBand(score).cls;
}

function pctFr(value, digits = 1) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "-";
  return `${(Number(value) * 100).toFixed(digits).replace(".", ",")} %`;
}

function decisionIcon(key) {
  const paths = {
    covered: '<path d="M5 12.5l4.5 4.5L19 7.5" stroke="currentColor" stroke-width="2.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
    not_covered: '<path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/>',
    human_review: '<path d="M12 5v7" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/><circle cx="12" cy="17" r="1.4" fill="currentColor"/>',
    fraud_review: '<path d="M12 4L4 20h16L12 4z" stroke="currentColor" stroke-width="2" fill="none" stroke-linejoin="round"/><path d="M12 10v4" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><circle cx="12" cy="17" r="0.8" fill="currentColor"/>',
  };
  return `<svg viewBox="0 0 24 24" aria-hidden="true">${paths[key] || paths.human_review}</svg>`;
}

/* -------------------- Santé, mode et pied de page -------------------- */

function updateModeToggleUi() {
  document.getElementById("mode-btn-offline")?.classList.toggle("active", state.executionMode === "offline");
  document.getElementById("mode-btn-live")?.classList.toggle("active", state.executionMode === "live");
  const status = document.getElementById("demo-status");
  if (status) {
    status.textContent =
      state.executionMode === "live"
        ? `LLM en direct (${state.llmModel})`
        : "Mode hors ligne";
  }
  const note = document.getElementById("demo-mode-note");
  if (note) {
    note.textContent =
      state.executionMode === "live"
        ? `LLM en direct : les lettres sont rédigées par le modèle local (${state.llmModel}).`
        : "Hors ligne : règles déterministes locales, aucune donnée envoyée à un service externe.";
  }
}

function setExecutionMode(mode, userInitiated = false) {
  state.executionMode = mode === "live" ? "live" : "offline";
  if (userInitiated) state.modeUserChosen = true;
  updateModeToggleUi();
}

async function loadHealth() {
  try {
    const h = await apiJson("/api/health", { timeoutMs: 4000 });
    state.llmModel = h.llm_model || "qwen3.5:2b";
    if (!state.modeUserChosen) {
      setExecutionMode(h.ollama_reachable && !h.offline_mode ? "live" : "offline", false);
    } else {
      updateModeToggleUi();
    }
  } catch {
    updateModeToggleUi();
  }
}

/* -------------------- Navigation et tiroir démo -------------------- */

function switchView(viewName) {
  state.view = viewName;
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === viewName);
  });
  document.getElementById("view-queue").hidden = viewName !== "queue";
  document.getElementById("view-submit").hidden = viewName !== "submit";
  document.getElementById("view-metrics").hidden = viewName !== "metrics";
  if (viewName === "metrics") loadMetricsDashboard();
}

/* Historique des dossiers : masqué par défaut, bouton pour l'afficher. */
function applyHistoryVisibility() {
  document.getElementById("view-queue")?.classList.toggle("collapsed", !state.historyOpen);
  document.querySelectorAll(".history-toggle").forEach((btn) => {
    btn.setAttribute("aria-expanded", String(state.historyOpen));
    if (!btn.classList.contains("icon-btn")) {
      btn.hidden = state.historyOpen;
      btn.textContent = "Afficher les dossiers";
    }
  });
}

function toggleHistory() {
  state.historyOpen = !state.historyOpen;
  try {
    window.localStorage.setItem("vericlaim-history-open", state.historyOpen ? "1" : "0");
  } catch {
    /* stockage indisponible : le choix reste en mémoire pour la session */
  }
  applyHistoryVisibility();
}

function bindHistoryToggles(root = document) {
  if (!root) return;
  root.querySelectorAll(".history-toggle").forEach((btn) => {
    if (btn.dataset.historyBound) return;
    btn.dataset.historyBound = "1";
    btn.addEventListener("click", (event) => {
      event.stopPropagation();
      toggleHistory();
    });
  });
}

function setDemoOpen(open) {
  const drawer = document.getElementById("demo-drawer");
  const scrim = document.getElementById("demo-scrim");
  if (open) state.lastFocus = document.activeElement;
  drawer.hidden = !open;
  scrim.hidden = !open;
  if (open) document.getElementById("btn-close-demo")?.focus();
  else state.lastFocus?.focus?.();
}

/* -------------------- Liste des dossiers -------------------- */

function priorityOf(c) {
  if (c.decision === "fraud_review") return 0;
  if (c.decision === "human_review" || c.review_status === "pending_review") return 1;
  return 2;
}

function getFilteredClaims() {
  const q = state.search.trim().toLowerCase();
  const filtered = state.claims.filter((c) => {
    if (state.filter === "pending" && c.review_status !== "pending_review") return false;
    if (["fraud_review", "covered", "not_covered"].includes(state.filter) && c.decision !== state.filter) return false;
    if (!q) return true;
    const cached = state.detailCache.get(c.claim_id);
    const policyId = c.policy_id || cached?.claim?.policy_id || "";
    const typeLabel = DAMAGE_TYPE_LABELS[cached?.claim?.incident?.type] || "";
    return (
      String(c.claim_id).toLowerCase().includes(q) ||
      String(policyId).toLowerCase().includes(q) ||
      typeLabel.toLowerCase().includes(q)
    );
  });
  return filtered.sort((a, b) => {
    const p = priorityOf(a) - priorityOf(b);
    if (p !== 0) return p;
    return String(b.updated_at || "").localeCompare(String(a.updated_at || ""));
  });
}

function updateFilterCounts() {
  const counts = {
    all: state.claims.length,
    pending: state.claims.filter((c) => c.review_status === "pending_review").length,
    fraud_review: state.claims.filter((c) => c.decision === "fraud_review").length,
    covered: state.claims.filter((c) => c.decision === "covered").length,
    not_covered: state.claims.filter((c) => c.decision === "not_covered").length,
  };
  document.querySelectorAll("[data-count-for]").forEach((el) => {
    el.textContent = String(counts[el.dataset.countFor] ?? 0);
  });
  const navCount = document.getElementById("nav-queue-count");
  if (navCount) navCount.textContent = String(state.claims.length);
}

function renderClaimList() {
  const listEl = document.getElementById("claim-list");
  updateFilterCounts();
  if (state.claims.length === 0) {
    listEl.innerHTML = `
      <div class="list-empty">
        <p>Aucun dossier pour le moment.</p>
        <button type="button" class="btn btn-secondary" data-action="open-demo">Charger les dossiers d'exemple</button>
      </div>`;
    listEl.querySelector('[data-action="open-demo"]')?.addEventListener("click", () => setDemoOpen(true));
    return;
  }
  const filtered = getFilteredClaims();
  if (filtered.length === 0) {
    listEl.innerHTML = `
      <div class="list-empty">
        <p>Aucun dossier ne correspond à ce filtre ou à cette recherche.</p>
        <button type="button" class="btn btn-secondary" data-action="reset-filter">Afficher tous les dossiers</button>
      </div>`;
    listEl.querySelector('[data-action="reset-filter"]')?.addEventListener("click", () => {
      state.filter = "all";
      state.search = "";
      const searchEl = document.getElementById("queue-search");
      if (searchEl) searchEl.value = "";
      document.querySelectorAll("#queue-filters .filter-seg-btn").forEach((b) => b.classList.toggle("active", b.dataset.filter === "all"));
      renderClaimList();
    });
    return;
  }

  listEl.innerHTML = filtered
    .map((c) => {
      const selected = c.claim_id === state.selectedClaimId ? "selected" : "";
      const decKey = String(c.decision || "human_review").toLowerCase();
      const cached = state.detailCache.get(c.claim_id);
      const typeLabel = DAMAGE_TYPE_LABELS[cached?.claim?.incident?.type] || "";
      const amount = fmtEUR(c.eligible_amount_eur);
      const amountHtml =
        amount !== null
          ? `<span class="tabular">${esc(amount)}</span>`
          : decKey === "covered"
            ? "<span>Indemnité à calculer</span>"
            : "<span>Non applicable</span>";
      const level = riskLevel(c.fraud_score);
      return `
        <button type="button" class="ledger-row ${selected}" data-claim-id="${esc(c.claim_id)}" role="option" aria-selected="${c.claim_id === state.selectedClaimId}">
          <div class="ledger-top">
            <span class="ledger-id">${esc(c.claim_id)}</span>
            <span class="status-label status-${esc(decKey)}"><span class="status-dot" aria-hidden="true"></span>${esc(DECISION_LABELS[decKey] || decKey)}</span>
          </div>
          <div class="ledger-mid">
            <span>${esc(c.policy_id ? `Police ${c.policy_id}` : typeLabel || "Dossier")}</span>
            <span class="risk-chip"><span class="risk-dot ${riskDotClass(c.fraud_score)}" aria-hidden="true"></span>Risque ${esc(level)}</span>
          </div>
          <div class="ledger-sub">
            <span>${amountHtml}</span>
            <span>${esc(fmtRelative(c.updated_at))}</span>
          </div>
        </button>`;
    })
    .join("");

  listEl.querySelectorAll(".ledger-row").forEach((btn) => {
    btn.addEventListener("click", () => selectClaim(btn.dataset.claimId));
  });
}

function renderEmptyDetail() {
  const detailEl = document.getElementById("claim-detail");
  detailEl.innerHTML = `
    <div class="empty-state">
      <button type="button" class="btn-ghost history-toggle" aria-expanded="${state.historyOpen}">Afficher l'historique</button>
      <h2>Aucun dossier</h2>
      <p>Chargez les dossiers d'exemple depuis le mode démo, ou créez une nouvelle déclaration.</p>
      <button type="button" class="btn btn-secondary" id="btn-open-demo-empty">Ouvrir le mode démo</button>
      <button type="button" class="btn btn-primary" id="btn-goto-submit-empty">Nouvelle déclaration</button>
    </div>`;
  bindHistoryToggles(detailEl);
  applyHistoryVisibility();
  document.getElementById("btn-open-demo-empty")?.addEventListener("click", () => setDemoOpen(true));
  document.getElementById("btn-goto-submit-empty")?.addEventListener("click", () => switchView("submit"));
}

async function loadClaims(preferSelectId = null) {
  const listEl = document.getElementById("claim-list");
  if (listEl && state.claims.length === 0) {
    listEl.innerHTML = `<div class="skeleton-list" aria-hidden="true"><div class="skeleton-row"></div><div class="skeleton-row"></div><div class="skeleton-row"></div></div><span class="visually-hidden" role="status">Chargement des dossiers…</span>`;
  }
  try {
    state.claims = await apiJson("/api/claims");
    updateFilterCounts();
    renderClaimList();
    if (preferSelectId) {
      await selectClaim(preferSelectId);
    } else if (state.selectedClaimId && state.claims.some((c) => c.claim_id === state.selectedClaimId)) {
      await selectClaim(state.selectedClaimId);
    } else if (state.claims.length > 0) {
      const top = getFilteredClaims()[0] || state.claims[0];
      await selectClaim(top.claim_id);
    } else {
      state.selectedClaimId = null;
      state.selectedDetail = null;
      renderEmptyDetail();
    }
  } catch (err) {
    if (listEl) {
      listEl.innerHTML = `
        <div class="error-state">
          <h2>Liste impossible à charger</h2>
          <p>${esc(err.message)}</p>
          <button type="button" class="btn btn-secondary" id="btn-retry-claims">Réessayer</button>
        </div>`;
      document.getElementById("btn-retry-claims")?.addEventListener("click", () => loadClaims());
    }
    const detailEl = document.getElementById("claim-detail");
    if (detailEl) {
      detailEl.innerHTML = `
        <div class="error-state">
          <button type="button" class="btn-ghost history-toggle" aria-expanded="${state.historyOpen}">Afficher l'historique</button>
          <h2>Dossiers inaccessibles</h2>
          <p>${esc(err.message)}</p>
          <button type="button" class="btn btn-secondary" id="btn-retry-claims-2">Réessayer</button>
        </div>`;
      bindHistoryToggles(detailEl);
      applyHistoryVisibility();
      document.getElementById("btn-retry-claims-2")?.addEventListener("click", () => loadClaims());
    }
  }
}

async function selectClaim(claimId, { forceRefresh = false } = {}) {
  state.selectedClaimId = claimId;
  renderClaimList();
  const detailEl = document.getElementById("claim-detail");
  const cached = state.detailCache.get(claimId);
  if (cached && !forceRefresh) {
    state.selectedDetail = cached;
    renderClaimDetail(cached);
    return;
  }
  state.detailAbort?.abort();
  const controller = new AbortController();
  state.detailAbort = controller;
  if (!cached && detailEl) {
    detailEl.innerHTML = `<div class="skeleton-block" aria-hidden="true"></div><span class="visually-hidden" role="status">Chargement du dossier…</span>`;
  }
  try {
    const resp = await fetch(`/api/claims/${encodeURIComponent(claimId)}`, { signal: controller.signal });
    if (!resp.ok) throw new Error(`Le service a renvoyé une erreur (${resp.status}).`);
    const detail = await resp.json();
    if (state.selectedClaimId !== claimId) return;
    state.selectedDetail = detail;
    state.detailCache.set(claimId, detail);
    renderClaimDetail(detail);
  } catch (err) {
    if (err?.name === "AbortError" || state.selectedClaimId !== claimId) return;
    if (detailEl) {
      detailEl.innerHTML = `
        <div class="error-state">
          <button type="button" class="btn-ghost history-toggle" aria-expanded="${state.historyOpen}">Afficher l'historique</button>
          <h2>Dossier impossible à charger</h2>
          <p>${esc(err.message)}</p>
          <button type="button" class="btn btn-secondary" id="btn-retry-detail">Réessayer</button>
        </div>`;
      bindHistoryToggles(detailEl);
      applyHistoryVisibility();
      document.getElementById("btn-retry-detail")?.addEventListener("click", () => selectClaim(claimId, { forceRefresh: true }));
    }
  }
}

/* -------------------- Détail : aides d'interprétation -------------------- */

function isPolicyEvidence(ev) {
  return ev?.source_type === "contract" && String(ev.evidence_id || "").startsWith("ev-policy-");
}

function clauseIdOf(ev) {
  return String(ev?.attributes?.clause_id || "").toUpperCase() || null;
}

function citedClauses(detail) {
  const dec = detail.decision || {};
  const cited = new Set(dec.citations || []);
  return (detail.evidence_store?.evidences || [])
    .filter((ev) => ev.source_type === "contract" && !isPolicyEvidence(ev) && cited.has(ev.evidence_id))
    .map((ev) => clauseIdOf(ev))
    .filter(Boolean);
}

/* Garde-fou d'affichage (§9.4) : aucun « Non couvert » automatique sans
   exclusion prouvée et citée (C-01/C-02). Sinon, revue humaine affichée. */
function refusalGuard(detail) {
  const dec = detail.decision || {};
  if (String(dec.decision || "").toLowerCase() !== "not_covered") return null;
  if (dec.route !== "automatic") return null;
  const clauses = citedClauses(detail).filter((c) => c === "C-01" || c === "C-02");
  return clauses.length ? null : "Aucune exclusion (C-01/C-02) n'est citée pour ce refus automatique : le dossier doit être revu par un gestionnaire avant tout refus.";
}

function evidenceShortLabel(ev) {
  const attrs = ev?.attributes || {};
  if (ev.source_type === "form") return "Déclaration";
  if (ev.source_type === "image") return attrs.zone || attrs.damage_zone ? `Photo (${attrs.zone || attrs.damage_zone})` : "Photo du dommage";
  if (ev.source_type === "pdf") {
    const amount = fmtEUR(attrs.amount_eur ?? attrs.estimated_amount);
    return amount ? `Devis ${amount}` : "Devis de réparation";
  }
  if (isPolicyEvidence(ev)) return `Police ${attrs.policy_id || ""}`.trim();
  if (ev.source_type === "contract" && attrs.clause_id) return `Clause ${String(attrs.clause_id).toUpperCase()}`;
  return SOURCE_TYPE_LABELS[ev.source_type] || ev.source_type;
}

function reliabilityTag(ev, cited, ctx) {
  const conf = Number(ev.confidence || 0);
  if (ev.source_type === "contract" && !isPolicyEvidence(ev)) {
    if (cited.has(ev.evidence_id)) return { text: "Clause appliquée", cls: "ok" };
    return { text: `Pertinence de recherche : ${conf.toFixed(2).replace(".", ",")}`, cls: "" };
  }
  if (isPolicyEvidence(ev)) {
    if (ev.attributes?.is_found === false) return { text: "Police introuvable", cls: "warn" };
    if (ev.attributes?.covers_damage_type === null && ctx?.decision === "not_covered") return { text: "Sans objet (exclusion citée)", cls: "" };
    if (ev.attributes?.covers_damage_type === null) return { text: "À confirmer", cls: "warn" };
    return { text: "Registre fiable", cls: "ok" };
  }
  if (conf >= 0.8) return { text: "Extraction fiable", cls: "ok" };
  if (conf >= 0.5) return { text: "Extraction modérée", cls: "warn" };
  return { text: "Extraction peu fiable", cls: "warn" };
}

function extractedFields(ev, ctx) {
  const a = ev?.attributes || {};
  const rows = [];
  const row = (label, value) => {
    if (value !== null && value !== undefined && value !== "") rows.push([label, value]);
  };
  if (ev.source_type === "form") {
    row("Type de dommage", DAMAGE_TYPE_LABELS[String(a.damage_type || "").toLowerCase()] || a.damage_type);
    row("Date de l'incident", a.incident_date ? fmtDateFR(a.incident_date) : null);
    row("Montant déclaré", fmtEUR(a.declared_amount));
    row("Zone du dommage", a.damage_zone);
    row("Récit déclaré", a.description ? `« ${a.description} »` : null);
    if (a.prompt_injection_detected) row("Signal", "Passage d'instruction détecté dans le récit");
  } else if (ev.source_type === "pdf") {
    row("Référence", a.reference);
    row("Montant relevé", fmtEUR(a.amount_eur ?? a.estimated_amount));
    row("Date du devis", a.estimate_date ? fmtDateFR(a.estimate_date) : null);
    row("Zone concernée", a.zone);
  } else if (ev.source_type === "image") {
    row("Zone relevée", a.zone || a.damage_zone);
    const sev = { minor: "Dégâts minimes", moderate: "Dégâts modérés", severe: "Dégâts importants", none: "Aucun dégât notable" }[
      String(a.severity || "").toLowerCase()
    ];
    row("Gravité estimée", sev);
    const dtype = { lateral_impact: "Impact latéral", frontal_impact: "Impact frontal", no_visible_damage: "Aucun dégât visible" }[
      String(a.damage_type || "").toLowerCase()
    ];
    row("Nature relevée", dtype);
  } else if (isPolicyEvidence(ev)) {
    row("N° de police", a.policy_id);
    row("Période de validité", a.effective_from || a.effective_to ? `du ${fmtDateFR(a.effective_from)} au ${fmtDateFR(a.effective_to)}` : null);
    const covMap = { collision_damage: "Collision", theft: "Vol", glass: "Bris de glace", third_party_liability: "Responsabilité civile" };
    row("Garanties", (a.coverages || []).map((c) => covMap[String(c).toLowerCase()] || c).join(", "));
    row("Franchise prévue", fmtEUR(a.deductible_eur));
    if (a.covers_damage_type === true) row("Couvre ce type de dommage", "Oui");
    else if (a.covers_damage_type === false) row("Couvre ce type de dommage", "Non");
    else if (a.covers_damage_type === null)
      row(
        "Couvre ce type de dommage",
        ctx?.decision === "not_covered" && ctx.clausesCited?.includes("C-02")
          ? "Non déterminé par le registre (sans objet : exclusion C-02 citée)"
          : "Non déterminé (vérification humaine requise)"
      );
  } else if (ev.source_type === "contract") {
    row("Article", String(a.clause_id || "").toUpperCase());
  }
  return rows;
}

function fieldsTableHtml(rows) {
  if (!rows.length) return "";
  return `<table class="fields-table"><tbody>${rows
    .map(([k, v]) => `<tr><th scope="row">${esc(k)}</th><td>${esc(v)}</td></tr>`)
    .join("")}</tbody></table>`;
}

function rawDetailsHtml(obj, label = "Voir les données brutes") {
  return `<details class="raw-details"><summary>${esc(label)}</summary><pre>${esc(JSON.stringify(obj ?? {}, null, 2))}</pre></details>`;
}

function highlightEvidence(evidenceId) {
  switchDetailTab("preuves");
  const card = document.querySelector(`[data-ev-id="${CSS.escape(evidenceId)}"]`);
  if (!card) return;
  card.scrollIntoView({ behavior: "smooth", block: "center" });
  card.classList.add("highlight");
  window.setTimeout(() => card.classList.remove("highlight"), 1800);
}

function switchDetailTab(tab) {
  state.activeTab = tab;
  document.querySelectorAll(".detail-tab").forEach((btn) => {
    const active = btn.dataset.tab === tab;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-selected", String(active));
  });
  document.querySelectorAll(".detail-tabpanel").forEach((panel) => {
    panel.hidden = panel.dataset.tabpanel !== tab;
  });
}

/* -------------------- Détail : construction des onglets -------------------- */

function buildJustificationHtml(detail, ctx) {
  const { dec, store, clausesCitedIds } = ctx;
  const clauses = (store?.evidences || []).filter((ev) => clausesCitedIds.includes(ev.evidence_id) && clauseIdOf(ev));
  const clausesHtml = clauses.length
    ? `<div class="clause-list">${clauses
        .map((ev) => {
          const cid = clauseIdOf(ev);
          const fr = CLAUSE_FR[cid];
          const text = fr ? fr.text : String(ev.attributes?.text || ev.claim || "");
          const title = fr ? fr.title : ev.attributes?.title || "";
          return `
            <div class="clause-item">
              <div class="clause-head">
                <div class="clause-head-main"><span class="clause-id">${esc(cid)}</span><span class="clause-title">${esc(title)}</span></div>
                <button type="button" class="link-btn" data-goto-ev="${esc(ev.evidence_id)}">Voir la preuve</button>
              </div>
              <p class="clause-text">« ${esc(text)} »</p>
            </div>`;
        })
        .join("")}</div>`
    : `<p class="panel-muted">Aucune clause n'est citée dans cette décision.</p>`;

  let calcHtml = "";
  const policyEv = (store?.evidences || []).find(isPolicyEvidence);
  const pdfAmounts = (store?.evidences || [])
    .filter((ev) => ev.source_type === "pdf" && Number(ev.attributes?.amount_eur) > 0)
    .map((ev) => Number(ev.attributes.amount_eur));
  if (String(dec.decision || "").toLowerCase() === "covered" && dec.eligible_amount_eur !== null && dec.eligible_amount_eur !== undefined) {
    const estimate = pdfAmounts.length ? Math.min(...pdfAmounts) : null;
    const deductible = Number(policyEv?.attributes?.deductible_eur || 0);
    calcHtml = `
      <div class="calc-box">
        <h3>Calcul de l'indemnité</h3>
        ${estimate !== null ? `<div class="calc-row"><span>Montant du devis retenu (le plus prudent)</span><span class="tabular">${esc(fmtEUR(estimate))}</span></div>` : ""}
        <div class="calc-row"><span>Franchise prévue au contrat</span><span class="tabular">- ${esc(fmtEUR(deductible))}</span></div>
        <div class="calc-row"><span>Indemnité éligible</span><span class="tabular">${esc(fmtEUR(dec.eligible_amount_eur))}</span></div>
      </div>`;
  } else if (String(dec.decision || "").toLowerCase() === "covered") {
    calcHtml = `<div class="calc-box"><h3>Calcul de l'indemnité</h3><p>Indemnité non calculable : aucun montant de devis exploitable n'a été relevé.</p></div>`;
  }

  const byId = new Map((store?.evidences || []).map((ev) => [ev.evidence_id, ev]));
  const refs = (dec.citations || [])
    .map((cid) => {
      const ev = byId.get(cid);
      const label = ev ? evidenceShortLabel(ev) : cid;
      return `<button type="button" class="cite-link" data-goto-ev="${esc(cid)}" title="${esc(cid)}">${esc(label)}</button>`;
    })
    .join("");

  return `
    <h3 class="group-subhead">Clauses applicables</h3>
    ${clausesHtml}
    ${calcHtml}
    <div class="cite-row"><span class="cite-label">Sources citées :</span><div class="cite-links">${refs || "<span>Aucune</span>"}</div></div>`;
}

function buildProofsHtml(detail, ctx) {
  const { store, cited } = ctx;
  const evidences = store?.evidences || [];
  const media = detail.media || [];
  const renderedEvIds = new Set();

  const mediaCardHtml = (m, idx, ev) => {
    const detCount = (m.detections || []).length;
    let stage = "";
    if (m.kind === "image") {
      stage = `
        <div class="media-stage">
          <img id="media-img-${idx}" src="${esc(m.url)}" alt="${esc(m.filename)}" />
          <svg id="media-svg-${idx}" class="bbox-overlay ${state.showYoloOverlays ? "" : "hidden"}" aria-hidden="true"></svg>
        </div>
        <label class="switch-toggle" style="display:inline-flex;gap:8px;align-items:center;font-size:13px;margin-bottom:12px;">
          <input type="checkbox" class="toggle-yolo-overlays" ${state.showYoloOverlays ? "checked" : ""} />
          Afficher les zones détectées sur la photo
        </label>`;
    } else if (m.filename.toLowerCase().endsWith(".txt")) {
      stage = `<div id="doc-pre-${idx}" class="doc-preview">Lecture de l'aperçu…</div>`;
    } else {
      stage = `<div class="doc-preview">Document joint. <a href="${esc(m.url)}" target="_blank" rel="noopener">Ouvrir le fichier</a></div>`;
    }
    const fields = ev ? fieldsTableHtml(extractedFields(ev, ctx)) : "";
    const tag = ev ? reliabilityTag(ev, cited, ctx) : null;
    const notCited = ev && !cited.has(ev.evidence_id) ? `<span class="not-cited"> · non citée dans la décision</span>` : "";
    return `
      <article class="evidence-card" data-ev-id="${esc(m.evidence_id || "")}">
        <div class="evidence-head">
          <span class="evidence-title">${esc(m.filename)}${notCited}</span>
          <span style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
            ${detCount ? `<span class="rel-tag">${detCount} zone(s) détectée(s)</span>` : ""}
            ${tag ? `<span class="rel-tag ${tag.cls}">${esc(tag.text)}</span>` : ""}
          </span>
        </div>
        <div class="evidence-body">
          <p style="margin-top:0">${esc(ev ? translateEvidenceClaim(ev, ctx) : m.filename)}</p>
          ${stage}
          ${fields}
          ${ev ? rawDetailsHtml(ev) : ""}
        </div>
      </article>`;
  };

  const evidenceCardHtml = (ev) => {
    const tag = reliabilityTag(ev, cited, ctx);
    const isCited = cited.has(ev.evidence_id);
    return `
      <article class="evidence-card" data-ev-id="${esc(ev.evidence_id)}">
        <div class="evidence-head">
          <span><span class="evidence-title">${esc(evidenceShortLabel(ev))}</span> <span class="evidence-id">${esc(ev.evidence_id)}</span>${isCited ? "" : ' <span class="not-cited">· non citée</span>'}</span>
          <span class="rel-tag ${tag.cls}">${esc(tag.text)}</span>
        </div>
        <div class="evidence-body">
          <p style="margin-top:0">${esc(translateEvidenceClaim(ev, ctx))}</p>
          ${fieldsTableHtml(extractedFields(ev, ctx))}
          ${rawDetailsHtml(ev)}
        </div>
      </article>`;
  };

  let piecesHtml = "";
  media.forEach((m, idx) => {
    const ev = m.evidence_id ? evidences.find((e) => e.evidence_id === m.evidence_id) : null;
    if (ev) renderedEvIds.add(ev.evidence_id);
    piecesHtml += mediaCardHtml(m, idx, ev);
  });
  evidences
    .filter((ev) => ev.source_type === "form" || ev.source_type === "pdf" || ev.source_type === "image")
    .forEach((ev) => {
      if (renderedEvIds.has(ev.evidence_id)) return;
      piecesHtml += evidenceCardHtml(ev);
    });
  if (!piecesHtml) piecesHtml = `<p>Aucune pièce n'est associée à ce dossier.</p>`;

  const contractEvs = evidences.filter((ev) => ev.source_type === "contract");
  const contractHtml = contractEvs.length
    ? contractEvs
        .map((ev) => {
          if (isPolicyEvidence(ev)) return evidenceCardHtml(ev);
          const cid = clauseIdOf(ev);
          const tag = reliabilityTag(ev, cited, ctx);
          return `
            <article class="evidence-card" data-ev-id="${esc(ev.evidence_id)}">
              <div class="evidence-head">
                <span><span class="evidence-title">Clause ${esc(cid || "")}</span> <span class="evidence-id">${esc(ev.evidence_id)}</span></span>
                <span class="rel-tag ${tag.cls}">${esc(tag.text)}</span>
              </div>
              <div class="evidence-body">
                <p style="margin-top:0">${esc(translateEvidenceClaim(ev, ctx))}</p>
                ${rawDetailsHtml(ev)}
              </div>
            </article>`;
        })
        .join("")
    : `<p>Aucun élément de contrat n'est associé à ce dossier.</p>`;

  return `
    <h3 class="group-subhead">Pièces et éléments relevés</h3>
    ${piecesHtml}
    <h3 class="group-subhead">Police et clauses consultées</h3>
    ${contractHtml}
`;
}

function buildRiskControls(detail, ctx) {
  const { store, dec } = ctx;
  const evidences = store?.evidences || [];
  const signals = (store?.fraud?.signals || dec.fraud_signals || []).map(translateSignal);
  const issues = (store?.consistency?.issues || []).map(translateIssue);
  const has = (type) => evidences.some((ev) => ev.source_type === type);
  const formEv = evidences.find((ev) => ev.source_type === "form");
  const pdfEvs = evidences.filter((ev) => ev.source_type === "pdf");
  const rows = [];
  const add = (family, stateKey, label, expl, evId) => rows.push({ family, stateKey, label, expl, evId });

  if (formEv && dec.error_state !== "invalid_input") {
    add("Documents", "ok", "Formulaire de déclaration", "Champs obligatoires présents et exploitables.", formEv.evidence_id);
  } else {
    add("Documents", "anomaly", "Formulaire de déclaration incomplet", "Des champs obligatoires manquent ou sont invalides.", formEv?.evidence_id);
  }
  if (has("image")) {
    add("Documents", "ok", "Photo du dommage", "Au moins une photo est jointe au dossier.", evidences.find((e) => e.source_type === "image")?.evidence_id);
  } else {
    add("Documents", "unknown", "Photo du dommage manquante", "Sans photo, le dommage ne peut pas être confirmé visuellement.", formEv?.evidence_id);
  }
  const pdfWithAmount = pdfEvs.find((ev) => Number(ev.attributes?.amount_eur) > 0);
  if (pdfWithAmount) {
    add("Documents", "ok", "Devis de réparation", `Montant relevé : ${fmtEUR(pdfWithAmount.attributes.amount_eur)}.`, pdfWithAmount.evidence_id);
  } else if (pdfEvs.length) {
    add("Documents", "anomaly", "Devis illisible", "Le devis joint ne contient aucun montant positif exploitable.", pdfEvs[0].evidence_id);
  } else {
    add("Documents", "unknown", "Devis manquant", "Aucun devis ou facture de réparation n'est joint.", formEv?.evidence_id);
  }

  const signalRows = signals.map((sig) => {
    if (/s'écarte du devis/.test(sig)) return ["Montant", "Montant déclaré incohérent avec le devis", sig, pdfWithAmount?.evidence_id];
    if (/date du devis/.test(sig) && /précède/.test(sig)) return ["Délais", "Devis daté avant le sinistre", sig, pdfWithAmount?.evidence_id];
    if (/zone endommagée/.test(sig) && /ne correspond pas/.test(sig)) return ["Zone", "Zones du dommage discordantes", sig, formEv?.evidence_id];
    if (/provoque|disproportionnée/.test(sig) || /disproportionnée/.test(sig)) return ["Récit", "Ampleur déclarée disproportionnée", sig, evidences.find((e) => e.source_type === "image")?.evidence_id];
    if (/Tentative d'instruction/.test(sig)) return ["Récit", "Passage d'instruction dans le récit", sig, formEv?.evidence_id];
    if (/semble identique/.test(sig)) return ["Documents", "Photo possiblement dupliquée d'un autre dossier", sig, evidences.find((e) => e.source_type === "image")?.evidence_id];
    if (/devis soumis divergent/.test(sig)) return ["Montant", "Devis contradictoires entre eux", sig, pdfWithAmount?.evidence_id];
    return ["Signaux de risque", sig, "", formEv?.evidence_id];
  });
  signalRows.forEach(([family, label, expl, evId]) => add(family, "anomaly", label, expl, evId));

  const familiesWithAnomaly = new Set(signalRows.map(([f]) => f));
  const declared = Number(formEv?.attributes?.declared_amount);
  const estimate = pdfWithAmount ? Number(pdfWithAmount.attributes.amount_eur) : null;
  if (!familiesWithAnomaly.has("Montant") && Number.isFinite(declared) && estimate) {
    const ratio = Math.abs(declared - estimate) / Math.max(declared, estimate, 1);
    add("Montant", "ok", "Montant déclaré cohérent avec le devis", `Écart de ${(ratio * 100).toFixed(0).replace(".", ",")} % entre la déclaration (${fmtEUR(declared)}) et le devis (${fmtEUR(estimate)}).`, pdfWithAmount.evidence_id);
  }
  if (!familiesWithAnomaly.has("Délais") && pdfWithAmount?.attributes?.estimate_date && formEv?.attributes?.incident_date) {
    add("Délais", "ok", "Chronologie cohérente", `Devis daté du ${fmtDateFR(pdfWithAmount.attributes.estimate_date)}, après le sinistre du ${fmtDateFR(formEv.attributes.incident_date)}.`, pdfWithAmount.evidence_id);
  }
  if (!familiesWithAnomaly.has("Récit")) {
    const status = store?.consistency?.status;
    if (status === "consistent") add("Récit", "ok", "Récit cohérent avec les pièces", "Aucune contradiction relevée entre la déclaration, les photos et le devis.", formEv?.evidence_id);
    else if (status === "ambiguous") add("Récit", "unknown", "Récit incomplet ou ambigu", issues.join(" ") || "Des éléments manquent pour trancher.", formEv?.evidence_id);
    else if (status === "inconsistent") add("Récit", "anomaly", "Contradictions entre les pièces", issues.join(" ") || "Les pièces se contredisent.", formEv?.evidence_id);
  }
  return { rows, signals, issues };
}

function buildRisksHtml(detail, ctx) {
  const { rows, signals } = buildRiskControls(detail, ctx);
  const iconFor = { ok: "✓", anomaly: "!", unknown: "?" };
  const wordFor = { ok: "Vérifié", anomaly: "Anomalie", unknown: "Non vérifiable" };
  const families = [...new Set(rows.map((r) => r.family))];
  const isReview = ["human_review", "fraud_review"].includes(String(ctx.dec.decision || "").toLowerCase());
  const unknowns = rows.filter((r) => r.stateKey === "unknown");

  const rowHtml = (r) => `
    <div class="risk-row ${r.stateKey}">
      <span class="state-icon" aria-hidden="true">${iconFor[r.stateKey]}</span>
      <div class="risk-main">
        <span class="risk-label">${esc(r.label)}</span> <span class="state-word">· ${wordFor[r.stateKey]}</span>
        ${r.expl ? `<div class="risk-expl">${esc(r.expl)}</div>` : ""}
        ${r.evId ? `<button type="button" class="link-btn" data-goto-ev="${esc(r.evId)}">Voir la preuve</button>` : ""}
      </div>
    </div>`;

  let html = "";
  if (!signals.length && ctx.store?.consistency?.status === "consistent") {
    html += `<div class="positive-note"><strong>Aucun signal de risque relevé.</strong><p>Les contrôles ci-dessous n'ont détecté aucune incohérence entre les pièces.</p></div>`;
  }
  if (isReview && unknowns.length) {
    html += `<h3 class="group-subhead">À compléter en priorité</h3>${unknowns.map(rowHtml).join("")}`;
  }
  families.forEach((family) => {
    const famRows = rows.filter((r) => r.family === family && !(isReview && r.stateKey === "unknown"));
    if (!famRows.length) return;
    html += `<div class="risk-family"><h3>${esc(family)}</h3>${famRows.map(rowHtml).join("")}</div>`;
  });
  return html;
}

function attachMediaOverlaysAndPreviews(detail) {
  (detail.media || []).forEach((m, idx) => {
    if (m.kind === "image") {
      const imgEl = document.getElementById(`media-img-${idx}`);
      const svgEl = document.getElementById(`media-svg-${idx}`);
      if (!imgEl || !svgEl) return;
      const drawBoxes = () => {
        const w = imgEl.naturalWidth || 640;
        const h = imgEl.naturalHeight || 480;
        svgEl.setAttribute("viewBox", `0 0 ${w} ${h}`);
        svgEl.innerHTML = "";
        const strokeW = Math.max(2, Math.round(w / 220));
        const fontSize = Math.max(12, Math.round(w / 44));
        const pillH = Math.round(fontSize * 1.45);
        const colors = ["#00008F", "#B91C1C", "#15803D"];
        (m.detections || []).forEach((det, detIdx) => {
          const [x1, y1, x2, y2] = det.bbox_xyxy || [0, 0, 0, 0];
          const color = colors[detIdx % colors.length];
          const rect = document.createElementNS("http://www.w3.org/2000/svg", "rect");
          rect.setAttribute("x", x1); rect.setAttribute("y", y1);
          rect.setAttribute("width", Math.max(2, x2 - x1)); rect.setAttribute("height", Math.max(2, y2 - y1));
          rect.setAttribute("fill", "rgba(0,0,143,0.08)"); rect.setAttribute("stroke", color); rect.setAttribute("stroke-width", strokeW);
          const labelStr = String(det.label || "");
          const pillW = Math.min(w - 4, Math.round(labelStr.length * fontSize * 0.62 + 12));
          const pillX = Math.max(2, Math.min(w - pillW - 2, x1));
          const pillY = y1 >= pillH + 4 ? y1 - pillH - 2 : Math.min(h - pillH - 2, y1 + 2);
          const pill = document.createElementNS("http://www.w3.org/2000/svg", "rect");
          pill.setAttribute("x", pillX); pill.setAttribute("y", pillY); pill.setAttribute("width", pillW); pill.setAttribute("height", pillH);
          pill.setAttribute("rx", 3); pill.setAttribute("fill", "rgba(17,24,39,0.88)"); pill.setAttribute("stroke", color); pill.setAttribute("stroke-width", 1);
          const text = document.createElementNS("http://www.w3.org/2000/svg", "text");
          text.setAttribute("x", pillX + 6); text.setAttribute("y", pillY + Math.round(pillH * 0.72));
          text.setAttribute("fill", "#FFFFFF"); text.setAttribute("font-size", fontSize); text.setAttribute("font-weight", "700");
          text.textContent = labelStr;
          svgEl.appendChild(rect); svgEl.appendChild(pill); svgEl.appendChild(text);
        });
      };
      if (imgEl.complete) drawBoxes();
      imgEl.addEventListener("load", drawBoxes);
    } else if (m.filename.toLowerCase().endsWith(".txt")) {
      const preEl = document.getElementById(`doc-pre-${idx}`);
      if (!preEl) return;
      fetch(m.url)
        .then((r) => (r.ok ? r.text() : "Aperçu indisponible."))
        .then((txt) => { preEl.textContent = txt; })
        .catch(() => { preEl.textContent = "Aperçu indisponible."; });
    }
  });
}

/* -------------------- Détail : rendu principal -------------------- */

function renderClaimDetail(detail) {
  const detailEl = document.getElementById("claim-detail");
  const dec = detail.decision || {};
  const store = detail.evidence_store;
  const decKey = String(dec.decision || "human_review").toLowerCase();
  const decLabel = DECISION_LABELS[decKey] || decKey;
  const evidences = store?.evidences || [];
  const byId = new Map(evidences.map((ev) => [ev.evidence_id, ev]));
  const citedIds = dec.citations || dec.cited_evidence_ids || [];
  const cited = new Set(citedIds);
  const citedPresent = citedIds.filter((cid) => byId.has(cid)).length;
  const guard = refusalGuard(detail);
  const clauses = citedClauses(detail);
  const ctx = {
    dec, store, cited, clausesCited: clauses,
    clausesCitedIds: [...cited],
    issues: store?.consistency?.issues || [],
    decision: decKey,
    guard,
  };

  const policyId = detail.claim?.policy_id || detail.claim?.numero_police || "-";
  const formEv = evidences.find((ev) => ev.source_type === "form");
  const rawType = detail.claim?.incident?.type || formEv?.attributes?.damage_type || "";
  const damageType = DAMAGE_TYPE_LABELS[String(rawType).toLowerCase()] || (rawType && rawType !== "unspecified" ? rawType : "");
  const typeAutoDetected = !detail.claim?.incident?.type && Boolean(damageType);
  const errInfo = dec.error_state && dec.error_state !== "needs_human_review" ? ERROR_STATE_INFO[dec.error_state] : null;

  const eligible = fmtEUR(dec.eligible_amount_eur);
  const eligibleHtml =
    eligible !== null
      ? `<div class="figure-value">${esc(eligible)}</div><div class="figure-sub">Après franchise</div>`
      : `<div class="figure-value">Non applicable</div><div class="figure-sub">${decKey === "not_covered" ? "Dommage exclu de la garantie" : "Décision non prise automatiquement"}</div>`;
  const level = riskLevel(dec.fraud_score);
  const riskDot = riskDotClass(dec.fraud_score);

  const reasons = [];
  const motif = translateExplanation(dec, ctx);
  const seenKeys = new Set();
  const pushUnique = (text) => {
    const norm = String(text || "").toLowerCase().replace(/[^a-z0-9]/g, "").slice(0, 28);
    if (norm && !seenKeys.has(norm)) {
      seenKeys.add(norm);
      reasons.push(text);
    }
  };
  (store?.fraud?.signals || []).slice(0, 3).forEach((sig) => pushUnique(translateSignal(sig)));
  (store?.consistency?.issues || []).slice(0, 3).forEach((iss) => pushUnique(translateIssue(iss)));
  const shownReasons = reasons.slice(0, 3);

  const isReview = decKey === "human_review" || decKey === "fraud_review";
  const toCheck = [];
  if (isReview) {
    const hasPdf = evidences.some((ev) => ev.source_type === "pdf");
    const hasImage = evidences.some((ev) => ev.source_type === "image");
    if (!hasPdf) toCheck.push("Obtenir le devis de réparation manquant.");
    if (!hasImage) toCheck.push("Obtenir une photo du dommage.");
    const imgNoDamage = evidences.some(
      (ev) => ev.source_type === "image" && String(ev.attributes?.severity || "").toLowerCase() === "none"
    );
    if (imgNoDamage) toCheck.push("Confirmer visuellement le dommage sur la photo (aucun dégât relevé).");
    if (evidences.some((ev) => ev.attributes?.prompt_injection_detected)) {
      toCheck.push("Relire le récit du dossier (passage d'instruction détecté).");
    }
  }

  const recommendedId = guard ? "request_documents" : (RECOMMENDED_BY_DECISION[decKey] || "request_documents");
  const reviewed = Boolean(detail.reviewed_at);
  const isAutoResolved = detail.review_status === "auto_resolved" && !reviewed;

  const actionsHtml = REVIEW_ACTIONS.map((act) => {
    const isRec = act.id === recommendedId;
    const cls = isAutoResolved ? "btn-secondary btn-sm" : (isRec ? "btn-primary" : "btn-secondary");
    return `<button type="button" class="btn ${cls}" data-review-action="${act.id}" ${reviewed ? "disabled" : ""} aria-label="${esc(act.label)}${!isAutoResolved && isRec ? " (recommandé)" : ""}">${esc(act.label)}${!isAutoResolved && isRec ? ' <span class="rec-tag">· recommandé</span>' : ""}</button>`;
  }).join("");

  const counterfactualFr = translateCounterfactual(dec.counterfactual, decKey);
  const lettersrc = String(dec.letter_source || "template_fallback");
  const isLive = lettersrc === "llm" || lettersrc.startsWith("ollama_llm:");
  const letterBadge = isLive ? "Rédigé par LLM" : "Modèle déterministe";
  const letterText = translateLetter(dec.draft_letter || "", decKey);
  const letterParts = parseLetterParts(letterText);

  const integrityOk = (() => {
    const ids = (detail.audit_events || []).map((e) => e.id).filter((n) => Number.isFinite(n));
    if (!ids.length) return null;
    const sorted = [...ids].sort((a, b) => a - b);
    return sorted.every((v, i) => i === 0 || v === sorted[i - 1] + 1) && sorted[sorted.length - 1] - sorted[0] + 1 === sorted.length;
  })();

  const auditEventsHtml = (detail.audit_events || []).length
    ? detail.audit_events
        .map((ev) => {
          const actorFr = ev.actor === "reviewer" ? "Gestionnaire" : "Système";
          const actionLabels = {
            claim_evaluated: "Dossier évalué",
            approve_covered: "Approuvé (couvert)",
            reject_not_covered: "Refusé (non couvert)",
            escalate_siu: "Escaladé (SIU)",
            request_documents: "Documents demandés",
          };
          const d = ev.details || {};
          const parts = [];
          if (d.decision) parts.push(`décision : ${DECISION_LABELS[d.decision] || d.decision}`);
          if (d.route) parts.push(`orientation : ${ROUTE_LABELS[d.route] || d.route}`);
          if (d.fraud_score !== undefined) parts.push(`risque ${riskLevel(d.fraud_score)} (indice ${Number(d.fraud_score).toFixed(2).replace(".", ",")})`);
          if (d.mode) parts.push(d.mode === "live" ? "LLM en direct" : "hors ligne");
          if (d.latency_ms !== undefined) parts.push(fmtLatency(d.latency_ms));
          if (d.review_status) parts.push(`statut : ${REVIEW_LABELS[d.review_status] || d.review_status}`);
          if (d.reviewer_notes) parts.push(`motif : « ${d.reviewer_notes} »`);
          return `
            <div class="audit-row">
              <span class="audit-time">${esc(fmtDateTimeFR(ev.timestamp))}</span>
              <span class="audit-actor ${ev.actor === "reviewer" ? "reviewer" : ""}">${esc(actorFr)}</span>
              <span><strong>${esc(actionLabels[ev.action] || ev.action)}</strong>${parts.length ? ` : ${esc(parts.join(" · "))}` : ""}</span>
            </div>`;
        })
        .join("")
    : `<p>Aucun événement au journal.</p>`;

  detailEl.innerHTML = `
    <article class="dossier-sheet">
      <header class="claim-banner">
        <button type="button" class="btn-ghost history-toggle" aria-expanded="${state.historyOpen}">Afficher les dossiers</button>
        <span class="claim-banner-id">${esc(detail.claim_id)}</span>
        <span class="claim-banner-meta">
          <span>Police <span class="mono">${esc(policyId)}</span></span>
          ${damageType ? `<span>${esc(damageType)}${typeAutoDetected ? " (détecté)" : ""}</span>` : ""}
        </span>
      </header>

      ${guard ? `<div class="guard-banner" role="alert"><strong>Revue requise avant refus :</strong> ${esc(guard)}</div>` : ""}
      ${errInfo && !guard ? `<div class="guard-banner" role="status"><strong>${esc(errInfo.title)} :</strong> ${esc(errInfo.body)}</div>` : ""}

      <section class="verdict-section tone-${esc(decKey)}" aria-label="Décision proposée par le système">
        <div class="verdict-top">
          <div class="verdict-heading">
            <span class="verdict-dot" aria-hidden="true"></span>
            <h1 class="decision-word">${esc(decLabel)}</h1>
            <span class="status-label status-${esc(decKey)}">${esc(REVIEW_LABELS[detail.review_status] || detail.review_status || "")}</span>
          </div>
          <div class="verdict-stats">
            <div class="verdict-stat">
              <div class="figure-label">Indemnisation</div>
              <div class="figure-value tabular">${esc(eligible !== null ? eligible : "Non applicable")}</div>
              <div class="figure-sub">${eligible !== null ? "Après franchise" : (decKey === "not_covered" ? "Dommage exclu" : "En attente")}</div>
            </div>
            <div class="verdict-stat">
              <div class="figure-label">Risque</div>
              <div class="figure-value"><span class="risk-dot ${riskDot}" aria-hidden="true"></span>${esc(level)}</div>
              <div class="figure-sub tabular">Indice ${Number(dec.fraud_score || 0).toFixed(2).replace(".", ",")} / 1</div>
            </div>
            <div class="verdict-stat">
              <div class="figure-label">Orientation</div>
              <div class="figure-value">${esc(ROUTE_LABELS[dec.route] || dec.route || "-")}</div>
              <div class="figure-sub">${detail.mode === "live" ? "LLM en direct" : "Déterministe"}</div>
            </div>
          </div>
        </div>
        ${shownReasons.length
          ? `<ul class="decision-reasons">${shownReasons.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>`
          : `<p class="decision-motif">${esc(motif)}</p>`}
        ${toCheck.length ? `<ol class="decision-reasons">${toCheck.map((r) => `<li>${esc(r)}</li>`).join("")}</ol>` : ""}
        ${counterfactualFr ? `<p class="counterfactual-inline"><strong>Pour changer l'issue :</strong> ${esc(counterfactualFr)}</p>` : ""}
      </section>

      ${reviewed
        ? `<section class="action-bar quiet" aria-label="Décision du gestionnaire">
            <p class="recorded-note" style="margin:0">Décision du gestionnaire enregistrée le ${esc(fmtDateTimeFR(detail.reviewed_at))}${detail.reviewer_notes ? ` (motif : « ${esc(detail.reviewer_notes)} »)` : ""}. Elle figure au journal d'audit.</p>
          </section>`
        : isAutoResolved
          ? `<section class="action-bar quiet" aria-label="Modifier la décision automatique">
              <p class="action-bar-title">Traité automatiquement · Modifier la décision si nécessaire :</p>
              <div class="action-bar-btns">${actionsHtml}</div>
            </section>`
          : `<section class="action-bar" aria-label="Décision du gestionnaire">
              <p class="action-bar-title">Décision du gestionnaire</p>
              <div class="action-bar-btns">${actionsHtml}</div>
            </section>`}

      <div class="detail-tabs" role="tablist" aria-label="Détail du dossier">
        <button type="button" id="tab-justification" class="detail-tab active" role="tab" data-tab="justification" aria-controls="panel-justification" aria-selected="true">Justification</button>
        <button type="button" id="tab-preuves" class="detail-tab" role="tab" data-tab="preuves" aria-controls="panel-preuves" aria-selected="false">Preuves</button>
        <button type="button" id="tab-risques" class="detail-tab" role="tab" data-tab="risques" aria-controls="panel-risques" aria-selected="false">Risques et cohérence</button>
        <button type="button" id="tab-correspondance" class="detail-tab" role="tab" data-tab="correspondance" aria-controls="panel-correspondance" aria-selected="false">Correspondance</button>
        <button type="button" id="tab-audit" class="detail-tab" role="tab" data-tab="audit" aria-controls="panel-audit" aria-selected="false">Audit</button>
      </div>

      <section id="panel-justification" class="detail-tabpanel" role="tabpanel" aria-labelledby="tab-justification" data-tabpanel="justification">${buildJustificationHtml(detail, ctx)}</section>
      <section id="panel-preuves" class="detail-tabpanel" role="tabpanel" aria-labelledby="tab-preuves" data-tabpanel="preuves" hidden>${buildProofsHtml(detail, ctx)}</section>
      <section id="panel-risques" class="detail-tabpanel" role="tabpanel" aria-labelledby="tab-risques" data-tabpanel="risques" hidden>${buildRisksHtml(detail, ctx)}</section>
      <section id="panel-correspondance" class="detail-tabpanel" role="tabpanel" aria-labelledby="tab-correspondance" data-tabpanel="correspondance" hidden>
        <div class="composer-card">
          <div class="composer-header">
            <label class="composer-subject-row" for="letter-subject">
              <span class="composer-field-label">Objet</span>
              <input id="letter-subject" type="text" class="composer-subject-input" value="${esc(letterParts.subject)}" />
            </label>
            <div class="composer-actions">
              <span class="composer-meta">${esc(letterBadge)}</span>
              <button type="button" id="btn-copy-letter" class="btn btn-secondary btn-sm">Copier</button>
            </div>
          </div>
          <textarea id="letter-text" class="composer-body" aria-label="Contenu du message au client">${esc(letterParts.body)}</textarea>
        </div>
      </section>
      <section id="panel-audit" class="detail-tabpanel" role="tabpanel" aria-labelledby="tab-audit" data-tabpanel="audit" hidden>
        <div class="integrity-line">
          <span aria-hidden="true">✓</span>
          <span>${integrityOk === null ? "Journal : aucun événement enregistré." : integrityOk ? "Journal séquentiel complet, aucun événement manquant." : "Journal : écart détecté dans la séquence des événements."} Citations résolues : ${citedPresent}/${citedIds.length}${dec.error_state === "citation_invalid" ? " (échec de validation)" : ""}.</span>
        </div>
        <div class="meta-grid">
          <div class="meta-box"><div class="figure-label">Mode d'exécution</div><div>${detail.mode === "live" ? "LLM en direct" : "Hors ligne (déterministe)"}</div></div>
          <div class="meta-box"><div class="figure-label">Durée d'analyse</div><div class="tabular">${esc(fmtLatency(dec.latency_ms ?? detail.latency_ms))}</div></div>
          <div class="meta-box"><div class="figure-label">Cohérence</div><div>${esc(CONSISTENCY_LABELS[store?.consistency?.status] || store?.consistency?.status || "Non vérifiable")}</div></div>
          <div class="meta-box"><div class="figure-label">Source de la lettre</div><div class="mono" style="font-size:12px">${esc(lettersrc)}</div></div>
        </div>
        ${auditEventsHtml}
        <div style="display:flex;gap:10px;margin-top:16px;flex-wrap:wrap">
          <button type="button" class="btn btn-secondary" id="btn-export-audit">Exporter en JSON</button>
        </div>
        ${rawDetailsHtml({ decision: dec, preuves_reference: evidences.map((e) => e.evidence_id) }, "Données techniques brutes de la décision (JSON)")}
      </section>
    </article>
  `;

  switchDetailTab(state.activeTab || "justification");
  bindHistoryToggles(detailEl);
  applyHistoryVisibility();
  attachMediaOverlaysAndPreviews(detail);

  const tabBtns = [...detailEl.querySelectorAll(".detail-tab")];
  tabBtns.forEach((btn, idx) => {
    btn.addEventListener("click", () => switchDetailTab(btn.dataset.tab));
    btn.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
      e.preventDefault();
      const next = tabBtns[(idx + (e.key === "ArrowRight" ? 1 : -1) + tabBtns.length) % tabBtns.length];
      switchDetailTab(next.dataset.tab);
      next.focus();
    });
  });
  detailEl.querySelectorAll("[data-goto-ev]").forEach((btn) => {
    btn.addEventListener("click", () => highlightEvidence(btn.dataset.gotoEv));
  });

  detailEl.querySelectorAll(".toggle-yolo-overlays").forEach((checkbox) => {
    checkbox.addEventListener("change", (ev) => {
      state.showYoloOverlays = Boolean(ev.target.checked);
      detailEl.querySelectorAll(".toggle-yolo-overlays").forEach((cb) => { cb.checked = state.showYoloOverlays; });
      detailEl.querySelectorAll(".bbox-overlay").forEach((svg) => svg.classList.toggle("hidden", !state.showYoloOverlays));
    });
  });

  document.getElementById("btn-copy-letter")?.addEventListener("click", async () => {
    const subj = document.getElementById("letter-subject")?.value?.trim() || "";
    const bodyVal = document.getElementById("letter-text")?.value || "";
    const fullText = subj ? `Objet : ${subj}\n\n${bodyVal}` : bodyVal;
    try {
      await navigator.clipboard.writeText(fullText);
      showToast("Message copié dans le presse-papiers.");
    } catch {
      showToast("Copie impossible dans ce contexte de navigateur.", true);
    }
  });

  document.getElementById("btn-export-audit")?.addEventListener("click", () => {
    const payload = {
      dossier: detail.claim_id,
      exporte_le: new Date().toISOString(),
      decision: detail.decision,
      statut_revue: detail.review_status,
      references_preuves: evidences.map((e) => e.evidence_id),
      journal: detail.audit_events || [],
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${detail.claim_id}-audit.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    showToast("Journal d'audit exporté en JSON.");
  });

  detailEl.querySelectorAll("[data-review-action]").forEach((btn) => {
    btn.addEventListener("click", () => openReviewModal(btn.dataset.reviewAction, recommendedId));
  });
}

/* -------------------- Modale de décision du gestionnaire -------------------- */

function openReviewModal(actionId, recommendedId) {
  const act = REVIEW_ACTIONS.find((a) => a.id === actionId);
  const rec = REVIEW_ACTIONS.find((a) => a.id === recommendedId);
  const contrary = actionId !== recommendedId;
  state.lastFocus = document.activeElement;
  state.pendingAction = { actionId, recommendedId };
  const modal = document.getElementById("review-modal");
  const body = document.getElementById("review-modal-body");
  const notes = document.getElementById("review-modal-notes");
  const hint = document.getElementById("review-modal-hint");
  const confirmBtn = document.getElementById("review-modal-confirm");
  document.getElementById("review-modal-title").textContent = `Décision : ${act.label}`;
  body.textContent = contrary
    ? `Votre décision remplace la recommandation du système (« ${rec.label} »). Précisez le motif : il sera inscrit au journal d'audit.`
    : "Vous confirmez la recommandation du système. Vous pouvez ajouter un motif (optionnel) : il sera inscrit au journal d'audit.";
  document.getElementById("review-modal-notes-label").textContent = contrary ? "Motif de votre décision (obligatoire)" : "Motif (optionnel)";
  hint.textContent = "";
  hint.classList.remove("invalid");
  notes.value = "";
  notes.classList.remove("invalid");
  confirmBtn.textContent = act.label;
  confirmBtn.className = "btn btn-primary";
  confirmBtn.disabled = contrary;
  modal.hidden = false;
  notes.focus();
}

function closeReviewModal() {
  document.getElementById("review-modal").hidden = true;
  state.pendingAction = null;
  state.lastFocus?.focus?.();
}

async function confirmReviewAction() {
  if (!state.pendingAction) return;
  const { actionId } = state.pendingAction;
  const notes = document.getElementById("review-modal-notes").value.trim();
  const confirmBtn = document.getElementById("review-modal-confirm");
  const claimId = state.selectedDetail?.claim_id;
  if (!claimId) return;
  document.querySelectorAll("[data-review-action]").forEach((b) => { b.disabled = true; });
  confirmBtn.disabled = true;
  confirmBtn.innerHTML = `<span class="btn-spinner" aria-hidden="true"></span> Enregistrement…`;
  try {
    const updated = await apiJson(`/api/claims/${encodeURIComponent(claimId)}/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: actionId, reviewer_notes: notes }),
    });
    state.selectedDetail = updated;
    state.detailCache.set(claimId, updated);
    const idx = state.claims.findIndex((c) => c.claim_id === claimId);
    if (idx !== -1) {
      state.claims[idx] = {
        ...state.claims[idx],
        review_status: updated.review_status,
        reviewed_at: updated.reviewed_at,
        updated_at: updated.updated_at || new Date().toISOString(),
      };
    }
    closeReviewModal();
    renderClaimList();
    renderClaimDetail(updated);
    const act = REVIEW_ACTIONS.find((a) => a.id === actionId);
    showToast(`Décision enregistrée : ${act.label}.`);
  } catch (err) {
    showToast(`Décision non enregistrée : ${err.message}`, true);
    confirmBtn.disabled = false;
    confirmBtn.textContent = REVIEW_ACTIONS.find((a) => a.id === actionId)?.label || "Confirmer";
    document.querySelectorAll("[data-review-action]").forEach((b) => { b.disabled = Boolean(state.selectedDetail?.reviewed_at); });
  }
}

/* -------------------- Mode démo : exemples et amorçage -------------------- */

async function seedClaims() {
  const buttons = [document.getElementById("btn-seed-top")].filter(Boolean);
  const originals = buttons.map((b) => b.innerHTML);
  buttons.forEach((b) => { b.disabled = true; b.innerHTML = `<span class="btn-spinner" aria-hidden="true"></span> Chargement…`; });
  try {
    const offlineFlag = state.executionMode === "offline" ? "true" : "false";
    const seeded = await apiJson(`/api/claims/seed?offline=${offlineFlag}`, { method: "POST" });
    await loadHealth();
    switchView("queue");
    await loadClaims(seeded[0]?.claim_id || "CLM-SYN-001");
    showToast(`${seeded.length} dossiers d'exemple chargés.`);
    setDemoOpen(false);
  } catch (err) {
    showToast(`Chargement impossible : ${err.message}`, true);
  } finally {
    buttons.forEach((b, i) => { b.disabled = false; b.innerHTML = originals[i] ?? b.textContent; });
  }
}

function generateClaimId() {
  const now = new Date();
  const stamp = `${now.getFullYear()}${String(now.getMonth() + 1).padStart(2, "0")}${String(now.getDate()).padStart(2, "0")}`;
  const rand = String(Math.floor(100 + Math.random() * 900));
  return `CLM-${stamp}-${rand}`;
}

function setGeneratedClaimId(value) {
  const hidden = document.getElementById("f-claim-id");
  const display = document.getElementById("gen-claim-id");
  if (hidden) hidden.value = value;
  if (display) display.textContent = value;
  return value;
}

function buildSampleSvgFile(name, title, desc) {
  const xml = `<svg xmlns="http://www.w3.org/2000/svg" width="600" height="340" viewBox="0 0 600 340"><title>${esc(title)}</title><desc>${esc(desc)}</desc><rect width="600" height="340" fill="#F6F5F1"/><rect x="80" y="90" width="440" height="160" rx="14" fill="#FFFFFF" stroke="#00008F" stroke-width="3.5"/><circle cx="230" cy="175" r="36" fill="none" stroke="#B91C1C" stroke-width="4" stroke-dasharray="10 6"/><text x="32" y="48" font-family="sans-serif" font-size="20" font-weight="700" fill="#111827">${esc(title)}</text><text x="32" y="305" font-family="monospace" font-size="14" fill="#4B5563">${esc(desc)}</text></svg>`;
  return new File([xml], name, { type: "image/svg+xml" });
}

function buildDeterministicPngFile(name) {
  const canvas = document.createElement("canvas");
  canvas.width = 320;
  canvas.height = 240;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#F8FAFC";
  ctx.fillRect(0, 0, 320, 240);
  ctx.strokeStyle = "#111827";
  ctx.lineWidth = 3;
  for (let x = 20; x < 320; x += 28) {
    ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, 240); ctx.stroke();
  }
  ctx.fillStyle = "#B91C1C";
  ctx.fillRect(70, 75, 180, 90);
  ctx.fillStyle = "#FFFFFF";
  ctx.font = "bold 16px monospace";
  ctx.fillText("SAMPLE-PANEL-HASH", 82, 125);
  return new Promise((resolve) => {
    canvas.toBlob((blob) => resolve(new File([blob], name, { type: "image/png" })), "image/png");
  });
}

function buildSampleEstimateTxt(name, ref, zone, amount, dateStr) {
  const body = `DEVIS DE REPARATION\nReference : ${ref}\nZone : ${zone}\nMontant total TTC : ${amount} EUR\nDate du devis : ${dateStr}\n`;
  return new File([body], name, { type: "text/plain" });
}

const PRESET_LABELS = {
  valid_collision: "Collision valide",
  inflated_fraud: "Fraude gonflée",
  mechanical_excluded: "Panne exclue",
  duplicate_image: "Image dupliquée",
};

async function applyPreset(presetName) {
  state.allowInvalidDemoSubmit = false;
  const pid = document.getElementById("f-policy-id");
  const dateEl = document.getElementById("f-date");
  const amtEl = document.getElementById("f-amount");
  const descEl = document.getElementById("f-desc");

  if (presetName === "valid_collision") {
    setGeneratedClaimId(`CLM-UI-COV-${String(Date.now()).slice(-3)}`);
    pid.value = "POL-SYN-AUTO-001";
    dateEl.value = "2026-11-17";
    amtEl.value = "1850";
    descEl.value = "Impact latéral en stationnement sur l'aile avant gauche.";
    state.stagedImages = [buildSampleSvgFile("damage-left-side.svg", "Portiere avant gauche - deformation moderee", "Choc lateral aile et portiere avant gauche")];
    state.stagedDocs = [buildSampleEstimateTxt("repair-estimate.txt", "DEV-101", "aile avant gauche et portiere avant gauche", 1850, "2026-11-18")];
  } else if (presetName === "inflated_fraud") {
    setGeneratedClaimId(`CLM-UI-FRD-${String(Date.now()).slice(-3)}`);
    pid.value = "POL-SYN-AUTO-003";
    dateEl.value = "2026-11-25";
    amtEl.value = "9800";
    descEl.value = "Dommages importants déclarés après un choc nocturne sur l'aile avant gauche.";
    state.stagedImages = [buildSampleSvgFile("damage-left-side.svg", "Portiere avant gauche - deformation moderee", "Impact modere lateral gauche")];
    state.stagedDocs = [buildSampleEstimateTxt("repair-estimate.txt", "DEV-102", "aile avant gauche", 1850, "2026-11-18")];
  } else if (presetName === "mechanical_excluded") {
    setGeneratedClaimId(`CLM-UI-MECH-${String(Date.now()).slice(-3)}`);
    pid.value = "POL-SYN-AUTO-004";
    dateEl.value = "2026-11-28";
    amtEl.value = "3100";
    descEl.value = "Panne moteur sans collision.";
    state.stagedImages = [];
    state.stagedDocs = [buildSampleEstimateTxt("engine-quote.txt", "DEV-103", "engine block", 3100, "2026-11-29")];
  } else if (presetName === "duplicate_image") {
    state.dupRunCount += 1;
    setGeneratedClaimId(`CLM-UI-DUP-${String(state.dupRunCount).padStart(3, "0")}`);
    pid.value = "POL-SYN-AUTO-001";
    dateEl.value = "2026-11-17";
    amtEl.value = "1850";
    descEl.value = "Collision latérale sur l'aile avant gauche (démonstration doublon).";
    state.stagedImages = [await buildDeterministicPngFile("duplicate_damage_sample.png")];
    state.stagedDocs = [buildSampleEstimateTxt("repair-estimate.txt", "DEV-104", "aile avant gauche", 1850, "2026-11-18")];
  } else {
    return;
  }

  renderStagedChips("images");
  renderStagedChips("docs");
  updateDescCounter();
  validateIncidentDate(false);
  switchView("submit");
  showStep(1);
  setDemoOpen(false);
  showToast(`Exemple chargé : ${PRESET_LABELS[presetName] || presetName}.`);
}

/* -------------------- Nouvelle déclaration : assistant 3 étapes -------------------- */

function formatFileSize(bytes) {
  const n = Number(bytes || 0);
  if (!Number.isFinite(n) || n <= 0) return "0 o";
  if (n < 1024) return `${n} o`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1).replace(".", ",")} Ko`;
  return `${(n / (1024 * 1024)).toFixed(2).replace(".", ",")} Mo`;
}

const DOC_PLACEHOLDER_ICON = `<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M6 3h8l4 4v14H6V3z" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/><path d="M14 3v4h4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>`;
const MAX_FILE_BYTES = 25 * 1024 * 1024;

function renderStagedChips(kind) {
  const files = kind === "images" ? state.stagedImages : state.stagedDocs;
  const container = document.getElementById(kind === "images" ? "chips-images" : "chips-docs");
  if (!container) return;
  container.querySelectorAll("img.file-thumb").forEach((img) => {
    if (img.src && img.src.startsWith("blob:")) URL.revokeObjectURL(img.src);
  });
  container.innerHTML = files
    .map((f, idx) => {
      const thumb =
        kind === "images"
          ? `<img class="file-thumb" src="${esc(URL.createObjectURL(f))}" alt="" />`
          : `<span class="file-thumb-placeholder" aria-hidden="true">${DOC_PLACEHOLDER_ICON}</span>`;
      const tooBig = f.size > MAX_FILE_BYTES;
      return `
      <span class="file-chip">
        ${thumb}
        <span class="file-chip-main">
          <span class="file-chip-name" title="${esc(f.name)}">${esc(f.name)}</span>
          <span class="file-size tabular">${esc(formatFileSize(f.size))} · <span class="file-status ${tooBig ? "bad" : ""}">${tooBig ? "Trop lourd" : "Prêt à envoyer"}</span></span>
        </span>
        <button type="button" data-remove-kind="${kind}" data-remove-idx="${idx}" aria-label="Retirer ${esc(f.name)}">&times;</button>
      </span>`;
    })
    .join("");
  container.querySelectorAll("button").forEach((btn) => {
    btn.addEventListener("click", () => {
      const i = Number(btn.dataset.removeIdx);
      if (btn.dataset.removeKind === "images") state.stagedImages.splice(i, 1);
      else state.stagedDocs.splice(i, 1);
      renderStagedChips(btn.dataset.removeKind);
      updateStep2Warning();
    });
  });
}

function updateDescCounter() {
  const descEl = document.getElementById("f-desc");
  const counterEl = document.getElementById("desc-counter");
  if (!descEl || !counterEl) return;
  counterEl.textContent = `${descEl.value.length} / 600`;
}

function setFieldHint(hintId, inputId, message, invalid) {
  const hint = document.getElementById(hintId);
  const input = document.getElementById(inputId);
  if (hint) {
    hint.textContent = message;
    hint.classList.toggle("invalid", Boolean(invalid));
  }
  input?.classList.toggle("invalid", Boolean(invalid));
  return !invalid;
}

function localTodayIso() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

function validateIncidentDate(showHint = true) {
  const dateEl = document.getElementById("f-date");
  if (!dateEl) return true;
  const today = localTodayIso();
  dateEl.max = today;
  if (!dateEl.value) {
    if (showHint) setFieldHint("f-date-hint", "f-date", "La date de l'incident est requise.", true);
    return false;
  }
  const isFuture = dateEl.value > today;
  if (showHint) {
    setFieldHint("f-date-hint", "f-date", "La date ne peut pas être dans le futur.", isFuture);
  }
  return !isFuture;
}

function validatePolicy(showHint = true) {
  const el = document.getElementById("f-policy-id");
  if (!el) return true;
  const ok = el.value.trim().length >= 3;
  if (showHint) setFieldHint("f-policy-hint", "f-policy-id", ok ? "Police du contrat d'assurance automobile." : "Saisissez le numéro de police (au moins 3 caractères).", !ok);
  return ok;
}

function validateAmount(showHint = true) {
  const el = document.getElementById("f-amount");
  if (!el) return true;
  const v = Number(el.value);
  const ok = el.value !== "" && Number.isFinite(v) && v >= 0;
  if (showHint) setFieldHint("f-amount-hint", "f-amount", ok ? "Montant estimé des réparations, supérieur ou égal à 0." : "Saisissez un montant supérieur ou égal à 0.", !ok);
  return ok;
}

function updateStep2Warning() {
  const warn = document.getElementById("step2-missing-warn");
  if (!warn) return;
  warn.hidden = state.stagedImages.length > 0 && state.stagedDocs.length > 0;
}

function validateDescription() {
  const el = document.getElementById("f-desc");
  const ok = Boolean(el?.value.trim());
  setFieldHint(
    "f-desc-hint",
    "f-desc",
    ok
      ? "600 caractères maximum · utilisée pour détecter automatiquement le type et la zone."
      : "Décrivez brièvement les circonstances de l'incident.",
    !ok
  );
  return ok;
}

function validateStep1() {
  if (state.allowInvalidDemoSubmit) return true;
  const results = [validatePolicy(true), validateIncidentDate(true), validateAmount(true), validateDescription()];
  if (!results.every(Boolean)) {
    showToast("Certaines informations du sinistre sont incomplètes ou invalides.", true);
    const firstInvalid = document.querySelector("#submit-claim-form .input.invalid, #submit-claim-form .textarea.invalid");
    firstInvalid?.focus();
    return false;
  }
  return true;
}

function renderRecap() {
  const recap = document.getElementById("step3-recap");
  if (!recap) return;
  const amount = fmtEUR(document.getElementById("f-amount")?.value);
  const filesLine = (files) =>
    files.length ? files.map((f) => `${f.name} (${formatFileSize(f.size)})`).join(", ") : "Aucun fichier";
  recap.innerHTML = `
    <table class="recap-table"><tbody>
      <tr><th scope="row">Dossier n°</th><td class="mono">${esc(document.getElementById("f-claim-id")?.value || "-")}</td></tr>
      <tr><th scope="row">Police</th><td class="mono">${esc(document.getElementById("f-policy-id")?.value || "-")}</td></tr>
      <tr><th scope="row">Date de l'incident</th><td>${esc(fmtDateFR(document.getElementById("f-date")?.value))}</td></tr>
      <tr><th scope="row">Montant déclaré</th><td class="tabular">${esc(amount ?? "-")}</td></tr>
      <tr><th scope="row">Description</th><td>${esc(document.getElementById("f-desc")?.value.trim() || "-")}</td></tr>
      <tr><th scope="row">Type et zone</th><td>Détectés automatiquement à l'analyse</td></tr>
      <tr><th scope="row">Photos</th><td>${esc(filesLine(state.stagedImages))}</td></tr>
      <tr><th scope="row">Devis / facture</th><td>${esc(filesLine(state.stagedDocs))}</td></tr>
    </tbody></table>`;
}

function showStep(step) {
  state.wizardStep = step;
  document.querySelectorAll("[data-step-panel]").forEach((panel) => {
    panel.hidden = Number(panel.dataset.stepPanel) !== step;
  });
  document.querySelectorAll(".step-dot").forEach((dot) => {
    const n = Number(dot.dataset.stepDot);
    dot.classList.toggle("active", n === step);
    dot.classList.toggle("done", n < step);
  });
  if (step === 2) updateStep2Warning();
  if (step === 3) {
    renderRecap();
    const progress = document.getElementById("analysis-progress");
    if (progress) {
      progress.hidden = true;
      progress.querySelectorAll("[data-analysis-step]").forEach((li) => li.classList.remove("current", "done"));
    }
  }
  document.getElementById("view-submit")?.scrollTo({ top: 0 });
}

function setupDropzone(dropId, inputId, kind) {
  const zone = document.getElementById(dropId);
  const input = document.getElementById(inputId);
  if (!zone || !input) return;
  const addFiles = (fileList) => {
    const accepted = [];
    Array.from(fileList || []).forEach((f) => {
      if (f.size > MAX_FILE_BYTES) {
        showToast(`Fichier refusé : ${f.name} dépasse 25 Mo.`, true);
      } else if (!f.size) {
        showToast(`Fichier refusé : ${f.name} est vide ou illisible.`, true);
      } else {
        accepted.push(f);
      }
    });
    if (kind === "images") state.stagedImages.push(...accepted);
    else state.stagedDocs.push(...accepted);
    renderStagedChips(kind);
    updateStep2Warning();
  };
  zone.addEventListener("click", () => input.click());
  zone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      input.click();
    }
  });
  input.addEventListener("change", () => {
    addFiles(input.files);
    input.value = "";
  });
  zone.addEventListener("dragover", (e) => { e.preventDefault(); zone.classList.add("dragover"); });
  zone.addEventListener("dragleave", () => zone.classList.remove("dragover"));
  zone.addEventListener("drop", (e) => {
    e.preventDefault();
    zone.classList.remove("dragover");
    addFiles(e.dataTransfer?.files);
  });
}

async function submitClaimPipeline() {
  const btn = document.getElementById("btn-run-pipeline");
  if (!validateStep1()) {
    showStep(1);
    return;
  }
  const claim = {
    claim_id: document.getElementById("f-claim-id").value.trim() || generateClaimId(),
    policy_id: document.getElementById("f-policy-id").value.trim(),
    incident: {
      date: document.getElementById("f-date").value,
      description: document.getElementById("f-desc").value.trim(),
    },
    estimated_amount_eur: Number(document.getElementById("f-amount").value || 0),
    attachments: [],
    reported_by: "policyholder",
  };

  const offlineFlag = state.executionMode === "offline" ? "true" : "false";
  const fd = new FormData();
  fd.append("offline", offlineFlag);
  fd.append("claim_json", JSON.stringify(claim));
  state.stagedImages.forEach((f) => fd.append("images", f, f.name));
  state.stagedDocs.forEach((f) => fd.append("documents", f, f.name));

  btn.disabled = true;
  btn.innerHTML = `<span class="btn-spinner" aria-hidden="true"></span> Analyse en cours…`;
  const progress = document.getElementById("analysis-progress");
  progress.hidden = false;
  try {
    const res = await apiJson(`/api/claims/evaluate?offline=${offlineFlag}`, { method: "POST", body: fd, timeoutMs: 120000 });
    state.stagedImages = [];
    state.stagedDocs = [];
    renderStagedChips("images");
    renderStagedChips("docs");
    setGeneratedClaimId(generateClaimId());
    switchView("queue");
    await loadHealth();
    await loadClaims(res.claim_id);
    showToast(`Déclaration analysée : ${DECISION_LABELS[String(res.decision?.decision || "").toLowerCase()] || res.decision?.decision || ""}.`);
  } catch (err) {
    showToast(`Analyse impossible : ${err.message}`, true);
  } finally {
    state.allowInvalidDemoSubmit = false;
    progress.hidden = true;
    btn.disabled = false;
    btn.textContent = "Lancer l'analyse";
  }
}

/* -------------------- Évaluation -------------------- */

function renderMetricsError() {
  const message = `
    <div class="chart-empty" style="grid-column:1/-1">
      <p><strong>Rapport d'évaluation indisponible.</strong></p>
      <p>Le service n'a pas répondu et aucun rapport statique n'est accessible. Vérifiez que le serveur est démarré, puis réessayez.</p>
      <p>Pour générer le rapport : <code class="mono">python -m backend.eval_runner --offline --output results/eval-report.json</code></p>
      <button type="button" class="btn btn-secondary" id="btn-retry-metrics-inner">Réessayer</button>
    </div>`;
  const kpis = document.getElementById("metrics-kpis");
  if (kpis) kpis.innerHTML = message;
  ["chart-sweep", "chart-vision", "card-confusion", "card-ablations"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.innerHTML = `<p class="chart-empty">Données indisponibles pour le moment.</p>`;
  });
  const scope = document.getElementById("metrics-scope-tag");
  if (scope) scope.textContent = "Rapport indisponible";
  const retry = document.getElementById("btn-retry-metrics");
  if (retry) retry.hidden = false;
  document.getElementById("btn-retry-metrics-inner")?.addEventListener("click", () => loadMetricsDashboard(true));
}

function renderMetrics(data, source) {
  const evalRep = data?.eval_report || {};
  const off = evalRep.official_regression || {};
  const syn = evalRep.synthetic_benchmark || {};
  const fraud = evalRep.fraud_metrics || {};
  const ops = evalRep.operations || {};
  const vision = data?.vision_metrics || evalRep.vision_metrics || {};
  const queue = data?.queue_counts || {};
  const generatedAt = evalRep.metadata?.generated_at || data?.generated_at || null;
  const reportDateFr = generatedAt ? fmtDateFR(generatedAt) : "date inconnue";

  const scopeTag = document.getElementById("metrics-scope-tag");
  if (scopeTag) {
    scopeTag.textContent = `Rapport du ${reportDateFr} · ${off.n_cases || 4} cas officiels · ${syn.n_cases || 0} cas synthétiques`;
  }
  const banner = document.getElementById("metrics-stale-banner");
  if (banner) {
    banner.hidden = source !== "static";
    if (source === "static") {
      banner.textContent = `Données du dernier rapport (hors ligne), jointes à l'interface (générées le ${reportDateFr}). Le serveur d'évaluation n'a pas répondu.`;
    }
  }
  const retry = document.getElementById("btn-retry-metrics");
  if (retry) retry.hidden = source === "api";

  const footer = document.getElementById("metrics-context-banner");
  if (footer) {
    footer.innerHTML = `<strong>Limites :</strong> jeu de test synthétique de ${esc(syn.n_cases || 0)} cas, dont les étiquettes ont été écrites avec les règles du système. Un score de 100 % vaut donc comme contrôle de non-régression, pas comme preuve de performance sur des dossiers réels. La vision (photos réelles externes) affiche un mAP@0,5 de ${Number(vision.mAP50 || 0).toFixed(4).replace(".", ",")} : cette partie reste la plus fragile.`;
  }

  const latVal = ops.median_latency_ms ?? ops.avg_latency_ms;
  const kpis = [
    {
      label: "Exactitude de la décision (suite officielle)",
      val: off.accuracy !== undefined && off.n_cases ? `${Math.round(off.accuracy * off.n_cases)} / ${off.n_cases}` : "-",
      sub: off.all_passed ? "Tous les cas officiels sont conformes" : "Des écarts subsistent",
    },
    {
      label: "Non-régression (règles synthétiques)",
      val: syn.accuracy !== undefined ? pctFr(syn.accuracy) : "-",
      sub: `${syn.n_cases || 0} cas perturbés, étiquettes issues des règles`,
    },
    {
      label: "Taux de revue humaine",
      val: syn.human_review_rate !== undefined ? pctFr(syn.human_review_rate) : "-",
      sub: "Part des dossiers non décidés automatiquement",
    },
    {
      label: "Précision sur les dossiers automatisés",
      val: syn.automatic_routing_precision !== undefined ? pctFr(syn.automatic_routing_precision) : "-",
      sub: `Paiements automatiques erronés : ${pctFr(syn.false_auto_payout_rate, 1)}`,
    },
    {
      label: "Citations vérifiées",
      val: syn.citation_validity_rate !== undefined ? pctFr(syn.citation_validity_rate) : "-",
      sub: `Décisions sans citation : ${pctFr(syn.uncited_decision_rate, 1)}`,
    },
    {
      label: "Latence médiane (hors ligne)",
      val: latVal !== undefined && latVal !== null ? fmtLatency(latVal) : "-",
      sub: `${syn.n_cases || 0} cas · rapport du ${reportDateFr}`,
    },
  ];
  const kpisEl = document.getElementById("metrics-kpis");
  if (kpisEl) {
    kpisEl.innerHTML = kpis
      .map(
        (k) => `
        <div class="kpi-cell">
          <div class="figure-label">${esc(k.label)}</div>
          <div class="kpi-num tabular">${esc(k.val)}</div>
          <div class="kpi-sub">${esc(k.sub)}</div>
        </div>`
      )
      .join("");
  }

  renderThresholdSweepChart(document.getElementById("chart-sweep"), evalRep.threshold_sweep || []);
  const visionBadge = document.getElementById("vision-summary-badge");
  if (visionBadge) {
    visionBadge.textContent = vision.mAP50 ? `mAP@0,5 = ${Number(vision.mAP50).toFixed(4).replace(".", ",")}` : "";
  }
  renderVisionApChart(document.getElementById("chart-vision"), vision);

  const cm = fraud.confusion_matrix || {};
  const seuil = document.getElementById("fraud-threshold-badge");
  if (seuil) seuil.textContent = `Pipeline complet · Seuil ${Number(fraud.threshold ?? 0.6).toFixed(2).replace(".", ",")}`;
  const byDec = queue.by_decision || {};
  const byRev = queue.by_review_status || {};
  const queueLine = [
    ...Object.entries(byDec).map(
      ([k, v]) => `<span><span class="status-label status-${esc(k)}"><span class="status-dot" aria-hidden="true"></span>${esc(DECISION_LABELS[k] || k)}</span> <span class="tabular">${esc(v)}</span></span>`
    ),
    ...Object.entries(byRev).map(([k, v]) => `<span>${esc(REVIEW_LABELS[k] || k)} : <span class="tabular">${esc(v)}</span></span>`),
  ].join("");
  const confusionEl = document.getElementById("card-confusion");
  if (confusionEl) {
    confusionEl.innerHTML = `
      <table class="cm-table">
        <thead><tr><th></th><th>Fraude détectée</th><th>Fraude non détectée</th></tr></thead>
        <tbody>
          <tr>
            <th>Fraude réelle</th>
            <td class="cm-good"><div class="cm-big tabular">${esc(cm.tp ?? 0)}</div><div class="cm-tag">Vrais positifs</div></td>
            <td class="cm-bad"><div class="cm-big tabular">${esc(cm.fn ?? 0)}</div><div class="cm-tag">Faux négatifs</div></td>
          </tr>
          <tr>
            <th>Pas de fraude</th>
            <td class="cm-bad"><div class="cm-big tabular">${esc(cm.fp ?? 0)}</div><div class="cm-tag">Faux positifs</div></td>
            <td class="cm-good"><div class="cm-big tabular">${esc(cm.tn ?? 0)}</div><div class="cm-tag">Vrais négatifs</div></td>
          </tr>
        </tbody>
      </table>
      <p class="cell-note">Suite officielle : ${off.n_cases ? `${Math.round((off.accuracy || 0) * off.n_cases)} / ${off.n_cases}` : "-"} décisions conformes, dont les 4 dossiers de démonstration.</p>
      ${queueLine ? `<div class="queue-summary-line"><strong style="color:var(--ink)">File en cours</strong>${queueLine}</div>` : ""}`;
  }

  const ablSection = document.getElementById("section-ablations");
  const ablEl = document.getElementById("card-ablations");
  const ablations = Array.isArray(evalRep.ablations) ? evalRep.ablations : null;
  if (ablSection) ablSection.hidden = !(ablations && ablations.length);
  if (ablEl && ablations && ablations.length) {
    ablEl.innerHTML = `
      <div class="table-wrap" style="overflow-x:auto">
        <table class="fields-table"><tbody>
          ${ablations
            .map((a) => `<tr><th scope="row">${esc(a.variante || a.name || a.label || "Variante")}</th><td>${esc(a.note || (a.accuracy !== undefined ? `Exactitude ${pctFr(a.accuracy)}` : ""))}</td></tr>`)
            .join("")}
        </tbody></table>
      </div>`;
  }
}

async function loadMetricsDashboard(force = false) {
  if (state.metricsLoading && !force) return;
  state.metricsLoading = true;
  try {
    try {
      const data = await apiJson("/api/metrics", { timeoutMs: 8000 });
      if (!data?.eval_report && !data?.vision_metrics) throw new Error("Rapport vide renvoyé par le service.");
      renderMetrics(data, "api");
      return;
    } catch {
      const resp = await fetch("/reports/latest.json", { cache: "no-store" });
      if (!resp.ok) throw new Error("Rapport statique indisponible.");
      const data = await resp.json();
      renderMetrics(data, "static");
    }
  } catch {
    renderMetricsError();
  } finally {
    state.metricsLoading = false;
  }
}

/* -------------------- Initialisation -------------------- */

function init() {
  document.querySelectorAll(".nav-tab").forEach((tab) => {
    tab.addEventListener("click", () => switchView(tab.dataset.view));
  });

  document.getElementById("btn-open-demo")?.addEventListener("click", () => setDemoOpen(true));
  document.getElementById("btn-new-claim")?.addEventListener("click", () => switchView("submit"));
  document.getElementById("btn-back-queue")?.addEventListener("click", () => switchView("queue"));
  document.getElementById("btn-close-demo")?.addEventListener("click", () => setDemoOpen(false));
  document.getElementById("demo-scrim")?.addEventListener("click", () => setDemoOpen(false));
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      setDemoOpen(false);
      if (!document.getElementById("review-modal")?.hidden) closeReviewModal();
    }
  });
  if (new URLSearchParams(window.location.search).get("demo") === "1") setDemoOpen(true);

  document.getElementById("mode-btn-offline")?.addEventListener("click", () => {
    setExecutionMode("offline", true);
    showToast("Mode hors ligne : règles déterministes locales.");
  });
  document.getElementById("mode-btn-live")?.addEventListener("click", () => {
    setExecutionMode("live", true);
    showToast(`Mode LLM en direct (${state.llmModel}).`);
  });

  document.getElementById("btn-seed-top")?.addEventListener("click", seedClaims);

  document.getElementById("queue-search")?.addEventListener("input", (e) => {
    state.search = e.target.value;
    renderClaimList();
  });

  document.querySelectorAll("#queue-filters .filter-seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.filter = btn.dataset.filter;
      document.querySelectorAll("#queue-filters .filter-seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
      renderClaimList();
    });
  });

  document.querySelectorAll("[data-preset]").forEach((btn) => {
    btn.addEventListener("click", () => applyPreset(btn.dataset.preset));
  });

  document.querySelectorAll("[data-edge]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const descEl = document.getElementById("f-desc");
      if (!descEl) return;
      switchView("submit");
      showStep(1);
      setDemoOpen(false);
      if (btn.dataset.edge === "invalid_input") {
        state.allowInvalidDemoSubmit = true;
        descEl.value = "";
        showToast("Cas limite démo : description vidée. Vous pouvez continuer pour tester le renvoi en revue.");
      } else if (btn.dataset.edge === "low_quality") {
        state.allowInvalidDemoSubmit = false;
        descEl.value = "Photo floue, détails illisibles.";
        showToast("Cas limite démo : description minimale. Joignez une photo floue pour tester le contrôle qualité.");
      }
      updateDescCounter();
      validateDescription();
      descEl.focus();
    });
  });

  document.querySelectorAll("#review-modal-notes").forEach((el) => {
    el.addEventListener("input", () => {
      const contrary = state.pendingAction && state.pendingAction.actionId !== state.pendingAction.recommendedId;
      const ok = !contrary || el.value.trim().length >= 4;
      document.getElementById("review-modal-confirm").disabled = !ok;
      const hint = document.getElementById("review-modal-hint");
      hint.textContent = contrary && !ok ? "Précisez le motif (au moins quelques mots) : il sera inscrit au journal d'audit." : "";
      hint.classList.toggle("invalid", contrary && !ok);
    });
  });
  document.getElementById("review-modal-cancel")?.addEventListener("click", closeReviewModal);
  document.getElementById("review-modal-confirm")?.addEventListener("click", confirmReviewAction);
  document.getElementById("review-modal")?.addEventListener("click", (e) => {
    if (e.target.id === "review-modal") closeReviewModal();
  });

  document.getElementById("f-desc")?.addEventListener("input", updateDescCounter);
  document.getElementById("f-date")?.addEventListener("change", () => validateIncidentDate(true));
  document.getElementById("f-date")?.addEventListener("blur", () => validateIncidentDate(true));
  document.getElementById("f-policy-id")?.addEventListener("blur", () => validatePolicy(true));
  document.getElementById("f-amount")?.addEventListener("blur", () => validateAmount(true));
  document.getElementById("f-desc")?.addEventListener("blur", () => validateDescription());

  document.getElementById("btn-step1-next")?.addEventListener("click", () => {
    if (validateStep1()) showStep(2);
  });
  document.getElementById("btn-step2-back")?.addEventListener("click", () => showStep(1));
  document.getElementById("btn-step2-next")?.addEventListener("click", () => showStep(3));
  document.getElementById("btn-step3-back")?.addEventListener("click", () => showStep(2));
  document.getElementById("btn-retry-metrics")?.addEventListener("click", () => loadMetricsDashboard(true));

  document.getElementById("submit-claim-form")?.addEventListener("submit", (e) => e.preventDefault());

  updateDescCounter();
  const dateEl = document.getElementById("f-date");
  if (dateEl && !dateEl.value) dateEl.value = localTodayIso();
  validateIncidentDate(false);
  setGeneratedClaimId(generateClaimId());
  showStep(1);

  setupDropzone("drop-images", "input-images", "images");
  setupDropzone("drop-docs", "input-docs", "docs");
  document.getElementById("btn-run-pipeline")?.addEventListener("click", submitClaimPipeline);

  document.addEventListener("click", (e) => {
    if (e.target.closest(".history-toggle")) toggleHistory();
  });
  bindHistoryToggles(document);
  applyHistoryVisibility();
  loadHealth();
  loadClaims();
}

document.addEventListener("DOMContentLoaded", init);
