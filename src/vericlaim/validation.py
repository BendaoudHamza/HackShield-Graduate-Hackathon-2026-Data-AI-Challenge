"""Validation d'entree (CODE) : le dossier est-il complet et lisible ?

Un dossier invalide s'arrete ici : etat `invalid_input`, route revue humaine.
"""
from __future__ import annotations

from .images import RASTER_SUFFIXES
from .interfaces import ClaimContext, ValidationResult

SUPPORTED_SUFFIXES = {".svg", ".txt", ".pdf"} | RASTER_SUFFIXES


def validate_claim(ctx: ClaimContext) -> ValidationResult:
    reasons: list[str] = []
    if ctx.policy is None:
        reasons.append(f"police inconnue : {ctx.claim.policy_id}")
    for att in ctx.attachments:
        if not att.exists:
            reasons.append(f"piece jointe introuvable : {att.declared}")
        elif att.suffix not in SUPPORTED_SUFFIXES:
            reasons.append(f"type de fichier non supporte : {att.declared}")
    if reasons:
        return ValidationResult(ok=False, error_state="invalid_input", reasons=reasons)
    return ValidationResult(ok=True)