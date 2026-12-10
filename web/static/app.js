"use strict";
// VeriClaim front-end: plain JavaScript, no framework and no build step, so the page works offline
// and passes the strict Content-Security-Policy set by web/app.py (no inline script or style).
const $ = (s, r = document) => r.querySelector(s);
// Every value that comes from the server (file names, OCR text, customer description) goes
// through esc() before being put in innerHTML: the text of a document must never become HTML.
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const VIEWS = [["front", "Avant"], ["rear", "Arriere"], ["left", "Cote gauche"], ["right", "Cote droit"], ["top", "Dessus"]];

// fetch wrapper: the server answers errors as {"detail": "..."} in French; we show that text
// to the user instead of a bare HTTP code.
async function api(url, opts = {}) {
  const r = await fetch(url, opts);
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.detail || `Erreur ${r.status}`);
  return body;
}

/* ---------- tabs ---------- */
document.querySelectorAll("nav button").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll("nav button").forEach((x) => x.classList.toggle("on", x === b));
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("on", t.id === "tab-" + b.dataset.tab));
}));

/* ---------- photos & lightbox ---------- */
function openLightbox(src) {
  const lb = $("#lightbox"); lb.querySelector("img").src = src; lb.classList.remove("hidden");
}
$("#lightbox").addEventListener("click", (e) => { if (e.target.tagName !== "IMG") $("#lightbox").classList.add("hidden"); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") $("#lightbox").classList.add("hidden"); });
document.addEventListener("click", (e) => {
  const img = e.target.closest(".view img");
  if (img) openLightbox(img.src);
});
// Preview of a chosen photo. createObjectURL shows the local file without uploading it, so the
// customer can check the angle before sending the form.
function wireSlot(el) {
  el.querySelector("input").addEventListener("change", (e) => {
    const f = e.target.files[0];
    el.querySelectorAll("img, .zoom").forEach((i) => i.remove());
    if (!f) return;
    const url = URL.createObjectURL(f);
    const img = document.createElement("img"); img.src = url; el.prepend(img);
    const z = document.createElement("button"); z.type = "button"; z.className = "zoom"; z.textContent = "\u{1F50D}";
    z.title = "Agrandir";
    z.addEventListener("click", (ev) => { ev.preventDefault(); ev.stopPropagation(); openLightbox(url); });
    el.appendChild(z);
  });
}

/* ---------- form ---------- */
async function loadCaptcha() {
  const c = await api("/api/captcha");
  $("#captcha-img").src = c.image;
  $("[name=captcha_token]").value = c.token;
  $("[name=captcha_answer]").value = "";
}
$("#captcha-refresh").addEventListener("click", loadCaptcha);

(async () => {
  const pol = await api("/api/policies");
  $("#policy").innerHTML = pol.map((p) => `<option value="${esc(p.policy_id)}">${esc(p.policy_id)} - ${esc(p.coverage.join(", "))} (franchise ${esc(p.deductible_eur)} EUR)</option>`).join("");
  const ph = $("#photos");
  for (const [v, label] of VIEWS) {
    const el = document.createElement("label");
    el.className = "slot";
    el.innerHTML = `<input type="file" name="photo_${v}" accept=".jpg,.jpeg,.png"><span>${label}</span>`;
    ph.appendChild(el);
  }
  ph.querySelectorAll(".slot").forEach(wireSlot);
  loadCaptcha();
  const pt = await api("/api/perturbations");
  $("#demo-perturb").innerHTML += Object.entries(pt).map(([k, v]) => `<option value="${esc(k)}">${esc(v)}</option>`).join("");
  loadEvalSummary();
})().catch((e) => { $("#form-error").textContent = e.message; });

$("#estimate").addEventListener("change", async (e) => {
  const f = e.target.files[0], fb = $("#doc-feedback");
  if (!f) return;
  fb.className = "feedback"; fb.textContent = "Classification locale en cours...";
  const fd = new FormData(); fd.append("file", f);
  try {
    const v = await api("/api/documents/classify", { method: "POST", body: fd });
    fb.className = "feedback " + v.status;
    fb.innerHTML = `<b>${esc(v.message)}</b>${v.status !== "accepted" ? "<br><i>Ce n'est qu'un controle rapide : vous pouvez quand meme envoyer le dossier.</i>" : ""}<br>Modele : <code>${esc(v.model_label ?? "n/a")}</code> (${v.model_confidence ?? "-"}) - P(quote) ${v.quote_probability ?? "-"} - contexte auto ${esc(v.context?.auto_score ?? "-")} - extraction ${esc(v.extraction_method ?? "-")}<br><small>${v.reasons.map(esc).join("<br>")}</small>`;
  } catch (err) { fb.className = "feedback rejected"; fb.textContent = err.message; }
});

$("#claim-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = $("#submit"); btn.disabled = true; btn.textContent = "Analyse...";
  $("#form-error").textContent = "";
  try {
    const job = await api("/api/claims", { method: "POST", body: new FormData(e.target) });
    const pr = $("#progress"); pr.classList.remove("hidden");
    let st;
    do {
      await new Promise((r) => setTimeout(r, 2500));
      st = await api(`/api/jobs/${encodeURIComponent(job.job_id)}`);
      pr.innerHTML = `<b>Analyse en cours (${st.elapsed_s} s)</b> - les modeles tournent en local, comptez 3 a 5 min par document sur CPU.<ol class="steps">${st.progress.map((x) => `<li>${esc(x)}</li>`).join("")}</ol>`;
    } while (st.state === "queued" || st.state === "running");
    pr.classList.add("hidden");
    if (st.state === "error") throw new Error(st.error);
    renderResult($("#result-new"), st.result);
  } catch (err) { $("#form-error").textContent = err.message; }
  finally { btn.disabled = false; btn.textContent = "Analyser le dossier"; loadCaptcha(); }
});

/* ---------- demo ---------- */
$("#demo-run").addEventListener("click", async () => {
  const b = $("#demo-run"); b.disabled = true;
  try {
    const res = await api(`/api/demo/${encodeURIComponent($("#demo-case").value)}?perturbation=${encodeURIComponent($("#demo-perturb").value)}`, { method: "POST" });
    renderResult($("#result-demo"), res);
  } catch (err) { $("#result-demo").innerHTML = `<div class="card error">${esc(err.message)}</div>`; }
  finally { b.disabled = false; }
});

/* ---------- result rendering ---------- */
function pillFor(d) {
  if (d.decision === "covered") return ["p-ok", "Couvert"];
  if (d.decision === "not_covered") return ["p-bad", "Non couvert"];
  return d.route === "fraud_review" ? ["p-bad", "Revue fraude"] : ["p-warn", "Revue humaine"];
}

function renderResult(host, res) {
  const d = res.decision, store = res.evidence_store || { evidences: [], findings: [] };
  const [pc, pl] = pillFor(d);
  const fs = d.fraud_score, thr = res.fraud_detail?.threshold ?? 0.5;
  const evIds = new Set(store.evidences.map((e) => e.evidence_id));
  const pdf = res.has_report ? `<div class="card pdfbar"><a class="btn" href="/api/claims/${encodeURIComponent(res.claim_id)}/report.pdf" download>&#128196; Telecharger le dossier de decision (PDF)</a><span class="hint">Genere a la fin de l'analyse : decision, preuves citees, fraude, verification, photos, EvidenceStore, lettre.</span></div>` : "";
  host.innerHTML = pdf + verificationHtml(res.verification) + `
  <div class="card">
    <h3>Decision (arbitre aveugle, contrat C-01..C-05)</h3>
    <div class="decision">
      <div><div class="hint">Dossier ${esc(res.claim_id)} - statut ${esc(d.status ?? res.status)}</div>
        <div class="big"><span class="pill ${pc}">${pl}</span> route <code>${esc(d.route)}</code></div>
        <p>${esc(d.explanation)}</p></div>
      <div><div class="hint">Risque de fraude (explicable)</div>
        <div class="big">${fs == null ? "non calcule" : fs.toFixed(2)} <span class="pill ${d.fraud_risk === "high" ? "p-bad" : d.fraud_risk === "low" ? "p-ok" : "p-warn"}">${esc(d.fraud_risk)}</span></div>
        <div class="meter"><i data-w="${fs ?? 0}"></i><b data-l="${thr}"></b></div><div class="hint">seuil de revue ${thr}</div>
        ${(res.fraud_detail?.signals || []).map((s) => `<div class="finding high">+${s.weight} ${esc(s.message)}</div>`).join("")}
        ${res.fraud_detail?.ml?.probability != null ? `<div class="hint">Second avis ${esc(res.fraud_detail.ml.model)} : P(fraude) = <b>${esc(res.fraud_detail.ml.probability)}</b> (appris sur ${esc(res.fraud_detail.ml.n_train)} dossiers synthetiques)</div>` : ""}</div>
      <div class="kv"><span>Montant eligible</span><b>${d.eligible_amount_eur == null ? "-" : esc(d.eligible_amount_eur) + " EUR"}</b>
        <span>Confiance</span><b>${esc(d.confidence)}</b><span>Revue humaine</span><b>${d.needs_human_review ? "oui" : "non"}</b>
        <span>Citations valides</span><b>${res.citation_check ? `${res.citation_check.citations_existing}/${res.citation_check.citations_total}` : "-"}</b>
        <span>Latence</span><b>${esc(res.timings_ms?.total ?? "-")} ms</b></div>
    </div>
    <h3>Citations (cliquer pour voir la preuve)</h3>
    <div class="chips">${(d.citations || []).map((c) => `<span class="chip ${c.startsWith("C-") ? "clause" : ""}" data-ref="${esc(c.startsWith("C-") ? "ev-clause-" + c.toLowerCase() : c)}">${esc(c)}${!c.startsWith("C-") && !evIds.has(c) ? " (absent!)" : ""}</span>`).join("") || "<i>aucune</i>"}</div>
    ${res.regeneration?.attempted ? `<div class="hint">Premiere sortie de l'arbitre rejetee (${esc((res.regeneration.first_errors || []).join("; "))}) : regeneration ${res.regeneration.succeeded ? "reussie" : "en echec, revue humaine"}.</div>` : ""}
  </div>
  ${res.reused_photos?.length ? `<div class="card"><h3>Photos deja utilisees dans un autre dossier</h3>${res.reused_photos.map((m) => `<div class="finding ${m.same_accident ? "medium" : "high"}">${m.same_accident ? "Redepot du meme sinistre (meme police, meme date) - doublon possible : " : ""}<b>${esc(m.file)}</b> = <b>${esc(m.other_file)}</b> du dossier <code>${esc(m.other_claim)}</code> (${m.exact ? "copie exacte" : `quasi identique, ${esc(m.hamming)}/64 bits differents`})</div>`).join("")}<div class="hint">Signal de fraude classique, pas une preuve : un gestionnaire verifie. Meme police et meme date de sinistre = redepot du meme dossier (information seulement).</div></div>` : ""}
  ${res.images?.length ? `<div class="card"><h3>Analyse des photos</h3><div class="views">${res.images.map((v) => viewCard(res.claim_id, v)).join("")}</div>${res.cost_estimate ? `<div class="hint">Estimation indicative du cout d'apres les photos (grille synthetique) : <b>${esc(res.cost_estimate.low_eur)} - ${esc(res.cost_estimate.high_eur)} EUR</b>${res.cost_comparison ? " - " + esc(res.cost_comparison) : ""}</div>` : ""}</div>` : ""}
  ${res.audio?.length ? `<div class="card"><h3>Declaration audio</h3>${res.audio.map((a) => `<div class="finding ${a.status === "ok" ? "" : "medium"}"><b>${esc(a.file)}</b> : ${esc(a.status)} ${a.engine ? "- " + esc(a.engine) : ""}${a.transcript ? `<br><i>"${esc(a.transcript.slice(0, 600))}"</i><br><span class="hint">dates : ${esc((a.dates_mentioned || []).join(", ") || "-")} - cotes : ${esc((a.sides_mentioned || []).join(", ") || "-")} - pieces : ${esc((a.parts_mentioned || []).join(", ") || "-")}</span>` : ""}</div>`).join("")}</div>` : ""}
  ${res.documents?.length ? `<div class="card"><h3>Documents</h3>${res.documents.map((x) => `<div class="finding ${x.status === "accepted" ? "" : "medium"}"><b>${esc(x.file)}</b> : ${esc(x.status)} ${x.verdict ? `- modele <code>${esc(x.verdict.model_label)}</code> ${esc(x.verdict.model_confidence)} ; ${x.verdict.reasons.map(esc).join(" ")}` : esc((x.issues || []).join("; "))}</div>`).join("")}</div>` : ""}
  <div class="card"><h3>Constats de coherence (${esc(store.consistency?.status ?? "-")})</h3>
    ${(store.findings || []).map((f) => `<div class="finding ${esc(f.severity)}"><b>${esc(f.kind)}/${esc(f.code)}</b> ${esc(f.message)} <span class="hint">[${f.evidence_ids.map(esc).join(", ")}]</span></div>`).join("") || "<i>aucun</i>"}</div>
  <div class="card"><h3>EvidenceStore (${store.evidences.length} preuves) - seule entree de l'arbitre</h3>
    <table><thead><tr><th>evidence_id</th><th>source</th><th>affirmation</th><th>conf.</th><th>methode</th></tr></thead><tbody>
    ${store.evidences.map((e) => `<tr id="row-${esc(e.evidence_id)}"><td><code>${esc(e.evidence_id)}</code></td><td>${esc(e.source_type)}<br><span class="hint">${esc(e.source_ref)}</span></td><td>${esc(e.claim)}</td><td>${esc(e.confidence)}</td><td class="hint">${esc(e.attributes?.method ?? "")}</td></tr>`).join("")}
    </tbody></table></div>
  ${res.letter ? `<div class="card"><h3>Projet de lettre</h3><pre class="letter">${esc(res.letter)}</pre></div>` : ""}`;
  host.querySelectorAll(".meter i").forEach((i) => {
    const w = +i.dataset.w; i.style.width = `${w * 100}%`;
    i.style.background = i.closest(".bars") ? (w >= 0.8 ? "#1e7f4f" : w >= 0.5 ? "#d08a19" : "#b3261e")
      : (w >= thr ? "#b3261e" : w >= 0.25 ? "#d08a19" : "#1e7f4f");
  });
  host.querySelectorAll(".meter b").forEach((b) => { b.style.left = `${b.dataset.l * 100}%`; });
  host.querySelectorAll(".chip").forEach((c) => c.addEventListener("click", () => {
    const row = host.querySelector(`#row-${CSS.escape(c.dataset.ref)}`);
    if (row) { row.scrollIntoView({ behavior: "smooth", block: "center" }); row.classList.add("flash"); setTimeout(() => row.classList.remove("flash"), 1500); }
  }));
  host.scrollIntoView({ behavior: "smooth" });
}

const STATUS_FR = { VERIFIED: "VERIFIE", NEEDS_REVIEW: "A REVOIR", HIGH_RISK: "RISQUE ELEVE", INCOMPLETE: "INCOMPLET" };
const SEV_FR = { critical: "PROBLEME CRITIQUE", major: "PROBLEME MAJEUR", minor: "Point mineur", info: "Information" };
const FR_STATE = { required_missing: "Franchise requise mais absente", correctly_declared: "Franchise correctement declaree",
  not_applicable: "Pas de franchise au contrat", unverifiable: "Franchise non verifiable / appliquee par VeriClaim" };

function verificationHtml(v) {
  if (!v) return "";
  if (v.error) return `<div class="card error">Verification automatique en echec : ${esc(v.error)}</div>`;
  const ev = (e) => `<div class="src">${esc(e.document)} &middot; ${esc(e.field)}${e.page ? " &middot; p." + esc(e.page) : ""} = ${esc(typeof e.value === "object" ? JSON.stringify(e.value) : e.value)}${e.confidence != null ? " (conf. " + esc(e.confidence) + ")" : ""}</div>`;
  const issues = (v.findings || []).filter((f) => f.severity !== "info").map((f) => `
    <div class="issue ${esc(f.severity)}"><h4>${esc(SEV_FR[f.severity])} : ${esc(f.title)} <span class="hint">[${esc(f.rule)}]</span></h4>
      <ul>${f.explanation.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>${f.evidence.map(ev).join("")}
      <div class="act">Action : ${esc(f.action)}</div></div>`).join("") || "<p>Aucune incoherence detectee.</p>";
  const info = (v.findings || []).filter((f) => f.severity === "info").map((f) => `<div class="finding">${esc(f.title)} : ${f.explanation.map(esc).join(" ")}</div>`).join("");
  const fr = v.franchise || {};
  const b = v.bareme;
  const ext = Object.entries(v.extractions || {}).map(([k, x]) => `<details><summary><b>${esc(k)}</b> - ${esc(x.file)} - methode <code>${esc(x.backend)}</code>${x.latency_s ? " - " + esc(x.latency_s) + " s" : ""} - type detecte : ${esc(x.detected_type)}</summary>
      ${(x.warnings || []).map((w) => `<div class="hint">&#9888; ${esc(w)}</div>`).join("")}
      <table><thead><tr><th>champ</th><th>valeur</th><th>conf.</th><th>page</th></tr></thead><tbody>
      ${Object.entries(x.fields).filter(([n]) => !n.startsWith("_")).map(([n, f]) => `<tr><td>${esc(n)}</td><td>${f.value == null ? "<i class='hint'>vide / illisible</i>" : esc(typeof f.value === "object" ? JSON.stringify(f.value) : f.value)}</td><td>${esc(f.confidence)}</td><td>${esc(f.page ?? "")}</td></tr>`).join("")}</tbody></table>
      ${x.line_items?.length ? `<table><thead><tr><th>#</th><th>designation</th><th>operation</th><th>qte</th><th>PU</th><th>montant</th></tr></thead><tbody>${x.line_items.map((l) => `<tr><td>${l.n}</td><td>${esc(l.designation)}</td><td>${esc(l.operation ?? "")}</td><td>${esc(l.quantite ?? "")}</td><td>${esc(l.prix_unitaire ?? "")}</td><td>${esc(l.montant ?? "")}</td></tr>`).join("")}</tbody></table>` : ""}
    </details>`).join("");
  return `<div class="card">
    <h2>Rapport de verification</h2>
    <div class="score"><span class="num">${v.score ?? "-"}</span><span>/ 100</span><span class="status s-${esc(v.status)}">${esc(STATUS_FR[v.status] || v.status)}</span>
      <span class="hint">${esc(v.disclaimer || "")}</span></div>
    ${v.missing?.length ? `<p class="error">Pieces manquantes : ${v.missing.map(esc).join(", ")}</p>` : ""}
    <h3>Actions recommandees</h3><ol class="steps">${(v.recommended_actions || []).map((a) => `<li>${esc(a)}</li>`).join("")}</ol>
    <h3>Incoherences et alertes</h3>${issues}${info}
    <h3>Franchise</h3><div class="finding"><b>${esc(FR_STATE[fr.state] || fr.state)}</b> - ${esc(fr.explanation || "")}${fr.expected_reimbursement != null ? ` - remboursement attendu : <b>${esc(fr.expected_reimbursement)}</b>` : ""}</div>
    ${b ? `<h3>Bareme de responsabilite (CID Maroc)</h3><div class="finding">${b.cid_case ? `<b>Cas ${b.cid_case}</b> : ${esc(b.cid_title)} - A ${b.share_A ?? "?"} % / B ${b.share_B ?? "?"} %` : `<b>${esc(b.status)}</b>`}
      ${b.needs_human ? " - <b>a confirmer par un gestionnaire</b>" : ""}<br><span class="hint">${b.reasons.map(esc).join(" | ")} - source : expertiz.ma</span></div>` : ""}
    ${ext ? `<h3>Donnees extraites (JSON structure)</h3>${ext}` : ""}
  </div>`;
}

function viewCard(cid, v) {
  const img = v.has_annotated ? `<img src="/api/claims/${encodeURIComponent(cid)}/annotated/${encodeURIComponent(v.view)}" alt="${esc(v.view)}">` : "";
  const q = v.quality || {};
  return `<div class="view">${img}<div><b>${esc(v.view)}</b> - gravite <b>${esc(v.severity)}</b> - surface endommagee ${esc(v.damaged_area_pct)} %
    ${q.usable === false ? `<div class="error">${(q.issues || []).map(esc).join("; ")}</div>` : `<div class="hint">nettete ${esc(q.sharpness ?? "-")}</div>`}
    ${(v.detections || []).map((d) => `<div>&bull; ${esc(d.damage_label)} sur <b>${esc(d.location)}</b> (${esc(d.severity)}, conf ${esc(d.confidence)}, ${esc(d.evidence_level || "")})</div>`).join("") || "<div class='hint'>aucun dommage detecte avec assez de confiance</div>"}
    ${v.rejected_detections?.length ? `<div class="hint">${v.rejected_detections.length} detection(s) ecartee(s) par la regle de plausibilite : ${v.rejected_detections.map((r) => esc(r.damage_class + " - " + r.reason)).join(" ; ")}</div>` : ""}
    ${v.health_score != null ? `<div class="hint">Score de sante du vehicule (AutoScan) : ${esc(v.health_score)}/100</div>` : ""}
    <div class="hint">${esc(v.method)}</div></div></div>`;
}

/* ---------- review ---------- */
$("#rev-load").addEventListener("click", loadQueue);
async function loadQueue() {
  const tok = $("#rev-token").value;
  try {
    const q = await api("/api/review/queue", { headers: { "X-Reviewer-Token": tok } });
    $("#rev-table tbody").innerHTML = q.map((c) => `<tr><td><code>${esc(c.claim_id)}</code></td><td>${esc(c.route)}</td><td>${esc(c.decision)}</td><td>${c.reviewed ? "oui" : "non"}</td><td><button class="ghost" data-id="${esc(c.claim_id)}">Ouvrir</button></td></tr>`).join("") || "<tr><td colspan=5>File vide</td></tr>";
    $("#rev-table").querySelectorAll("button").forEach((b) => b.addEventListener("click", () => openCase(b.dataset.id)));
  } catch (e) { $("#rev-table tbody").innerHTML = `<tr><td colspan=5 class="error">${esc(e.message)}</td></tr>`; }
}
async function openCase(id) {
  const full = await api(`/api/dossiers/${encodeURIComponent(id)}`, { headers: { "X-Reviewer-Token": $("#rev-token").value } });
  const c = { reviews: full.reviews, dossier: full.dossier };
  const host = $("#rev-detail");
  host.innerHTML = `<div class="card"><h3>Decision humaine - ${esc(id)}</h3>
    <div class="row"><select id="rev-action"><option value="approve_covered">Approuver (couvert)</option><option value="decline">Refuser</option><option value="request_documents">Demander des pieces</option><option value="confirm_fraud_investigation">Ouvrir une enquete fraude</option><option value="clear_fraud_flag">Lever le signal fraude</option></select>
    <input id="rev-note" placeholder="Motif (obligatoire pour la tracabilite)" maxlength="500"><button id="rev-save">Enregistrer</button></div>
    ${(c.reviews || []).map((r) => `<div class="finding">${esc(new Date(r.ts * 1000).toLocaleString())} - ${esc(r.reviewer)} : <b>${esc(r.action)}</b> ${esc(r.note)}</div>`).join("")}
    <p class="hint">La sortie machine n'est jamais ecrasee : la decision humaine est ajoutee a l'historique.</p></div><div id="rev-res"></div>`;
  if (c.dossier?.decision) renderResult($("#rev-res"), c.dossier);
  $("#rev-save").addEventListener("click", async () => {
    const fd = new FormData(); fd.append("action", $("#rev-action").value); fd.append("note", $("#rev-note").value);
    await api(`/api/review/${encodeURIComponent(id)}`, { method: "POST", body: fd, headers: { "X-Reviewer-Token": $("#rev-token").value } });
    openCase(id); loadQueue();
  });
}

async function loadEvalSummary() {
  let m;
  try { m = await api("/api/eval"); } catch { return; }
  const sum = m.summary || {};
  const rows = [];
  for (const [split, o] of Object.entries(sum)) {
    if (!o || o.route_accuracy == null) continue;
    rows.push(`<tr><td>${esc(split)}</td><td>${esc(o.route_accuracy)}</td><td>${esc(o.decision_accuracy)}</td><td>${esc(o.fraud_review?.f1 ?? "-")}</td><td>${esc(o.citations_existing_in_store)}</td><td>${esc(o.latency_ms_p95)} ms</td></tr>`);
  }
  const pt = sum.perturbations || {}, tr = sum.traceability || {};
  $("#eval-summary").innerHTML = `<table><thead><tr><th>jeu</th><th>route</th><th>decision</th><th>F1 fraude</th><th>citations valides</th><th>p95</th></tr></thead><tbody>${rows.join("")}</tbody></table>
    <div class="hint">Perturbations : ${esc(pt.expected_route ?? "-")} routees comme attendu - sorties falsifiees rejetees : ${esc(tr.tampered_outputs_rejected ?? "-")} - genere le ${esc(m.generated_at)}</div>
    <div class="pdfbar"><a class="btn" href="/api/eval/report.pdf" target="_blank" rel="noopener">Telecharger le rapport d'evaluation (PDF)</a></div>`;
}

/* ---------- dossier database ---------- */
const fmtTs = (t) => (t ? new Date(t * 1000).toLocaleString() : "-");
const fmtN = (v, d = 0) => (v == null ? "-" : Number(v).toFixed(d));
$("#db-load").addEventListener("click", loadDossiers);
$("#db-q").addEventListener("keydown", (e) => { if (e.key === "Enter") loadDossiers(); });
function dbToken() { return $("#db-token").value || $("#rev-token").value; }
async function loadDossiers() {
  loadDashboard();
  try {
    const r = await api(`/api/dossiers?q=${encodeURIComponent($("#db-q").value)}`, { headers: { "X-Reviewer-Token": dbToken() } });
    const st = r.stats;
    $("#db-stats").textContent = `${st.dossiers} dossier(s) - ${st.files} piece(s) (${(st.files_bytes / 1e6).toFixed(1)} Mo) - ${st.reports} PDF - base ${st.db}`;
    $("#db-table tbody").innerHTML = r.dossiers.map((d) => `<tr>
      <td><code>${esc(d.claim_id)}</code><div class="hint">${esc(d.source || "")}</div></td>
      <td>${esc(fmtTs(d.created))}</td><td>${esc(d.policy_id || "-")}</td><td>${esc(fmtN(d.declared_amount))}</td>
      <td>${esc(d.verification_status || "-")} ${d.verification_score != null ? esc(fmtN(d.verification_score, 1)) : ""}</td>
      <td>${esc(fmtN(d.fraud_score, 2))}</td><td>${esc(d.route || "-")} / ${esc(d.decision || d.status)}</td>
      <td>${esc(d.n_files)}${d.has_report ? " + PDF" : ""}${d.n_reviews ? ` - ${esc(d.n_reviews)} revue(s)` : ""}</td>
      <td><button class="ghost" data-id="${esc(d.claim_id)}">Ouvrir</button></td></tr>`).join("") || "<tr><td colspan=9>Aucun dossier</td></tr>";
    $("#db-table").querySelectorAll("button").forEach((b) => b.addEventListener("click", () => openDossier(b.dataset.id)));
  } catch (e) { $("#db-table tbody").innerHTML = `<tr><td colspan=9 class="error">${esc(e.message)}</td></tr>`; }
}
async function openDossier(id) {
  const host = $("#db-detail");
  try {
    const r = await api(`/api/dossiers/${encodeURIComponent(id)}`, { headers: { "X-Reviewer-Token": dbToken() } });
    const inp = r.input || {}, inc = inp.incident || {};
    host.innerHTML = `<div class="card"><h3>Dossier ${esc(id)}</h3>
      <div class="hint">Police ${esc(inp.policy_id || "-")} - sinistre du ${esc(inc.date || "-")} (${esc(inc.type || "-")}) - montant declare ${esc(inp.estimated_amount_eur ?? "-")} ${esc(inp.currency || "")}</div>
      <div class="hint">${esc(inc.description || "")}</div>
      <h3>Pieces deposees</h3>
      ${r.files.map((f) => `<div class="finding"><b>${esc(f.role || f.view || f.kind)}</b> - ${esc(f.filename)} (${(f.size / 1024).toFixed(0)} Ko) <span class="hint">sha256 ${esc((f.sha256 || "").slice(0, 12))}</span> ${f.stored ? `<button class="ghost" data-fid="${esc(f.id)}" data-name="${esc(f.filename)}">Ouvrir</button>` : "<i>non conservee</i>"}</div>`).join("") || "<i>aucune</i>"}
      ${r.reviews.length ? `<h3>Revues humaines</h3>${r.reviews.map((v) => `<div class="finding">${esc(fmtTs(v.ts))} - ${esc(v.reviewer)} : <b>${esc(v.action)}</b> ${esc(v.note)}</div>`).join("")}` : ""}
      </div><div id="db-res"></div>`;
    host.querySelectorAll("button[data-fid]").forEach((b) => b.addEventListener("click", async () => {
      const resp = await fetch(`/api/dossiers/${encodeURIComponent(id)}/files/${b.dataset.fid}`, { headers: { "X-Reviewer-Token": dbToken() } });
      if (!resp.ok) { b.textContent = "Fichier indisponible"; return; }
      const url = URL.createObjectURL(await resp.blob());
      const a = document.createElement("a"); a.href = url; a.download = b.dataset.name; a.click();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
    }));
    if (r.dossier?.decision) renderResult($("#db-res"), r.dossier);
    host.scrollIntoView({ behavior: "smooth" });
  } catch (e) { host.innerHTML = `<div class="card error">${esc(e.message)}</div>`; }
}

// Small horizontal bar charts for the dashboard. The bar width is stored in data-w and applied
// afterwards in JS, because the CSP forbids inline style="width:..." attributes.
function bars(title, rows, fmt = (v) => v) {
  const max = Math.max(1, ...rows.map((r) => r[1]));
  return `<div class="dash-block"><h4>${esc(title)}</h4>${rows.map(([k, v]) => `<div class="dash-row"><span class="dash-k">${esc(k)}</span><span class="dash-bar"><i data-w="${(100 * v / max).toFixed(1)}"></i></span><span class="dash-v">${esc(fmt(v))}</span></div>`).join("") || "<i>-</i>"}</div>`;
}
async function loadDashboard() {
  const host = $("#db-dash");
  try {
    const d = await api("/api/dashboard", { headers: { "X-Reviewer-Token": dbToken() } });
    const hist = d.fraud_hist.map((v, i) => [`${(i / 10).toFixed(1)}-${((i + 1) / 10).toFixed(1)}`, v]);
    host.innerHTML = `<div class="card"><h2>Tableau de bord</h2>
      <div class="kpis">
        <div><b>${esc(d.total)}</b><span>dossiers</span></div>
        <div><b>${esc(d.declared_total.toLocaleString("fr-FR"))}</b><span>montant declare (total)</span></div>
        <div><b>${esc(d.eligible_total.toLocaleString("fr-FR"))}</b><span>montant eligible (total)</span></div>
        <div><b>${esc(d.avg_verification ?? "-")}</b><span>score de verification moyen</span></div>
        <div><b>${esc(d.reused_photo_dossiers)}</b><span>dossiers avec photo reutilisee</span></div>
        <div><b>${esc(d.reviewed)}</b><span>dossiers revus par un humain</span></div>
      </div>
      <div class="dash-grid">
        ${bars("Route", d.by_route)}${bars("Decision", d.by_decision)}${bars("Verification", d.by_verification)}
        ${bars("Score de fraude (distribution)", hist)}${bars("Dossiers par jour", d.per_day)}${bars("Origine", d.by_source)}
      </div></div>`;
    host.querySelectorAll(".dash-bar i").forEach((i) => { i.style.width = i.dataset.w + "%"; });  // CSP: no inline style attributes
  } catch (e) { host.innerHTML = ""; }
}
