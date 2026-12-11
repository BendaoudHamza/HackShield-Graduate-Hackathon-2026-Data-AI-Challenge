/* Textes d'interface centralisés (FR). Les libellés techniques/backend EN
   sont traduits à l'affichage ici ; le texte brut reste visible dans l'onglet Audit.
   Pour ajouter l'anglais plus tard : ajouter un dictionnaire `en` et basculer `LANG`. */

export const LIMIT_PHRASE =
  "VeriClaim signale des incohérences entre sources et des indicateurs de risque. Il ne prouve pas l'authenticité des documents.";

export const DECISION_LABELS = {
  covered: "Couvert",
  not_covered: "Non couvert",
  human_review: "Revue humaine",
  fraud_review: "Revue fraude",
};

export const REVIEW_LABELS = {
  auto_resolved: "Traité automatiquement",
  pending_review: "En attente de revue",
  approved: "Approuvé (couvert)",
  rejected: "Refusé (non couvert)",
  escalated_siu: "Escaladé (SIU)",
};

export const DAMAGE_TYPE_LABELS = {
  collision: "Collision",
  mechanical_failure: "Panne mécanique",
  glass: "Bris de glace",
  theft: "Vol / Vandalisme",
};

export const CONSISTENCY_LABELS = {
  consistent: "Cohérent",
  inconsistent: "Incohérent",
  ambiguous: "Ambigu (non vérifiable)",
  unknown: "Non vérifiable",
};

export const SOURCE_TYPE_LABELS = {
  form: "Formulaire de déclaration",
  image: "Photo",
  pdf: "Devis / facture",
  contract: "Contrat",
  audio: "Enregistrement",
};

export function riskBand(score) {
  const n = Number(score || 0);
  if (n >= 0.6) return { level: "Élevé", cls: "high" };
  if (n >= 0.3) return { level: "Modéré", cls: "mid" };
  return { level: "Faible", cls: "low" };
}

export function riskLevel(score) {
  return riskBand(score).level;
}

const eurFmt = new Intl.NumberFormat("fr-FR", {
  style: "currency",
  currency: "EUR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

export function fmtEUR(amount) {
  if (amount === null || amount === undefined || Number.isNaN(Number(amount))) return null;
  return eurFmt.format(Number(amount));
}

const dateFmt = new Intl.DateTimeFormat("fr-FR", {
  day: "numeric",
  month: "short",
  year: "numeric",
});

export function fmtDateFR(iso) {
  if (!iso) return "-";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return dateFmt.format(d);
}

export function fmtDateTimeFR(iso) {
  if (!iso) return "-";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso).replace("T", " ");
  return `${dateFmt.format(d)} · ${d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })}`;
}

export function fmtRelative(iso) {
  if (!iso) return "";
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return "";
  const diffMs = Date.now() - then;
  if (diffMs < 0) return "à l'instant";
  const mins = Math.floor(diffMs / 60000);
  if (mins < 1) return "à l'instant";
  if (mins < 60) return `il y a ${mins} min`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `il y a ${hours} h`;
  const days = Math.floor(hours / 24);
  if (days === 1) return "hier";
  if (days < 30) return `il y a ${days} j`;
  return fmtDateFR(iso);
}

export const CLAUSE_FR = {
  "C-01": {
    title: "Dommage de collision",
    text: "Les dommages de collision sont couverts lorsque le sinistre survient pendant la période de validité de la police et que le dommage déclaré est cohérent avec le récit.",
  },
  "C-02": {
    title: "Panne mécanique",
    text: "Une panne mécanique sans collision assurée est exclue de la garantie collision.",
  },
  "C-03": {
    title: "Éléments de preuve requis",
    text: "Le déclarant doit fournir une description du sinistre et des éléments raisonnables attestant le dommage. L'absence d'une preuve ne prouve pas une fraude ; elle impose une revue humaine.",
  },
  "C-04": {
    title: "Revue fraude",
    text: "Les contradictions importantes entre la date déclarée, la description, le devis et l'historique imposent une revue fraude. Un indicateur de risque ne prouve pas, à lui seul, une fraude.",
  },
  "C-05": {
    title: "Franchise",
    text: "Lorsqu'un sinistre couvert est accepté, la franchise figurant dans la police est déduite du montant éligible.",
  },
};

/* Signaux de risque (backend EN) -> libellés FR destinés au gestionnaire.
   Aucune règle de déclenchement n'est exposée : seul l'écart constaté est décrit. */
export function translateSignal(signal) {
  const s = String(signal || "");
  let m;
  if (/Prompt-injection pattern detected/i.test(s)) {
    return "Tentative d'instruction détectée dans le récit du dossier : elle ne peut pas orienter la décision.";
  }
  if ((m = s.match(/Declared amount \(([\d.]+) EUR\) diverges from repair estimate \(([\d.]+) EUR\) by (\d+)%/i))) {
    return `Le montant déclaré (${fmtEUR(m[1])}) s'écarte du devis (${fmtEUR(m[2])}) de ${m[3]} %.`;
  }
  if ((m = s.match(/Repair estimate date \(([^)]+)\) precedes declared incident date \(([^)]+)\)/i))) {
    return `La date du devis (${fmtDateFR(m[1])}) précède la date du sinistre (${fmtDateFR(m[2])}).`;
  }
  if ((m = s.match(/Submitted repair estimates disagree \(([\d.]+) EUR vs ([\d.]+) EUR/i))) {
    return `Les devis soumis divergent (${fmtEUR(m[1])} contre ${fmtEUR(m[2])}).`;
  }
  if (/Damage zone mismatch/i.test(s)) {
    return "La zone endommagée déclarée ne correspond pas à celle relevée dans les pièces.";
  }
  if (/disproportionate to moderate visual damage/i.test(s)) {
    return "L'ampleur déclarée est disproportionnée par rapport aux dégâts visibles, jugés modérés sur la photo.";
  }
  if (/duplicate.*image/i.test(s)) {
    return "Une photo semble identique à celle d'un autre dossier.";
  }
  return s;
}

export function translateIssue(issue) {
  const s = String(issue || "");
  let m;
  if ((m = s.match(/Amount contradiction: declared ([\d.]+) EUR vs estimate ([\d.]+) EUR/i))) {
    return `Montants incohérents : ${fmtEUR(m[1])} déclarés contre ${fmtEUR(m[2])} au devis.`;
  }
  if ((m = s.match(/Timing contradiction: estimate dated (\S+) before incident (\S+)/i))) {
    return `Le devis est daté du ${fmtDateFR(m[1])}, avant le sinistre du ${fmtDateFR(m[2])}.`;
  }
  if ((m = s.match(/Estimate contradiction: ([\d.]+) EUR vs ([\d.]+) EUR/i))) {
    return `Devis contradictoires : ${fmtEUR(m[1])} contre ${fmtEUR(m[2])}.`;
  }
  if (/Damage zone mismatch/i.test(s)) {
    return "La zone endommagée ne correspond pas entre les pièces.";
  }
  if (/Severity discrepancy/i.test(s)) {
    return "Écart de gravité entre le récit et l'évaluation visuelle de la photo.";
  }
  if (/Missing required repair estimate/i.test(s)) {
    return "Devis ou facture de réparation manquant.";
  }
  if (/Missing required visual/i.test(s)) {
    return "Photo du dommage manquante.";
  }
  if (/no usable positive EUR amount/i.test(s)) {
    return "Le devis ne contient aucun montant positif exploitable.";
  }
  if (/shows no notable damage/i.test(s)) {
    return "La photo ne montre aucun dégât notable dans la zone inspectée.";
  }
  if (/instruction-injection/i.test(s)) {
    return "Le récit contient des passages d'instruction : revue manuelle requise.";
  }
  return s;
}

/* Contre-factuels backend -> « ce qui changerait la décision » (jamais « permanent »). */
export function translateCounterfactual(cf, decKey) {
  const s = String(cf || "");
  if (!s.trim()) return null;
  let m;
  if (/Blocked permanently by policy exclusion C-02/i.test(s)) {
    return "La décision serait Couvert si la panne résultait d'une collision attestée par un constat ou des photos : l'exclusion C-02 ne s'appliquerait plus.";
  }
  if ((m = s.match(/Blocked by coverage period \(C-01\): policy (\S+) was not active/i))) {
    return `La décision serait différente si la police ${m[1]} avait été en vigueur à la date du sinistre (clause C-01).`;
  }
  if (/Blocked by policy scope \(C-01\)/i.test(s)) {
    return "La décision serait différente si le contrat couvrait ce type de dommage (clause C-01).";
  }
  if (/Blocked by applicable policy coverage terms/i.test(s)) {
    return "La décision dépend des conditions de couverture (clauses C-01/C-02) : une collision attestée ou une garantie adaptée changerait l'issue.";
  }
  if ((m = s.match(/Could exit fraud_review if discrepancy is resolved: (.+?)(?: \(C-04\))?\.?$/i))) {
    return `La revue fraude serait levée si cet écart était résolu : ${translateIssue(m[1])} (clause C-04).`;
  }
  if (/instruction-injection content/i.test(s)) {
    return "Le dossier pourrait être traité automatiquement une fois le récit débarrassé des passages d'instruction (clause C-04).";
  }
  if ((m = s.match(/Could qualify once policy (\S+) is verified/i))) {
    return `Le dossier pourrait aboutir à une couverture une fois la police ${m[1]} vérifiée dans les registres (clause C-01).`;
  }
  if (/damage type coverage is explicitly confirmed/i.test(s)) {
    return "Le dossier pourrait aboutir à une couverture une fois la garantie de ce type de dommage confirmée explicitement (clause C-01).";
  }
  if ((m = s.match(/Could qualify for covered once missing (.+?) is provided/i))) {
    const parts = m[1].split(" and ").map((p) => p.trim());
    const labels = parts.map((p) =>
      p === "repair_estimate"
        ? "le devis de réparation est fourni"
        : p === "damage_image"
          ? "une photo du dommage est fournie"
          : p
    );
    return `La décision passerait en revue humaine (ou en couverture) dès que ${labels.join(" et ")} (clause C-03).`;
  }
  if (/manual adjuster confirmation of visible damage/i.test(s)) {
    return "Une confirmation visuelle par le gestionnaire (dégâts peu lisibles sur la photo) permettrait de décider (clause C-03).";
  }
  if (/valid evidence citations/i.test(s)) {
    return "Une décision automatique nécessite des citations de preuves vérifiées : le dossier reste en revue humaine jusque-là.";
  }
  if (/valid, readable claim attachments/i.test(s)) {
    return "Des pièces lisibles et complètes permettraient une décision automatique (clause C-03).";
  }
  if (/ambiguous evidence is verified/i.test(s)) {
    return "La vérification de l'élément ambigu permettrait de décider automatiquement (clause C-03).";
  }
  return s;
}

/* Explication backend -> phrase FR claire pour la carte Décision / l'onglet Justification. */
export function translateExplanation(dec, ctx = {}) {
  const s = String(dec?.explanation || "");
  const key = String(dec?.decision || "").toLowerCase();
  let m;
  if (/excluded mechanical failure/i.test(s)) {
    return "Panne mécanique sans collision : exclue de la garantie collision (clause C-02).";
  }
  if ((m = s.match(/policy (\S+) was not active on incident date/i))) {
    return `Police ${m[1]} inactive à la date du sinistre (clause C-01).`;
  }
  if ((m = s.match(/policy (\S+) does not cover this damage type/i))) {
    return `La police ${m[1]} ne couvre pas ce type de dommage (clause C-01).`;
  }
  if ((m = s.match(/Claim covered with consistent evidence across (\d+) evidence item/i))) {
    const payout =
      dec?.eligible_amount_eur !== null && dec?.eligible_amount_eur !== undefined
        ? ` Indemnité éligible après franchise : ${fmtEUR(dec.eligible_amount_eur)}.`
        : "";
    return `Dommage couvert et preuves cohérentes entre les sources (${m[1]} éléments cités).${payout}`;
  }
  if ((m = s.match(/Policy (\S+) not found/i))) {
    return `Police ${m[1]} introuvable dans les registres : vérification humaine requise.`;
  }
  if ((m = s.match(/Policy (\S+) coverage for this damage type is indeterminate/i))) {
    return `La couverture de ce type de dommage par la police ${m[1]} n'est pas déterminée par les registres : vérification humaine requise.`;
  }
  if (/instruction-injection patterns/i.test(s)) {
    return "Le récit contient des passages d'instruction : le dossier ne peut pas être décidé automatiquement (clauses C-03/C-04).";
  }
  if (/low-confidence visual evidence/i.test(s)) {
    return "La photo est difficile à interpréter : confirmation visuelle du gestionnaire requise (clause C-03).";
  }
  if (/Routed to human review due to attachment processing issue/i.test(s)) {
    return "Revue humaine requise : une pièce jointe est illisible ou incomplète et n'a pas pu être exploitée (clause C-03).";
  }
  if (/Routed to human review under evidence requirements/i.test(s)) {
    const issues = (ctx.issues || []).map(translateIssue);
    return issues.length
      ? `Revue humaine requise, éléments manquants ou à confirmer : ${issues.join(" ")}`
      : "Revue humaine requise : éléments de preuve insuffisants (clause C-03).";
  }
  if (/Routed to fraud review/i.test(s)) {
    const issues = (ctx.issues || []).map(translateIssue);
    return issues.length
      ? `Revue fraude requise, contradictions entre les pièces : ${issues.join(" ")}`
      : "Revue fraude requise : contradictions entre les pièces (clause C-04).";
  }
  if (key === "covered") return "Dommage couvert : les preuves sont cohérentes entre elles.";
  if (key === "not_covered") return "Non couvert au regard des conditions de la police.";
  if (key === "fraud_review") return "Revue fraude requise : contradictions entre les pièces.";
  if (key === "human_review") return "Revue humaine requise avant décision.";
  return s;
}

/* Texte d'une preuve (backend EN) -> libellé FR pour l'onglet Preuves. */
export function translateEvidenceClaim(ev, ctx = {}) {
  const s = String(ev?.claim || "");
  const attrs = ev?.attributes || {};
  let m;
  if (ev?.source_type === "contract" && attrs.clause_id) {
    const clause = CLAUSE_FR[String(attrs.clause_id).toUpperCase()];
    if (clause) return `${attrs.clause_id} : ${clause.title}`;
    return s;
  }
  if (ev?.source_type === "contract" && ev.evidence_id?.startsWith("ev-policy-")) {
    const pid = attrs.policy_id || "-";
    if (attrs.is_found === false) return `Police ${pid} introuvable dans les registres.`;
    if (attrs.is_active === false) {
      return `Police ${pid} inactive à la date du sinistre (du ${fmtDateFR(attrs.effective_from)} au ${fmtDateFR(attrs.effective_to)}).`;
    }
    if (attrs.covers_damage_type === null) {
      if (ctx.decision === "not_covered" && ctx.clausesCited?.includes("C-02")) {
        return `Police ${pid} active. La couverture du type de dommage n'est pas tranchée par le registre, mais sans objet ici : l'exclusion C-02 s'applique et est citée.`;
      }
      return `Police ${pid} active, couverture de ce type de dommage indéterminée (vérification humaine requise).`;
    }
    if (attrs.covers_damage_type === false) {
      return `Police ${pid} active, mais ce type de dommage n'est pas couvert par les garanties souscrites.`;
    }
    const ded = attrs.deductible_eur !== null && attrs.deductible_eur !== undefined ? ` Franchise : ${fmtEUR(attrs.deductible_eur)}.` : "";
    return `Police ${pid} active à la date du sinistre et couvre ce type de dommage.${ded}`;
  }
  if (ev?.source_type === "form") {
    const typeLabel = DAMAGE_TYPE_LABELS[String(attrs.damage_type || "").toLowerCase()] || attrs.damage_type || "";
    const amount = fmtEUR(attrs.declared_amount);
    const parts = ["Déclaration"];
    if (typeLabel) parts.push(`type : ${typeLabel}`);
    if (attrs.incident_date) parts.push(`sinistre du ${fmtDateFR(attrs.incident_date)}`);
    if (amount) parts.push(`montant déclaré ${amount}`);
    return parts.join(" · ") + (attrs.description ? ` : « ${attrs.description} »` : "");
  }
  if (ev?.source_type === "pdf") {
    const ref = attrs.reference || "";
    const amount = fmtEUR(attrs.amount_eur ?? attrs.estimated_amount);
    const parts = [`Devis${ref ? ` ${ref}` : ""}`];
    if (amount) parts.push(amount);
    if (attrs.estimate_date) parts.push(`daté du ${fmtDateFR(attrs.estimate_date)}`);
    if (attrs.zone) parts.push(`zone : ${attrs.zone}`);
    return parts.join(" · ");
  }
  if (ev?.source_type === "image") {
    const zone = attrs.zone || attrs.damage_zone || "";
    const sev = { minor: "minime", moderate: "modéré", severe: "important", none: "none" }[
      String(attrs.severity || "").toLowerCase()
    ];
    if (attrs.severity && String(attrs.severity).toLowerCase() !== "none" && sev) {
      return `Photo du dommage${zone ? ` (${zone})` : ""}, gravité estimée : ${sev}.`;
    }
    if (/no notable damage/i.test(s) || String(attrs.severity || "").toLowerCase() === "none") {
      return `Photo (${zone || "zone inspectée"}) : aucun dégât notable relevé.`;
    }
    return `Photo du dommage${zone ? ` (${zone})` : ""}.`;
  }
  return s;
}

/* Brouillon de lettre : traduit le modèle déterministe EN ; laisse les lettres
   déjà rédigées (LLM) intactes. Les identifiants techniques sont retirés du
   courrier client et restent consultables dans l'onglet Preuves. */
export function translateLetter(letter, decKey) {
  const s = String(letter || "");
  if (!/^Subject:/i.test(s.trim())) return s;
  const openings = {
    covered: "Votre sinistre automobile est accepté au titre de votre garantie collision.",
    not_covered: "Votre sinistre automobile n'est pas couvert au regard des conditions de votre police.",
    human_review:
      "Votre sinistre automobile nécessite une vérification complémentaire avant qu'une décision finale puisse être communiquée.",
    fraud_review:
      "Votre sinistre automobile est transmis à un service spécialisé pour vérification, en raison d'incohérences relevées dans le dossier.",
  };
  let body = s
    .replace(/^Subject:[^\n]*\n\n/, "Objet : Point sur votre déclaration de sinistre\n\n")
    .replace(/^Summary:\s*/m, "Résumé : ")
    .replace(/^Referenced evidence:[^\n]*\.?\s*$/m, "Les pièces prises en compte sont détaillées dans votre espace de suivi.");

  for (const [k, en] of Object.entries({
    covered: "Your auto claim has been approved under your collision coverage.",
    not_covered: "Your auto claim is not covered under the applicable policy terms.",
  })) {
    if (body.includes(en)) body = body.replace(en, openings[k]);
  }
  body = body
    .replace(
      "Your auto claim requires additional human review before a final decision can be issued.",
      openings.human_review
    )
    .replace(
      "Your auto claim has been routed for specialist verification due to inconsistencies identified in the file.",
      openings.fraud_review
    );

  // Translate any English summary line cleanly into French
  body = body.replace(/^Résumé : (.+)$/gm, (_full, rawSummary) => {
    const trimmed = rawSummary.trim();
    const specMatch = trimmed.match(/^(?:Routed for specialist verification|Routed to fraud review)\s*:\s*(.+)$/i);
    if (specMatch) {
      const items = specMatch[1]
        .split(/;\s*/)
        .map((part) => translateIssue(part.replace(/\.$/, "").trim()))
        .filter(Boolean);
      return `Points relevés : ${items.join(" ")}`;
    }
    const humanMatch = trimmed.match(/^Routed to human review(?: under evidence requirements)?\s*:\s*(.+)$/i);
    if (humanMatch) {
      const items = humanMatch[1]
        .split(/;\s*/)
        .map((part) => translateIssue(part.replace(/\.$/, "").trim()))
        .filter(Boolean);
      return `Éléments à vérifier : ${items.join(" ")}`;
    }
    if (/Claim declined due to excluded mechanical failure/i.test(trimmed)) {
      return "Motif : panne mécanique sans collision, exclue de la garantie collision au sens de votre contrat.";
    }
    if (/Routed to human review due to attachment processing issue/i.test(trimmed)) {
      return "Motif : une pièce jointe est illisible ou incomplète, une revue manuelle est requise avant décision.";
    }
    if (/Claim covered with consistent evidence/i.test(trimmed)) {
      const payoutM = trimmed.match(/Eligible payout after deductible:\s*([\d.]+)\s*EUR/i);
      return payoutM ? `Indemnité éligible après franchise : ${fmtEUR(Number(payoutM[1]))}.` : "";
    }
    const translated = translateExplanation({ explanation: trimmed, decision: decKey }, {});
    return translated ? `Motif : ${translated}` : `Motif : ${trimmed}`;
  });

  body = body
    .split("\n")
    .map((line) => line.replace(/[ \t]{2,}/g, " ").trim())
    .join("\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
  return body;
}

export function parseLetterParts(letterText) {
  const s = String(letterText || "").trim();
  const m = s.match(/^(?:Objet|Subject)\s*:\s*([^\n]+)\n+([\s\S]*)$/i);
  if (m) {
    return { subject: m[1].trim(), body: m[2].trim() };
  }
  return { subject: "Point sur votre déclaration de sinistre", body: s };
}
