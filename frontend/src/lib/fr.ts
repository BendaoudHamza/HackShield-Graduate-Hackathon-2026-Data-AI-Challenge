/**
 * French display of the texts the core API returns in English.
 *
 * Agreed with the core team: the interface is in French, while the API keeps its
 * technical values (identifiers, codes, enum values) and the original quotes.
 * Rules:
 *   - only known sentences and patterns are translated; a text is translated
 *     only if EVERY sentence is known, otherwise it is shown as is (never half
 *     translated, never guessed);
 *   - numbers and dates are re-formatted, never changed;
 *   - contract clauses are quotations: callers show the original next to the
 *     translation (see FrText `quote`).
 */

const eur = (raw: string) =>
  `${Number(raw).toLocaleString("fr-FR", { minimumFractionDigits: raw.includes(".") ? 2 : 0, maximumFractionDigits: 2 })} €`;
const date = (iso: string) => {
  const [y, m, d] = iso.split("-");
  return `${d}/${m}/${y}`;
};
const percent = (raw: string) => `${Number(raw).toLocaleString("fr-FR", { maximumFractionDigits: 1 })} %`;

/** Exact sentences (each ends with its period, as the API writes them). */
const SENTENCES: Record<string, string> = {
  "Blind deterministic decision based only on validated evidence and policy clauses.":
    "Décision déterministe prise à l'aveugle, uniquement à partir des preuves validées et des clauses du contrat.",
  "Coverage and routing conclusion.": "Conclusion sur la couverture et l'orientation du dossier.",
  "A verified repair estimate is missing.": "Il manque un devis de réparation vérifié.",
  "The repair estimate predates the declared incident.": "Le devis de réparation est antérieur au sinistre déclaré.",
  "Insufficient evidence to estimate fraud risk.": "Preuves insuffisantes pour estimer le risque.",
  "Your claim is covered.": "Votre sinistre est couvert.",
  "Your claim is not covered under the cited policy clauses.": "Votre sinistre n'est pas couvert au titre des clauses citées du contrat.",
  "Your claim requires human review before a final decision.":
    "Votre dossier doit être examiné par un gestionnaire avant une décision définitive.",
  "Claim decision": "Décision sur votre sinistre",
  "Claim requires review": "Votre dossier est en cours d'examen",
  // contract clauses (auto-policy-synthetic.md): quotations, shown with their original
  "Collision damage is covered when the incident occurs between the policy effective dates and the reported damage is consistent with the declared event.":
    "Les dommages de collision sont couverts lorsque le sinistre survient pendant la période de validité du contrat et que les dommages constatés concordent avec l'événement déclaré.",
  "Mechanical failure without an insured collision is excluded from `collision_damage` coverage.":
    "Une panne mécanique sans collision assurée est exclue de la garantie `collision_damage`.",
  "The claimant must provide a description of the incident and reasonable evidence of the damage.":
    "Le déclarant doit fournir une description du sinistre et des justificatifs raisonnables des dommages.",
  "Missing evidence does not prove fraud; it requires human review.":
    "L'absence de preuve ne prouve pas une fraude ; elle impose une revue humaine.",
  "Material contradictions between the declared date, the damage description, the repair estimate and available history require a fraud review.":
    "Des contradictions importantes entre la date déclarée, la description des dommages, le devis de réparation et l'historique disponible imposent une revue fraude.",
  "A fraud signal is not, by itself, proof of fraud.": "Un signal de fraude ne constitue pas, à lui seul, une preuve de fraude.",
  "When a covered claim is accepted, the deductible stated in the policy is subtracted from the eligible repair amount.":
    "Lorsqu'un sinistre couvert est accepté, la franchise prévue au contrat est déduite du montant de réparation éligible.",
};

/** Clause titles of the synthetic contract. */
export const CLAUSE_TITLE_FR: Record<string, string> = {
  "Collision damage": "Dommages de collision",
  "Mechanical failure": "Panne mécanique",
  "Evidence requirement": "Justificatifs exigés",
  "Fraud review": "Revue fraude",
  Deductible: "Franchise",
};

const PATTERNS: [RegExp, (...m: string[]) => string][] = [
  [/^Incident date is (\d{4}-\d{2}-\d{2})\.$/, (d) => `Date du sinistre : ${date(d)}.`],
  [/^Estimate date is (\d{4}-\d{2}-\d{2})\.$/, (d) => `Date du devis : ${date(d)}.`],
  [/^Declared amount is (\d+(?:\.\d+)?) EUR\.$/, (a) => `Montant déclaré : ${eur(a)}.`],
  [/^Estimate amount is (\d+(?:\.\d+)?) EUR\.$/, (a) => `Montant du devis : ${eur(a)}.`],
  [/^The eligible amount is (\d+(?:\.\d+)?) EUR\.$/, (a) => `Le montant éligible est de ${eur(a)}.`],
  [
    /^Declared and estimate amounts differ by (\d+(?:\.\d+)?) EUR \((\d+(?:\.\d+)?)%\)\.$/,
    (a, p) => `Le montant déclaré et celui du devis diffèrent de ${eur(a)} (${percent(p)}).`,
  ],
];

function sentence(s: string): string | null {
  if (s in SENTENCES) return SENTENCES[s];
  for (const [re, fmt] of PATTERNS) {
    const m = s.match(re);
    if (m) return fmt(...m.slice(1));
  }
  return null;
}

export interface Translated {
  text: string;
  translated: boolean;
  original: string;
}

/** Translates a whole text, sentence by sentence; unknown text is returned unchanged. */
export function toFrench(text: string | null | undefined): Translated {
  const original = (text ?? "").trim();
  if (!original) return { text: "", translated: false, original };
  const whole = sentence(original);
  if (whole) return { text: whole, translated: true, original };
  const parts = original.split(/(?<=\.)\s+/);
  const out = parts.map(sentence);
  if (out.every((p): p is string => p !== null)) return { text: out.join(" "), translated: true, original };
  return { text: original, translated: false, original };
}

/** Plain-string helper for attributes (title, aria-label) and computed labels. */
export const fr = (text: string | null | undefined) => toFrench(text).text;
export const clauseTitleFr = (title: string | null | undefined) => (title ? CLAUSE_TITLE_FR[title] ?? title : "");
