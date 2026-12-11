const API = window.VERICLAIM_API || (location.protocol === "file:" ? "http://localhost:8000" : "");
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const VERDICT = {"covered/automatic": ["Couvert", "var(--ok)"], "not_covered/automatic": ["Non couvert", "var(--no)"],
  "undetermined/human_review": ["Revue humaine", "var(--rev)"], "undetermined/fraud_review": ["Revue fraude", "var(--fr)"]};
const SEV = {minor: "Léger", moderate: "Modéré", severe: "Sévère", none: "Aucun dommage", unknown: "Inconnu"};
let last = null;

async function api(path, opts) {
  const r = await fetch(API + path, opts);
  if (!r.ok) { const e = await r.json().catch(() => ({})); throw new Error(e.detail || `Erreur ${r.status}`); }
  return r.json();
}

async function init() {
  $("date").valueAsDate = new Date();
  try {
    const [h, pol, smp] = await Promise.all([api("/api/health"), api("/api/policies"), api("/api/samples")]);
    $("model").className = "model " + (h.vision_model ? "on" : "off");
    $("model").lastElementChild.textContent = h.vision_model ? `Modèle photo actif : ${h.vision_model.split("/").pop()}` : "Aucun modèle photo : les photos partent en revue humaine";
    $("policy").innerHTML = pol.map(p => `<option value="${esc(p.policy_id)}">${esc(p.policy_id)} · ${esc(p.product)} · franchise ${p.deductible_eur} €</option>`).join("");
    $("samples").innerHTML = smp.map(s => `<button type="button" data-id="${esc(s.claim_id)}">${esc(s.label)}</button>`).join("");
  } catch (e) {
    $("model").className = "model off";
    $("model").lastElementChild.textContent = "Serveur injoignable : lancez python api/server.py";
  }
}

const STEPS = ["Validation", "Extraction", "Contradictions", "Fraude", "Clauses", "Arbitre", "Décision"];
const flip = v => $("flip").classList.toggle("flipped", v);
function loading() {
  flip(true);
  $("out").innerHTML = `<div class="proc"><h2>Analyse en cours</h2><ol class="psteps">${STEPS.map(s => `<li>${s}</li>`).join("")}</ol></div>`;
  return new Promise(res => { const li = [...document.querySelectorAll(".psteps li")]; let i = 0;
    const t = setInterval(() => { if (i < li.length) li[i++].classList.add("on"); else { clearInterval(t); res(); } }, 320); });
}
function fail(m) { $("out").innerHTML = `<div class="note err"><h4>Analyse impossible</h4>${esc(m)}</div>`; }

$("photos").onchange = e => {
  $("thumbs").innerHTML = [...e.target.files].map(f => `<img src="${URL.createObjectURL(f)}" alt="${esc(f.name)}">`).join("");
};
$("estimate").onchange = e => { $("estname").textContent = e.target.files[0]?.name || "Cliquez pour joindre le devis"; };
$("samples").onclick = async e => {
  const id = e.target.dataset?.id; if (!id) return;
  const w = loading();
  try { const [r] = await Promise.all([api("/api/samples/" + id, {method: "POST"}), w]); render(r); } catch (err) { fail(err.message); }
};
$("reset").onclick = async () => { await api("/api/registry/reset", {method: "POST"}).catch(() => {}); $("reset").textContent = "Historique réinitialisé"; };

$("claim").onsubmit = async e => {
  e.preventDefault();
  const fd = new FormData();
  fd.append("policy_id", $("policy").value); fd.append("incident_date", $("date").value);
  fd.append("incident_type", $("type").value); fd.append("description", $("desc").value);
  fd.append("amount_eur", $("amount").value);
  [...$("photos").files].forEach(f => fd.append("photos", f));
  if ($("estimate").files[0]) fd.append("estimate", $("estimate").files[0]);
  $("go").disabled = true; const w = loading();
  try { const [r] = await Promise.all([api("/api/analyze", {method: "POST", body: fd}), w]); render(r); } catch (err) { fail(err.message); }
  $("go").disabled = false;
};

function render(r) {
  last = r; const d = r.decision;
  const [label, color] = VERDICT[`${d.decision}/${d.route}`] || VERDICT["undetermined/human_review"];
  const eligible = d.eligible_amount_eur == null ? "—" : `${d.eligible_amount_eur} €`;
  const photos = r.photos.map(p => `<div class="photo"><strong>${esc(SEV[p.severity] || p.severity)}</strong> · ${p.damage_pct ?? "?"} % de la surface
    <div>Confiance du modèle : ${Math.round(p.confidence * 100)} %</div>
    ${(p.classes || []).map(c => `<span class="chip">${esc(c)}</span>`).join("")}
    ${p.low_quality ? `<span class="chip warn">confiance sous ${Math.round(r.min_vision_conf * 100)} % : revue humaine</span>` : ""}
    ${(p.reused_in || []).length ? `<span class="chip warn">photo déjà vue : ${esc(p.reused_in.join(", "))}</span>` : ""}
    <div style="color:var(--mut);font-size:.8rem;margin-top:6px">${esc(p.name)} · ${esc(p.model || "")}</div></div>`).join("");
  $("out").innerHTML = `
    <ol class="steps">${["Validation","Extraction","Contradictions","Fraude","Clauses","Arbitre","Décision"].map((s, i) => `<li class="${i < (r.evidences.length ? 7 : 1) ? "done" : ""}">${s}</li>`).join("")}</ol>
    <div class="verdict" style="--c:${color}"><b>${label}</b><small>route : ${esc(d.route)} · statut : ${esc(d.status)} · dossier ${esc(d.claim_id)}</small></div>
    <div class="kpis">
      <div class="kpi"><span>Risque de fraude (${esc(d.fraud_level)})</span><strong>${d.fraud_score.toFixed(2)}</strong><div class="gauge"><i style="left:calc(${Math.min(d.fraud_score, 1) * 100}% - 1px)"></i></div></div>
      <div class="kpi"><span>Confiance de la décision</span><strong>${d.confidence.toFixed(2)}</strong></div>
      <div class="kpi"><span>Montant éligible</span><strong>${esc(eligible)}</strong></div>
      <div class="kpi"><span>Temps de traitement</span><strong>${d.latency_ms} ms</strong></div></div>
    <div class="note"><h4>Explication</h4>${esc(d.explanation)}</div>
    ${d.what_would_change.length ? `<div class="note warn"><h4>Ce qui changerait la décision</h4>${d.what_would_change.map(esc).join("<br>")}</div>` : ""}
    ${d.errors.length ? `<div class="note err"><h4>États d'erreur</h4>${esc(d.errors.join(", "))}</div>` : ""}
    ${photos ? `<div class="photos">${photos}</div>` : ""}
    <div class="tabs" role="tablist">${["Preuves", "Clauses", "Fraude", "Lettre"].map((t, i) => `<button role="tab" aria-selected="${i === 0}" data-t="${i}">${t}</button>`).join("")}</div>
    <div class="pane" id="pane"></div>`;
  document.querySelectorAll(".tabs button").forEach(b => b.onclick = () => {
    document.querySelectorAll(".tabs button").forEach(x => x.setAttribute("aria-selected", x === b)); pane(+b.dataset.t);
  });
  pane(0); $("flip").scrollIntoView({behavior: "smooth", block: "start"});
}

function pane(i) {
  const r = last, p = $("pane");
  if (i === 0) p.innerHTML = `<table><tr><th>Identifiant</th><th>Source</th><th>Affirmation</th><th>Confiance</th><th></th></tr>${r.evidences.map(e =>
    `<tr><td>${esc(e.evidence_id)}</td><td>${esc(e.source_type)}</td><td>${esc(e.claim)}</td><td>${e.confidence}</td><td>${e.cited ? '<span class="cited">citée</span>' : ""}</td></tr>`).join("")}</table>`;
  if (i === 1) p.innerHTML = r.clauses.map(c => `<div class="clause"><strong>${esc(c.clause_id)} · ${esc(c.title)}</strong> ${c.cited ? '<span class="cited">citée</span>' : ""}<br>${esc(c.text)}</div>`).join("") || "Aucune clause retrouvée.";
  if (i === 2) p.innerHTML = r.fraud ? `<p style="color:var(--mut)">Un score est un indice de tri, jamais une preuve de fraude.</p>` + (r.fraud.signals.map(s => `<div class="note">${esc(s)}</div>`).join("") || "Aucun signal.") : "Non disponible.";
  if (i === 3) p.innerHTML = `<div class="letter">${esc(r.letter)}</div>`;
}
init();
$("again").onclick = () => { flip(false); window.scrollTo({top: 0, behavior: "smooth"}); setTimeout(() => { $("out").innerHTML = ""; }, 950); };
