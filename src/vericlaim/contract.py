"""Contract reasoner: parses synthetic auto policy clauses and links policy coverage."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import date
from pathlib import Path
from typing import Any

from .schemas import EvidenceItem


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()


# Reviewed starter wording. If a section is edited, its old executable rule
# cannot be applied until the new wording has been mapped and tested.
APPROVED_WORDING = {
    "C-01": "38c11f9325ee2fe44803ab7f60c59efafa3c84637c8d6575d6d1160b83067732",
    "C-02": "04c9b91fc903ff835e3cc82f3129673d20b19a6b115d3e2a9728423f8c1d0dec",
    "C-03": "a8b15808bf3050d43d9df4faf96761be59d0c3f4f73bb6edb1551f691f301937",
    "C-04": "7734a7d0338a5a8b09ab4acf87f30b791f793e6ac548da56f83fbad0f2794941",
    "C-05": "3b6099323cee9374a04c6582846aab47d714b4b6b39a1f899883b70e86237fdb",
}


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
        if clause_id in clauses or not body:
            raise ValueError("Duplicate or empty policy clause")
        section = {"clause_id": clause_id, "title": title, "body": body, "file": contract_md_path.name}
        base_kinds = {"C-01": "COVERAGE", "C-02": "EXCLUSION", "C-03": "PROCEDURE",
                      "C-04": "PROCEDURE", "C-05": "PROCEDURE"}
        metadata = dict(re.findall(r"^(Kind|Applies-To|Effect|When):[ \t]*([^\r\n]+)$", body, re.M))
        if clause_id in base_kinds:
            digest = hashlib.sha256(" ".join(body.split()).encode()).hexdigest()
            if digest != APPROVED_WORDING[clause_id]:
                raise ValueError("Changed clause requires rule review")
            if metadata:
                raise ValueError("Use a separate clause for endorsements")
            section["kind"] = base_kinds[clause_id]
        else:
            kind = metadata.get("Kind", "").strip().upper()
            if kind == "AVENANT":
                kind = "ENDORSEMENT"
            scope = metadata.get("Applies-To", "").strip()
            effect = metadata.get("Effect", "").strip()
            if (kind not in {"EXCLUSION", "ENDORSEMENT"} or scope not in {"collision", "mechanical_failure"}
                    or effect not in {"allow", "deny"} or (kind == "EXCLUSION" and effect != "deny")):
                raise ValueError("Unsupported or unscoped contract section")
            when_raw = metadata.get("When", "").strip()
            triggers = [term.strip() for term in when_raw.split(",") if term.strip()] if when_raw else []
            section.update(kind=kind, scope=scope, effect=effect)
            if triggers:
                section["when"] = triggers
        clauses[clause_id] = section
    return clauses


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
    has_collision_cov = bool({"collision_damage", "dommages_collision"} & set(coverages))

    incident_ev = next((e for e in evidences if e.evidence_id == "ev-form-incident-description"), None)
    incident_type = (incident_ev.attributes.get("incident_type", "collision") if incident_ev else "collision").lower()
    incident_desc_folded = _fold(str(incident_ev.attributes.get("description", ""))) if incident_ev else ""

    date_ev = next((e for e in evidences if e.evidence_id == "ev-form-incident-date"), None)
    incident_date = date.fromisoformat(date_ev.attributes["incident_date"])
    eff_from = date.fromisoformat(policy["effective_from"])
    eff_to = date.fromisoformat(policy["effective_to"])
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
                "effective_from": policy["effective_from"],
                "effective_to": policy["effective_to"],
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
                source_ref=f"{clause['file']}#{clause_id}",
                claim=f"Clause {clause_id} ({clause['title']}) : {clause['body']} ({reason})",
                confidence=0.98,
                attributes={"clause_id": clause_id, "title": clause["title"], "kind": clause["kind"],
                            **({"effect": clause["effect"]} if "effect" in clause else {})},
            )
        )

    # C-02: Mechanical failure exclusion
    if not within_dates:
        return contract_evidences
    for clause in clauses.values():
        if clause.get("scope") == incident_type:
            triggers = clause.get("when")
            if triggers and not any(_fold(term) in incident_desc_folded for term in triggers):
                continue
            add_clause(clause["clause_id"], "regle applicable au sinistre")
    if incident_type == "mechanical_failure":
        add_clause("C-02", "panne mecanique hors collision")
        return contract_evidences

    # C-03: Missing required evidence (no estimate document or missing file)
    if not has_estimate_document or missing_files:
        add_clause("C-03", "piece justificative manquante, revue humaine requise")

    # C-01: Collision damage coverage
    if incident_type == "collision" and has_collision_cov:
        add_clause("C-01", "sinistre collision dans la periode de validite de la police")
        if has_estimate_document and not missing_files:
            add_clause("C-05", f"franchise applicable de {deductible:g} EUR")

    return contract_evidences
