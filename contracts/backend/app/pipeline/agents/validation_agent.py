"""Agent de validation — première étape du pipeline.

Contrôles : formats de fichiers, tailles, extensions autorisées,
lisibilité minimale, pièces requises selon le produit d'assurance.
Produit des états `invalid_input` / `low_quality` observables.
"""
from __future__ import annotations

from pathlib import Path

from app.config import settings
from app.pipeline.context import ClaimContext, DocumentInfo
from app.pipeline.errors import ErrorState, PipelineError

IMAGE_EXT = {"png", "jpg", "jpeg", "svg"}
TEXT_EXT = {"txt", "md"}
DOC_EXT = {"pdf"}
JSON_EXT = {"json"}

# Pièces attendues pour un dossier auto complet (clause C-03 : description
# de l'incident + preuve raisonnable du dommage).
REQUIRED_DOC_ROLES = {"form": 1, "image": 1, "estimate": 1}


def sniff_doc_type(filename: str, path: Path) -> str | None:
    """Détermine le type de pièce par son extension ; None si interdit."""
    ext = filename.rsplit(".", 1)[-1].lower()
    if ext in IMAGE_EXT:
        return "image"
    if ext in DOC_EXT:
        return "pdf"
    if ext in TEXT_EXT:
        return "txt"
    if ext in JSON_EXT:
        return "form"
    return None


def classify_role(doc_id: str, doc_type: str, filename: str) -> str:
    """Rôle fonctionnel d'une pièce : form | image | estimate | other."""
    lowered = (doc_id + " " + filename).lower()
    if doc_type == "form" or "claim" in lowered and doc_type == "json":
        return "form"
    if doc_type == "image":
        return "image"
    if any(k in lowered for k in ("estimate", "devis", "repair")):
        return "estimate"
    if doc_type == "pdf":
        return "estimate" if any(k in lowered for k in ("estimate", "devis")) else "other"
    return "other"


def validate_documents(ctx: ClaimContext) -> list[str]:
    """Valide chaque pièce ; retourne la liste des rôles manquants.

    Lève PipelineError(invalid_input) si aucune déclaration exploitable,
    marque `rejected` les fichiers interdits et `unreadable` les fichiers
    vides ou illisibles (état low_quality à l'étape d'analyse).
    """
    issues: list[str] = []
    max_bytes = settings.max_upload_mb * 1024 * 1024
    allowed = {e.strip().lower() for e in settings.allowed_extensions.split(",")}

    if not ctx.form:
        issues.append("Aucune déclaration de sinistre exploitable dans le dossier.")

    roles_present: set[str] = set()
    for doc in ctx.documents:
        ext = doc.filename.rsplit(".", 1)[-1].lower() if "." in doc.filename else ""
        if ext not in allowed:
            doc.status = "rejected"
            issues.append(
                f"Format non supporté : '{doc.filename}' (extension '{ext}' interdite)."
            )
            ctx.log("document_rejected", level="warn", filename=doc.filename, reason="extension")
            continue
        if doc.size_bytes <= 0:
            doc.status = "unreadable"
            issues.append(f"Fichier vide : '{doc.filename}'.")
            continue
        if doc.size_bytes > max_bytes:
            doc.status = "rejected"
            issues.append(
                f"Fichier trop volumineux : '{doc.filename}' "
                f"({doc.size_bytes / 1e6:.1f} Mo > {settings.max_upload_mb} Mo)."
            )
            continue
        doc.status = "ok"
        roles_present.add(classify_role(doc.doc_id, doc.doc_type, doc.filename))

    if ctx.form:
        roles_present.add("form")

    missing_roles = [
        role for role, minimum in REQUIRED_DOC_ROLES.items()
        if sum(1 for r in roles_present if r == role) < minimum
    ]
    if "form" in missing_roles:
        raise PipelineError(
            ErrorState.INVALID_INPUT,
            "Aucune déclaration de sinistre (formulaire JSON) fournie — dossier invalide.",
            {"missing_roles": missing_roles},
        )

    # Les images/documents manquants ne rendent pas le dossier invalide :
    # ils déclenchent une revue humaine (clause C-03), gérée par l'arbitre.
    return missing_roles
