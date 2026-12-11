/** Graphiques SVG légers en français, sans dépendance externe. */

const SVG_NS = "http://www.w3.org/2000/svg";

const VEHIDE_LABELS_FR = {
  vo_kinh: "Bris de glace",
  mat_bo_phan: "Pièce manquante",
  be_den: "Phare cassé",
  thung: "Perforation",
  tray_son: "Rayure de peinture",
  rach: "Déchirure / fissure",
  mop_lom: "Cabossage",
};

function el(tag, attrs = {}, text = "") {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
  if (text) node.textContent = text;
  return node;
}

function cssVar(name, fallback) {
  try {
    const val = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return val || fallback;
  } catch {
    return fallback;
  }
}

export function renderThresholdSweepChart(container, sweepRows) {
  container.innerHTML = "";
  if (!Array.isArray(sweepRows) || sweepRows.length === 0) {
    const p = document.createElement("p");
    p.className = "chart-empty";
    p.textContent = "Aucune donnée de seuil dans le rapport actuel.";
    container.appendChild(p);
    return;
  }

  const accent = cssVar("--accent", "#00008F");
  const danger = cssVar("--danger", "#B91C1C");
  const ink = cssVar("--ink", "#111827");

  const sorted = [...sweepRows].sort((a, b) => Number(a.threshold) - Number(b.threshold));
  const minT = Number(sorted[0].threshold);
  const maxT = Number(sorted[sorted.length - 1].threshold);
  const spanT = maxT - minT || 1;

  const width = 520;
  const height = 266;
  const pad = { top: 32, right: 18, bottom: 52, left: 44 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;

  const svg = el("svg", {
    viewBox: `0 0 ${width} ${height}`,
    width: "100%",
    role: "img",
    "aria-label": "Courbe automatisation et erreur selon le seuil de risque",
  });

  for (let i = 0; i <= 4; i += 1) {
    const val = i * 0.25;
    const y = pad.top + plotH * (1 - val);
    svg.appendChild(el("line", { x1: pad.left, x2: pad.left + plotW, y1: y, y2: y, stroke: i === 0 ? "#CBD5E1" : "#EDF0F4", "stroke-width": 1 }));
    svg.appendChild(el("text", { x: pad.left - 8, y: y + 4, "text-anchor": "end", "font-size": 11, fill: "#4B5563" }, `${Math.round(val * 100)} %`));
  }

  const xPos = (threshold) =>
    sorted.length === 1
      ? pad.left + plotW / 2
      : pad.left + ((Number(threshold) - minT) / spanT) * plotW;
  const yPos = (rate) => pad.top + plotH * (1 - Math.max(0, Math.min(1, Number(rate || 0))));

  sorted.forEach((row) => {
    svg.appendChild(el("text", { x: xPos(row.threshold), y: height - 28, "text-anchor": "middle", "font-size": 11, fill: "#4B5563" }, Number(row.threshold).toFixed(2).replace(".", ",")));
  });
  svg.appendChild(el("text", { x: pad.left + plotW / 2, y: height - 8, "text-anchor": "middle", "font-size": 11.5, "font-weight": 600, fill: "#374151" }, "Seuil du risque"));

  const series = [
    { key: "automation_rate", label: "Automatisés", color: accent },
    { key: "false_payout_rate", label: "Paiements erronés", color: danger },
    { key: "fraud_f1", label: "F1 fraude", color: ink },
  ];

  series.forEach((s, idx) => {
    const lx = pad.left + idx * 150;
    svg.appendChild(el("line", { x1: lx, x2: lx + 14, y1: 12, y2: 12, stroke: s.color, "stroke-width": 2.2 }));
    svg.appendChild(el("text", { x: lx + 19, y: 15.5, "font-size": 11, fill: "#374151", "font-weight": 500 }, s.label));
  });

  const tooltip = document.createElement("div");
  tooltip.className = "chart-tooltip";

  series.forEach((s) => {
    const points = sorted.map((r) => `${xPos(r.threshold)},${yPos(r[s.key])}`).join(" ");
    svg.appendChild(el("polyline", { fill: "none", stroke: s.color, "stroke-width": 2, points }));
    sorted.forEach((r) => {
      const cx = xPos(r.threshold);
      const cy = yPos(r[s.key]);
      const msg = `Seuil ${Number(r.threshold).toFixed(2).replace(".", ",")} · ${s.label} : ${(Number(r[s.key]) * 100).toFixed(1).replace(".", ",")} %`;
      const dot = el("circle", {
        cx,
        cy,
        r: 4,
        fill: "#FFFFFF",
        stroke: s.color,
        "stroke-width": 1.8,
        tabindex: "0",
        role: "button",
        "aria-label": msg,
        style: "cursor:pointer",
      });
      const show = () => {
        tooltip.textContent = msg;
        tooltip.style.display = "block";
        tooltip.style.left = `${Math.min(62, Math.max(4, (cx / width) * 100))}%`;
        tooltip.style.top = `${Math.max(0, (cy / height) * 100 - 16)}%`;
      };
      const hide = () => { tooltip.style.display = "none"; };
      dot.addEventListener("mouseenter", show);
      dot.addEventListener("focus", show);
      dot.addEventListener("click", show);
      dot.addEventListener("mouseleave", hide);
      dot.addEventListener("blur", hide);
      svg.appendChild(dot);
    });
  });

  container.appendChild(svg);
  container.appendChild(tooltip);
}

export function renderVisionApChart(container, visionMetrics) {
  container.innerHTML = "";
  const perClass = visionMetrics?.per_class_ap50;
  if (!perClass || typeof perClass !== "object") {
    const p = document.createElement("p");
    p.className = "chart-empty";
    p.textContent = "Aucune mesure de vision dans le rapport actuel.";
    container.appendChild(p);
    return;
  }

  const accent = cssVar("--accent", "#00008F");
  const entries = Object.entries(perClass).sort((a, b) => Number(b[1]) - Number(a[1]));
  const width = 520;
  const rowH = 30;
  const pad = { top: 28, right: 54, bottom: 30, left: 165 };
  const height = pad.top + entries.length * rowH + pad.bottom;
  const plotW = width - pad.left - pad.right;

  const svg = el("svg", {
    viewBox: `0 0 ${width} ${height}`,
    width: "100%",
    role: "img",
    "aria-label": "Précision moyenne par classe de dommage (AP à 0,5), barres triées",
  });

  const meanVal = Number(visionMetrics.mAP50 || 0);
  const meanX = pad.left + plotW * meanVal;
  svg.appendChild(el("line", { x1: meanX, x2: meanX, y1: pad.top - 4, y2: height - pad.bottom, stroke: "#94A3B8", "stroke-width": 1.2, "stroke-dasharray": "3 3" }));
  svg.appendChild(el("text", { x: meanX, y: height - 8, "text-anchor": "middle", "font-size": 11, fill: "#4B5563" }, `Moyenne ${meanVal.toFixed(4).replace(".", ",")}`));

  entries.forEach(([cls, apVal], idx) => {
    const val = Math.max(0, Math.min(1, Number(apVal || 0)));
    const y = pad.top + idx * rowH;
    const label = VEHIDE_LABELS_FR[cls] || cls;
    svg.appendChild(el("text", { x: pad.left - 12, y: y + 15, "text-anchor": "end", "font-size": 12, fill: "#111827" }, label));
    svg.appendChild(el("rect", { x: pad.left, y: y + 5, width: plotW, height: 12, rx: 2, fill: "#F1F5F9" }));
    svg.appendChild(el("rect", { x: pad.left, y: y + 5, width: Math.max(2, plotW * val), height: 12, rx: 2, fill: accent }));
    svg.appendChild(el("text", { x: pad.left + plotW + 8, y: y + 15, "font-size": 11, fill: "#111827" }, val.toFixed(4).replace(".", ",")));
  });

  container.appendChild(svg);
}
