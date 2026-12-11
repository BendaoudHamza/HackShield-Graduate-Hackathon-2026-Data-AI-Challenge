"""S9 - Draft letter (template based, French, always a draft for a human).

``draft_letter(decision, store, clauses) -> str`` never calls an LLM and never copies free text
from the claim: it only uses the decision, a few typed attributes of the store (amounts, dates,
gap flags, signal codes) and the titles of the applicable clauses. Free text written by the
policyholder or found in a document (which may contain instructions) never reaches the letter.

Four variants, chosen from the decision:

    covered (automatic)  amount of the estimate, deductible subtracted, eligible amount
    not_covered          why the claim is excluded (period, guarantee, mechanical failure)
    fraud_review route   strictly neutral: "des elements necessitent une verification
                         complementaire", the points to check, no score, no accusation
    anything else        human review: what is missing or unusable (clause C-03), or why the
                         file could not be processed automatically

Every letter starts with ``PROJET - a valider par un gestionnaire`` and ends with the list of the
cited clause ids (with their titles) and the cited evidence ids.

Wording (BUILD_GUIDE hard rule 4): no accusation vocabulary anywhere. The fraud score, the signal
codes and the name of the internal route never appear in the letter. ``tests/test_synthetic_cases.py``
checks every variant against the same vocabulary list as ``tests/test_fraud.py``.

Text is plain ASCII French (no accents), like the rest of the project, so it prints on any console.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from vericlaim.schemas import Clause, Decision, EvidenceStore

__all__ = ["FRAUD_REVIEW_SENTENCE", "HEADER", "draft_letter"]

HEADER = "PROJET - a valider par un gestionnaire"
FRAUD_REVIEW_SENTENCE = "des elements necessitent une verification complementaire"

#: Neutral description of what a signal asks a human to look at (signal code -> topic).
_SIGNAL_TOPICS: dict[str, str] = {
    "estimate_before_incident": "la date du devis par rapport a la date du sinistre declaree",
    "amount_mismatch": "le montant declare par rapport au total du devis",
    "severity_mismatch": "l'ampleur des dommages decrits par rapport aux photos",
    "overnight_unwitnessed": "les circonstances et l'horaire du sinistre",
    "high_amount": "le montant declare",
    "damage_not_visible": "les dommages visibles sur les photos",
}

_INCIDENT_LABELS = {"collision": "collision", "mechanical_failure": "panne mecanique"}

#: The contract title of C-04 contains the word "fraud": the letter uses a neutral title instead.
_NEUTRAL_TITLES: dict[str, str] = {"C-04": "Verification complementaire des pieces"}


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #


def _eur(value: object) -> str | None:
    """1550 -> '1550', 1550.5 -> '1550.50', anything that is not a finite number -> None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return f"{value:.0f}" if float(value).is_integer() else f"{value:.2f}"


def _attr(store: EvidenceStore, evidence_id: str, key: str) -> object:
    ev = store.get(evidence_id)
    return None if ev is None else ev.attributes.get(key)


def _is_clause(identifier: str) -> bool:
    return identifier.startswith("C-")


def _unique(items: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(items))


def _bullets(items: Sequence[str]) -> list[str]:
    return [f"  - {item}" for item in items]


# --------------------------------------------------------------------------- #
# What is missing / what needs a look (typed facts only)
# --------------------------------------------------------------------------- #


def _gaps(store: EvidenceStore) -> list[str]:
    """Plain-language list of the missing, unusable or unprocessable items of the file."""
    labels: list[str] = []
    for ev in store.evidences:
        attrs = ev.attributes
        evidence_id = ev.evidence_id
        if attrs.get("invalid_input") is True:
            labels.append("le dossier transmis est incomplet ou contient des informations invalides")
        elif attrs.get("integrity_issue") is True:
            labels.append("un element du dossier n'a pas pu etre traite automatiquement et doit etre verifie")
        elif attrs.get("missing") is True or attrs.get("low_quality") is True:
            if evidence_id.startswith("ev-pdf-"):
                labels.append("le devis de reparation (absent ou inexploitable)")
            elif evidence_id.startswith("ev-image-"):
                labels.append("une ou plusieurs photos du sinistre (absentes ou inexploitables)")
            else:
                labels.append("des informations du formulaire ou de la police n'ont pas pu etre lues")
    description = store.get("ev-form-description")
    if description is not None and description.attributes.get("description_provided") is False:
        labels.append("la description du sinistre")
    return _unique(labels)


def _points_to_check(store: EvidenceStore) -> list[str]:
    """Neutral topics behind the signals that count (informational signals are left out)."""
    topics = [
        _SIGNAL_TOPICS[signal.code]
        for signal in store.fraud.signal_details
        if not signal.informational and signal.code in _SIGNAL_TOPICS
    ]
    return _unique(topics)


def _exclusion_reasons(decision: Decision, store: EvidenceStore) -> list[str]:
    reasons: list[str] = []
    period = store.get("ev-policy-period")
    if period is not None and period.attributes.get("incident_in_policy_period") is False:
        start, end = period.attributes.get("effective_from"), period.attributes.get("effective_to")
        when = period.attributes.get("incident_date")
        window = f" ({start} au {end})" if start and end else ""
        reasons.append(
            f"la date du sinistre{f' ({when})' if when else ''} se situe hors de la periode de validite "
            f"de votre police{window}."
        )
    coverage = store.get("ev-policy-coverage")
    if coverage is not None and coverage.attributes.get("coverage_includes_incident_type") is False:
        kind = _INCIDENT_LABELS.get(str(coverage.attributes.get("incident_type")), "declare")
        reasons.append(f"le type de sinistre ({kind}) ne correspond a aucune garantie souscrite dans votre police.")
    if "C-02" in decision.citations:
        reasons.append(
            "conformement a la clause C-02, une panne mecanique sans collision assuree est exclue "
            "de la garantie dommages collision."
        )
    return reasons


# --------------------------------------------------------------------------- #
# The four variants: (subject, body lines)
# --------------------------------------------------------------------------- #


def _covered(decision: Decision, store: EvidenceStore) -> tuple[str, list[str]]:
    estimate = _eur(_attr(store, "ev-pdf-estimate-amount", "amount_eur"))
    deductible = _eur(_attr(store, "ev-policy-deductible", "deductible_eur"))
    eligible = _eur(decision.eligible_amount_eur)
    body = ["Nous avons examine votre declaration de sinistre. Elle est acceptee au titre de votre contrat.", ""]
    if estimate is not None:
        body.append(f"Montant du devis de reparation : {estimate} EUR")
    body.append(
        f"Franchise deduite : {deductible} EUR" if deductible is not None else "Aucune franchise n'est indiquee dans votre police."
    )
    if eligible is not None:
        body.append(f"Montant eligible : {eligible} EUR")
    return "decision sur votre declaration de sinistre : acceptee", body


def _not_covered(decision: Decision, store: EvidenceStore) -> tuple[str, list[str]]:
    reasons = _exclusion_reasons(decision, store) or ["le sinistre releve d'une exclusion de votre contrat."]
    body = [
        "Nous avons examine votre declaration de sinistre. Elle ne peut pas etre prise en charge "
        "au titre de votre contrat, pour la raison suivante :" if len(reasons) == 1 else
        "Nous avons examine votre declaration de sinistre. Elle ne peut pas etre prise en charge "
        "au titre de votre contrat, pour les raisons suivantes :",
        *_bullets(reasons),
        "",
        "Si vous pensez que cette decision repose sur une information incomplete, vous pouvez demander "
        "un nouvel examen en transmettant les justificatifs utiles.",
    ]
    return "decision sur votre declaration de sinistre : non prise en charge", body


def _fraud_review(decision: Decision, store: EvidenceStore) -> tuple[str, list[str]]:
    topics = _points_to_check(store)
    body = [
        f"Apres examen de votre dossier, {FRAUD_REVIEW_SENTENCE} par un gestionnaire avant toute decision.",
        "Aucune conclusion n'est tiree a ce stade.",
    ]
    if topics:
        body += ["", "Points a verifier :", *_bullets(topics)]
    body += ["", "Nous pourrons vous contacter pour obtenir des precisions ou des justificatifs complementaires."]
    return "votre declaration de sinistre : verification complementaire", body


def _human_review(decision: Decision, store: EvidenceStore) -> tuple[str, list[str]]:
    gaps = _gaps(store)
    if gaps:
        body = [
            "Nous ne pouvons pas traiter votre declaration automatiquement. Pour poursuivre l'instruction, "
            "les elements suivants sont manquants, inexploitables ou a verifier :",
            *_bullets(gaps),
            "",
            "Merci de nous transmettre les pieces manquantes ou de nous contacter. L'absence d'une piece "
            "ne constitue pas, en soi, un motif de refus : un gestionnaire examinera votre dossier.",
        ]
    else:
        body = [
            "Votre dossier necessite une verification complementaire par un gestionnaire avant toute decision.",
            "Nous pourrons vous contacter si des precisions sont necessaires.",
        ]
    return "votre declaration de sinistre : pieces ou verification complementaires", body


# --------------------------------------------------------------------------- #
# Footer and entry point
# --------------------------------------------------------------------------- #


def _footer(decision: Decision, clauses: Sequence[Clause]) -> list[str]:
    titles = {**{c.clause_id: c.title for c in clauses}, **_NEUTRAL_TITLES}
    cited = _unique(decision.citations)
    cited_clauses = sorted(c for c in cited if _is_clause(c))
    cited_evidence = [c for c in cited if not _is_clause(c)]
    lines = ["Clauses citees :"]
    lines += _bullets([f"{cid} : {titles[cid]}" if cid in titles else cid for cid in cited_clauses]) or ["  aucune"]
    lines.append("Elements cites : " + (", ".join(cited_evidence) or "aucun"))
    return lines


def draft_letter(decision: Decision, store: EvidenceStore, clauses: Sequence[Clause]) -> str:
    """Return the draft letter for ``decision`` (plain text, French, headed as a draft)."""
    if decision.decision == "covered" and decision.route == "automatic":
        subject, body = _covered(decision, store)
    elif decision.decision == "not_covered":
        subject, body = _not_covered(decision, store)
    elif decision.route == "fraud_review":
        subject, body = _fraud_review(decision, store)
    else:
        subject, body = _human_review(decision, store)

    lines = [
        HEADER,
        "",
        f"Dossier : {store.claim_id}",
        f"Objet : {subject}",
        "",
        "Madame, Monsieur,",
        "",
        *body,
        "",
        *_footer(decision, clauses),
        "",
        "Cordialement,",
        "Le service des sinistres",
    ]
    return "\n".join(lines) + "\n"