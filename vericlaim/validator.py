"""Validation automatique des sorties.

1. L'EvidenceStore est valide contre contracts/evidence-store.schema.json.
2. Chaque citation d'une decision doit exister : evidence_id dans l'EvidenceStore,
   clause_id dans le contrat. Sinon la decision est REJETEE explicitement
   (status=citation_invalid, route=human_review) et l'erreur reste visible.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator

from .models import Decision, ErrorState, EvidenceStore, PipelineIssue, Reason

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "contracts" / "evidence-store.schema.json"
EV_RE = re.compile(r"^ev-[a-z0-9-]+$")
FORBIDDEN_WORDING = ["fraude averee", "fraude prouvee", "proven fraud", "fraud confirmed", "est un fraudeur"]


@lru_cache(maxsize=1)
def _schema_validator() -> Draft202012Validator:
    return Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8")))


def schema_errors(store: EvidenceStore) -> list[str]:
    data = json.loads(store.model_dump_json())
    errors = [f"{'/'.join(map(str, e.path)) or '<racine>'}: {e.message}"
              for e in _schema_validator().iter_errors(data)]
    seen, dups = set(), set()
    for ev in store.evidences:
        (dups if ev.evidence_id in seen else seen).add(ev.evidence_id)
    errors += [f"evidence_id duplique : {d}" for d in sorted(dups)]
    return errors


def invalid_citations(decision: Decision, store: EvidenceStore, clause_ids: set[str]) -> list[str]:
    known = store.ids() | clause_ids
    cited = list(decision.citations)
    for r in decision.reasons:
        cited += r.citations
    return sorted({c for c in cited if c not in known})


def check_decision(decision: Decision, store: EvidenceStore, clause_ids: set[str]) -> list[str]:
    problems = [f"citation inexistante : {c}" for c in invalid_citations(decision, store, clause_ids)]
    if decision.route == "automatic" and decision.needs_human_review:
        problems.append("route automatique incompatible avec needs_human_review=true")
    if decision.decision in ("covered", "not_covered"):
        if not any(EV_RE.match(c) for c in decision.citations):
            problems.append("decision sans preuve citee (evidence_id)")
        if not any(c in clause_ids for c in decision.citations):
            problems.append("decision sans clause contractuelle citee")
    for r in decision.reasons:
        if not r.citations:
            problems.append(f"affirmation sans citation : {r.text[:60]}")
    blob = (decision.explanation + " " + " ".join(decision.fraud_signals)).lower()
    problems += [f"formulation interdite : '{w}'" for w in FORBIDDEN_WORDING if w in blob]
    return problems


def enforce(decision: Decision, store: EvidenceStore, clause_ids: set[str]) -> Decision:
    """Retourne la decision si elle est valide, sinon une decision de repli observable."""
    problems = check_decision(decision, store, clause_ids)
    if not problems:
        return decision
    errors = list(decision.errors) + [
        PipelineIssue(state=ErrorState.CITATION_INVALID, step="validator", message=p) for p in problems
    ] + [PipelineIssue(state=ErrorState.NEEDS_HUMAN_REVIEW, step="validator",
                       message="Decision rejetee par le validateur : revue humaine obligatoire.")]
    valid_cites = [c for c in decision.citations if c in store.ids() | clause_ids]
    return decision.model_copy(update={
        "decision": "undetermined",
        "route": "human_review",
        "needs_human_review": True,
        "eligible_amount_eur": None,
        "confidence": 0.0,
        "citations": valid_cites,
        "status": "citation_invalid",
        "explanation": "Decision automatique rejetee (" + "; ".join(problems) + "). Revue humaine requise.",
        "reasons": [Reason(text=f"Sortie rejetee : {p}", citations=[]) for p in problems],
        "errors": errors,
    })
