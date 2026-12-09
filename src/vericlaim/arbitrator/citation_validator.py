"""3-level citation, referential integrity, and semantic grounding validator."""

from __future__ import annotations

import re

from vericlaim.schemas.decision import (
    CitationValidationResult,
    CoverageDecision,
    DecisionOutput,
    FraudRiskLevel,
    PolicyClause,
    RouteDecision,
)
from vericlaim.schemas.evidence_store import ConsistencyStatus, EvidenceStore, SourceType

FORBIDDEN_ACCUSATORY_PATTERNS = [
    re.compile(r"fraude\s+confirmee", re.IGNORECASE),
    re.compile(r"fraude\s+av[eé]r[eé]e", re.IGNORECASE),
    re.compile(r"fraud\s+proven", re.IGNORECASE),
    re.compile(r"coupable(\s+de\s+fraude)?", re.IGNORECASE),
    re.compile(r"fraude\s+certaine", re.IGNORECASE),
    re.compile(r"escroc|escroquerie|\bfraudster\b", re.IGNORECASE),
]


def _extract_str_fact(
    store: EvidenceStore,
    *,
    source_type: SourceType,
    attr_key: str,
) -> str | None:
    for item in store.evidences:
        if item.source_type == source_type and attr_key in item.attributes:
            val = item.attributes[attr_key]
            if isinstance(val, str) and val.strip():
                return val.strip()
    return None


def _extract_numeric_fact(
    store: EvidenceStore,
    *,
    source_type: SourceType,
    attr_key: str,
) -> float | None:
    for item in store.evidences:
        if item.source_type == source_type and attr_key in item.attributes:
            val = item.attributes[attr_key]
            if isinstance(val, (int, float)):
                return float(val)
    return None


class CitationValidator:
    """Enforces schema, ID existence, and math/semantic grounding on Arbitrator outputs."""

    def validate(
        self,
        decision: DecisionOutput,
        evidence_store: EvidenceStore,
        clauses: list[PolicyClause],
    ) -> CitationValidationResult:
        """Validate all 3 levels; reject any hallucinated ID or ungrounded conclusion."""
        valid_ev_ids = evidence_store.evidence_ids()
        valid_clause_ids = {c.clause_id for c in clauses}

        missing_ev: list[str] = []
        missing_clauses: list[str] = []
        grounding_errors: list[str] = []

        if not decision.citations:
            grounding_errors.append("Aucune citation fournie dans la decision.")

        ev_cited = 0
        clause_cited = 0
        for raw_cid in decision.citations:
            cid = raw_cid.strip()
            if cid.startswith("ev-"):
                ev_cited += 1
                if cid not in valid_ev_ids:
                    missing_ev.append(cid)
            elif re.match(r"^C-\d+$", cid):
                clause_cited += 1
                if cid not in valid_clause_ids:
                    missing_clauses.append(cid)
            else:
                grounding_errors.append(f"Format de citation inconnu : '{cid}'.")

        if ev_cited == 0:
            grounding_errors.append("Au moins un identifiant de preuve 'ev-*' doit etre cite.")
        if clause_cited == 0:
            grounding_errors.append("Au moins une clause contractuelle 'C-*' doit etre citee.")

        # Level 3: Semantic & Deductible Math Grounding
        if decision.decision == CoverageDecision.COVERED:
            if decision.fraud_risk == FraudRiskLevel.HIGH:
                grounding_errors.append(
                    "Une decision 'covered' est interdite lorsque fraud_risk vaut 'high'."
                )
            if evidence_store.consistency.status == ConsistencyStatus.INCONSISTENT:
                grounding_errors.append(
                    "Une decision 'covered' est interdite sur un EvidenceStore 'inconsistent'."
                )
            est_amount = _extract_numeric_fact(
                evidence_store, source_type=SourceType.PDF, attr_key="amount_eur"
            )
            deductible = _extract_numeric_fact(
                evidence_store, source_type=SourceType.CONTRACT, attr_key="deductible_eur"
            )
            if decision.eligible_amount_eur is None:
                grounding_errors.append("Une decision 'covered' doit calculer eligible_amount_eur.")
            elif est_amount is None:
                grounding_errors.append(
                    "Une decision 'covered' exige un montant de devis extrait (SourceType.PDF)."
                )
            else:
                if decision.eligible_amount_eur > est_amount + 0.01:
                    grounding_errors.append(
                        f"Indemnite ({decision.eligible_amount_eur:.2f} EUR) superieure "
                        f"au devis ({est_amount:.2f} EUR)."
                    )
                if deductible is not None:
                    expected = max(0.0, est_amount - deductible)
                    if abs(decision.eligible_amount_eur - expected) > 0.5:
                        grounding_errors.append(
                            f"Calcul d'indemnite incoherent : attendu {expected:.2f} EUR "
                            f"(devis {est_amount:.2f} - franchise {deductible:.2f}), "
                            f"recu {decision.eligible_amount_eur:.2f} EUR."
                        )
            if "C-01" not in decision.citations:
                grounding_errors.append("Une decision 'covered' doit citer la clause C-01.")
            deductible_val = _extract_numeric_fact(
                evidence_store, source_type=SourceType.CONTRACT, attr_key="deductible_eur"
            )
            if deductible_val and deductible_val > 0 and "C-05" not in decision.citations:
                grounding_errors.append("Franchise non nulle : la clause C-05 doit etre citee.")

        elif decision.decision == CoverageDecision.NOT_COVERED:
            if decision.eligible_amount_eur not in (None, 0.0):
                grounding_errors.append(
                    "Une decision 'not_covered' ne peut pas accorder d'indemnite > 0."
                )
            if not any(cid in decision.citations for cid in ("C-01", "C-02")):
                grounding_errors.append(
                    "Une decision 'not_covered' doit citer une clause "
                    "d'exclusion/couverture (C-01 ou C-02)."
                )
            inc_type = _extract_str_fact(
                evidence_store, source_type=SourceType.FORM, attr_key="incident_type"
            )
            if (
                inc_type == "mechanical_failure"
                and "C-02" in valid_clause_ids
                and "C-02" not in decision.citations
            ):
                grounding_errors.append(
                    "Une exclusion de panne mecanique doit citer la clause C-02."
                )

        if decision.route == RouteDecision.FRAUD_REVIEW:
            if "C-04" in valid_clause_ids and "C-04" not in decision.citations:
                grounding_errors.append("Une orientation 'fraud_review' doit citer la clause C-04.")
            for pattern in FORBIDDEN_ACCUSATORY_PATTERNS:
                if pattern.search(decision.explanation):
                    grounding_errors.append(
                        "Formulation accusatoire interdite : un signal ne prouve pas la fraude."
                    )

        if (
            decision.route == RouteDecision.HUMAN_REVIEW
            and decision.decision == CoverageDecision.UNDETERMINED
            and "citation_invalid" not in decision.explanation.lower()
            and "C-03" in valid_clause_ids
            and "C-03" not in decision.citations
        ):
            grounding_errors.append(
                "Une orientation 'human_review' pour dossier incomplet doit citer la clause C-03."
            )

        is_valid = not (missing_ev or missing_clauses or grounding_errors)
        return CitationValidationResult(
            valid=is_valid,
            missing_evidence_ids=missing_ev,
            missing_clause_ids=missing_clauses,
            grounding_errors=grounding_errors,
        )
