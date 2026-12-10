"""Chargement des donnees du starter (claims, polices, contrat, resultats attendus)."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from .schemas import Claim, Clause, ExpectedResult, Policy

# Racine du depot : src/vericlaim/loader.py -> .. -> .. -> racine
REPO_ROOT = Path(__file__).resolve().parents[2]
DATASET_DIR = REPO_ROOT / "data" / "synthetic-dataset"

_CLAUSE_HEADING = re.compile(r"^##\s+Clause\s+(C-\d{2,3})\s*-\s*(.+?)\s*$")


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_claims(dataset_dir: Path = DATASET_DIR) -> list[Claim]:
    return [Claim.model_validate(c) for c in _read_json(dataset_dir / "claims.json")]


def load_policies(dataset_dir: Path = DATASET_DIR) -> dict[str, Policy]:
    return {p["policy_id"]: Policy.model_validate(p) for p in _read_json(dataset_dir / "policies.json")}


def load_expected(dataset_dir: Path = DATASET_DIR) -> dict[str, ExpectedResult]:
    """La CORRECTION. A utiliser uniquement dans l'evaluation, jamais dans le pipeline."""
    return {
        r["claim_id"]: ExpectedResult.model_validate(r)
        for r in _read_json(dataset_dir / "expected-results.json")
    }


def default_contract() -> Path:
    """Contrat utilise : variable VERICLAIM_CONTRACT, sinon le contrat synthetique."""
    return Path(os.getenv("VERICLAIM_CONTRACT") or DATASET_DIR / "contracts" / "auto-policy-synthetic.md")


def load_contract_rules(contract_path: Path | None = None) -> dict:
    """Regles du contrat (`<contrat>.rules.json`). Refuse un numero de clause absent du contrat."""
    contract_path = contract_path or default_contract()
    rules = _read_json(contract_path.with_suffix(".rules.json"))
    known = {c.clause_id for c in load_clauses(contract_path)}
    used = [v["clause"] for v in rules["coverage"].values()] + list(rules["exclusions"].values())
    used += [rules[k] for k in ("evidence_clause", "fraud_clause", "deductible_clause")]
    unknown = sorted({c for c in used if c is not None and c not in known})
    if unknown:
        raise ValueError(f"{contract_path.name}: clauses citees par les regles mais absentes : {unknown}")
    return rules


def load_clauses(contract_path: Path | None = None) -> list[Clause]:
    """Decoupe le contrat Markdown : une clause par titre `## Clause C-xx - Titre`."""
    contract_path = contract_path or default_contract()
    clauses: list[Clause] = []
    current: dict | None = None
    for line in contract_path.read_text(encoding="utf-8").splitlines():
        m = _CLAUSE_HEADING.match(line)
        if m:
            if current:
                clauses.append(_make_clause(current))
            current = {"clause_id": m.group(1), "title": m.group(2), "lines": []}
        elif current is not None:
            current["lines"].append(line)
    if current:
        clauses.append(_make_clause(current))
    return clauses


def _make_clause(raw: dict) -> Clause:
    return Clause(clause_id=raw["clause_id"], title=raw["title"], text="\n".join(raw["lines"]).strip())


# --------------------------------------------------------------------------
# Pieces jointes
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class AttachmentRef:
    declared: str  # chemin tel qu'ecrit dans claims.json
    path: Path  # chemin resolu
    exists: bool
    suffix: str  # ".svg", ".txt", ".pdf", ...


def resolve_attachments(claim: Claim, base_dir: Path = DATASET_DIR) -> list[AttachmentRef]:
    """Resout les chemins relatifs (ex. ../sample-claim/damage-left-side.svg).

    Ne leve pas d'erreur si un fichier manque : c'est a l'etape de validation
    (etat `invalid_input`) de decider quoi faire.
    """
    refs = []
    for declared in claim.attachments:
        p = (base_dir / declared).resolve()
        refs.append(AttachmentRef(declared=declared, path=p, exists=p.is_file(), suffix=p.suffix.lower()))
    return refs
