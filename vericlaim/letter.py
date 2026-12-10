"""Render a draft decision letter (French, Markdown) from one validated ``Decision``.

A pure function of the decision: no file, network or model access. The letter
only restates what the decision records. Each reason is the decision's own
statement, quoted verbatim with its exact citations, and the letter never names
an evidence or clause id that is not in ``decision.citations``.
"""

from __future__ import annotations

import re

from vericlaim.models.decision import CoverageDecision, Decision, FraudRisk, ReviewReason, Route, StatementKind

FRAUD_REVIEW_CLAUSE = "C-04"
SAFEGUARD = "signal de revue, jamais preuve de fraude"
_CITATION_TOKEN = re.compile(r"ev-[a-z0-9-]+|C-\d{2}")
_SIGNAL_NAME = re.compile(r"([a-z0-9_]+) \(")

_DECISIONS = {
    CoverageDecision.COVERED: "Prise en charge",
    CoverageDecision.NOT_COVERED: "Refus de prise en charge",
    CoverageDecision.UNDETERMINED: "Décision suspendue (indéterminée)",
}
_ROUTES = {
    Route.AUTOMATIC: "Traitement automatique",
    Route.HUMAN_REVIEW: "Revue par un gestionnaire",
    Route.FRAUD_REVIEW: "Revue par un enquêteur (contrôle renforcé)",
}
_RISKS = {
    FraudRisk.LOW: "faible",
    FraudRisk.MEDIUM: "moyen",
    FraudRisk.HIGH: "élevé",
    FraudRisk.UNKNOWN: "non évalué (pièces manquantes)",
}
_REVIEW_REASONS = {
    ReviewReason.MISSING_EVIDENCE: "pièce manquante ou illisible",
    ReviewReason.FRAUD_SIGNALS: "signaux à vérifier",
    ReviewReason.LOW_CONFIDENCE: "lecture d'une information clé peu fiable",
    ReviewReason.CONTRADICTION: "incohérence entre deux informations",
    ReviewReason.INVALID_INPUT: "dossier invalide",
}
_KINDS = {
    StatementKind.COVERAGE: "Période de garantie",
    StatementKind.GUARANTEE: "Garantie souscrite",
    StatementKind.EXCLUSION: "Exclusion contractuelle",
    StatementKind.EVIDENCE_GAP: "Pièce manquante ou illisible",
    StatementKind.CHRONOLOGY: "Chronologie",
    StatementKind.DISCREPANCY: "Incohérence",
    StatementKind.FRAUD_RISK: "Signaux de revue",
    StatementKind.AMBIGUITY: "Point à confirmer",
    StatementKind.LOW_CONFIDENCE: "Lecture peu fiable",
    StatementKind.UNVERIFIED: "Condition non vérifiable",
    StatementKind.AMOUNT: "Montant",
}


def _number(value: float, decimals: int = 2) -> str:
    return f"{value:,.{decimals}f}".replace(",", " ").replace(".", ",")


def _summary(decision: Decision) -> str:
    if decision.decision == CoverageDecision.COVERED:
        return (f"Le sinistre est pris en charge. Le montant éligible est de "
                f"{_number(decision.eligible_amount_eur or 0.0)} EUR, franchise déduite.")
    if decision.decision == CoverageDecision.NOT_COVERED:
        return "Le sinistre n'est pas pris en charge au titre du contrat, pour les motifs ci-dessous."
    if decision.route == Route.FRAUD_REVIEW:
        return ("Aucune décision de prise en charge n'est prise à ce stade : le dossier est transmis à un "
                "enquêteur pour vérification des points relevés ci-dessous.")
    return ("Aucune décision de prise en charge n'est prise à ce stade : le dossier est transmis à un "
            "gestionnaire pour revue des points relevés ci-dessous.")


def _signal_names(decision: Decision) -> list[str]:
    return [match[1] for line in decision.fraud_signals if (match := _SIGNAL_NAME.match(line))]


def _redact_uncited(text: str, cited: set[str]) -> str:
    """Last guard: any id-shaped token the decision does not cite is removed from the letter."""
    return _CITATION_TOKEN.sub(lambda m: m[0] if m[0] in cited else "[référence non citée]", text)


def render_letter(decision: Decision) -> str:
    """The draft letter for ``decision``, in Markdown. Deterministic: same decision, same text."""
    cited = set(decision.citations)
    risk = f"{_RISKS[decision.fraud_risk]} (score {_number(decision.fraud_score)})"
    amount = (f"{_number(decision.eligible_amount_eur)} EUR" if decision.eligible_amount_eur is not None
              else "sans objet")
    lines = [
        f"# Projet de lettre de décision — dossier {decision.claim_id}",
        "",
        "> Brouillon généré automatiquement à partir de la décision validée. "
        "À relire et signer par un gestionnaire avant tout envoi.",
        "",
        "## Décision",
        "",
        "| Élément | Valeur |",
        "| --- | --- |",
        f"| Dossier | {decision.claim_id} |",
        f"| Décision | {_DECISIONS[decision.decision]} |",
        f"| Orientation | {_ROUTES[decision.route]} |",
        f"| Montant éligible | {amount} |",
        f"| Niveau de risque | {risk} |",
    ]
    if decision.review_reason is not None:
        lines.append(f"| Motif de revue | {_REVIEW_REASONS[decision.review_reason]} |")
    lines += [f"| Confiance | {_number(decision.confidence)} |", "", "## Synthèse", "", _summary(decision), "",
              "## Motifs", ""]
    for index, statement in enumerate(decision.reasoning, start=1):
        refs = ", ".join(f"`{cite}`" for cite in statement.cites) or "aucune"
        lines += [f"{index}. **{_KINDS[statement.kind]}** — {statement.statement}", f"   - Références : {refs}", ""]
    lines += ["## Références citées", ""]
    lines += [f"- `{cite}`" for cite in decision.citations]
    lines.append("")

    if decision.route == Route.FRAUD_REVIEW or decision.fraud_score > 0:
        clause = f" ({FRAUD_REVIEW_CLAUSE})" if FRAUD_REVIEW_CLAUSE in cited else ""
        names = _signal_names(decision)
        observed = f" Signaux relevés : {', '.join(names)}." if names else ""
        lines += [
            "## Garde-fou",
            "",
            f"Chaque élément relevé est un {SAFEGUARD}{clause}.{observed} Ces éléments justifient une vérification, "
            "pas une conclusion sur l'assuré, et ne remplacent pas l'examen d'un gestionnaire.",
            "",
        ]
    return _redact_uncited("\n".join(lines), cited)
