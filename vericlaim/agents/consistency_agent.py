"""Auditeur de coherence : croise les modalites et liste les contradictions.

- inconsistent : au moins une contradiction materielle (dates, montants, gravite, texte suspect) ;
- ambiguous    : pas de contradiction, mais une piece manque, est inexploitable ou ne recoupe pas ;
- consistent   : rien a signaler.
Chaque probleme cite les evidence_id concernes.
"""
from __future__ import annotations

from vericlaim.agents.checks import run_checks
from vericlaim.schemas import Consistency, Evidence


def audit(evidences: list[Evidence]) -> Consistency:
    findings = run_checks(evidences)
    issues = [f.as_text() for f in findings]
    if any(f.kind == "material" for f in findings):
        status = "inconsistent"
    elif findings:
        status = "ambiguous"
    else:
        status = "consistent"
    return Consistency(status=status, issues=issues)
