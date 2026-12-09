"""Contract reasoner: parses synthetic auto policy clauses and links policy coverage."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Any

from .schemas import EvidenceItem


def load_contract_clauses(contract_md_path: Path) -> dict[str, dict[str, str]]:
    """Parse markdown clauses like '## Clause C-01 - Collision damage' into a dict."""
    text = contract_md_path.read_text(encoding="utf-8")
    pattern = re.compile(r"^##\s+Clause\s+(C-\d+)\s*-\s*(.+)$", re.MULTILINE)
    matches = list(pattern.finditer(text))

    clauses: dict[str, dict[str, str]] = {}
    for idx, match in enumerate(matches):
        clause_id = match.group(1).strip()
        title = match.group(2).strip()
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        clauses[clause_id] = {"clause_id": clause_id, "title": title, "body": body}
    return clauses


def _parse_iso_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _normalize_coverage(policy: dict[str, Any]) -> list[str]:
    cov = policy.get("coverage", [])
    if isinstance(cov, str):
        return [cov.lower().replace(" ", "_")]
    return [str(c).lower().replace(" ", "_") for c in cov]


def evaluate_contract(
    policy: dict[str, Any],
    evidences: list[EvidenceItem],
    clauses: dict[str, dict[str, str]],
    has_estimate_document: bool,
    missing_files: list[str],
) -> list[EvidenceItem]:
    """Match policy details and applicable contract clauses and return contract EvidenceItems."""
    contract_evidences: list[EvidenceItem] = []

    policy_id = policy.get("policy_id", "POL-UNKNOWN")
    deductible = float(policy.get("deductible_eur", 0))
    coverages = _normalize_coverage(policy)
    has_collision_cov = any("collision" in c for c in coverages)

    incident_ev = next((e for e in evidences if e.evidence_id == "ev-form-incident-description"), None)
    incident_type = (incident_ev.attributes.get("incident_type", "collision") if incident_ev else "collision").lower()

    date_ev = next((e for e in evidences if e.evidence_id == "ev-form-incident-date"), None)
    incident_date = _parse_iso_date(date_ev.attributes.get("incident_date") if date_ev else None)
    eff_from = _parse_iso_date(policy.get("effective_from"))
    eff_to = _parse_iso_date(policy.get("effective_to"))

    within_dates = True
    if incident_date and eff_from and eff_to:
        within_dates = eff_from <= incident_date <= eff_to

    contract_evidences.append(
        EvidenceItem(
            evidence_id="ev-policy-summary",
            source_type="contract",
            source_ref=f"{policy_id}#coverage",
            claim=(
                f"Police {policy_id} : garanties={coverages}, franchise={deductible:g} EUR, "
                f"validite_date_sinistre={'oui' if within_dates else 'non'}."
            ),
            confidence=1.0,
            attributes={
                "policy_id": policy_id,
                "coverages": coverages,
                "has_collision_coverage": has_collision_cov,
                "deductible_eur": deductible,
                "within_effective_dates": within_dates,
            },
        )
    )

    def add_clause(clause_id: str, reason: str) -> None:
        clause = clauses.get(clause_id)
        if not clause:
            return
        contract_evidences.append(
            EvidenceItem(
                evidence_id=f"ev-contract-{clause_id.lower()}",
                source_type="contract",
                source_ref=f"auto-policy-synthetic.md#{clause_id}",
                claim=f"Clause {clause_id} ({clause['title']}) : {clause['body']} ({reason})",
                confidence=0.98,
                attributes={"clause_id": clause_id, "title": clause["title"]},
            )
        )

    # C-02: Mechanical failure exclusion
    if incident_type == "mechanical_failure" or not has_collision_cov:
        add_clause("C-02", "panne mecanique hors collision ou garantie collision absente")
        return contract_evidences

    # C-03: Missing required evidence (no estimate document or missing file)
    if not has_estimate_document or missing_files:
        add_clause("C-03", "piece justificative manquante, revue humaine requise")

    # C-01: Collision damage coverage
    if incident_type == "collision" and has_collision_cov:
        add_clause("C-01", "sinistre collision dans la periode de validite de la police")

    # C-05: Deductible application
    if incident_type == "collision" and has_collision_cov and has_estimate_document and not missing_files:
        add_clause("C-05", f"franchise applicable de {deductible:g} EUR")

    return contract_evidences
