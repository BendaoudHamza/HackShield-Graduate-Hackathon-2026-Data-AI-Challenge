"""Resolve stored claim attachments without trusting client-provided paths."""

from __future__ import annotations

import hashlib
from pathlib import Path

from backend.evidence.models import AgentInput, AttachmentRef, SourceType
from backend.multimodal.pipeline import DATA_ROOT, build_agent_input
from backend.services.persistence import PersistenceService


class AttachmentIntegrityError(ValueError):
    """The persisted metadata and the secured file no longer match."""


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _resolve_storage_path(storage_root: Path, storage_ref: str) -> Path:
    if not storage_ref or Path(storage_ref).name != storage_ref or any(
        separator in storage_ref for separator in ("/", "\\")
    ):
        raise AttachmentIntegrityError("Référence de stockage de pièce invalide.")
    root = storage_root.resolve()
    candidate = (root / storage_ref).resolve()
    if not candidate.is_relative_to(root):
        raise AttachmentIntegrityError("La pièce sort de la racine de stockage sécurisée.")
    if not candidate.is_file():
        raise AttachmentIntegrityError("Le fichier sécurisé associé à la pièce est introuvable.")
    return candidate


async def build_persisted_agent_input(
    persistence: PersistenceService,
    *,
    claim_id: str,
    domain: str,
    form_data: dict,
    run_id: str,
    storage_root: Path,
) -> AgentInput:
    """Build an AgentInput from claim-owned metadata and verified file bytes."""

    claim = await persistence.claims.get(claim_id)
    if claim is None:
        raise LookupError("Dossier introuvable.")
    owned_ids = set(claim.get("attachment_ids", []))
    metadata_items = await persistence.list_attachments(claim_id)
    metadata_ids = {str(item.get("attachment_id", "")) for item in metadata_items}
    if metadata_ids != owned_ids:
        raise AttachmentIntegrityError(
            "Les métadonnées des pièces ne correspondent pas à l'inventaire du dossier."
        )
    attachments: list[AttachmentRef] = []
    form_attachments: list[dict[str, str]] = []

    for metadata in metadata_items:
        attachment_id = str(metadata.get("attachment_id", ""))
        if metadata.get("claim_id") != claim_id or attachment_id not in owned_ids:
            raise AttachmentIntegrityError("La pièce n'appartient pas au dossier demandé.")
        path = _resolve_storage_path(storage_root, str(metadata.get("storage_ref", "")))
        expected_size = metadata.get("size_bytes")
        if not isinstance(expected_size, int) or path.stat().st_size != expected_size:
            raise AttachmentIntegrityError("La taille de la pièce ne correspond pas aux métadonnées.")
        expected_sha256 = metadata.get("sha256")
        if not isinstance(expected_sha256, str) or _file_sha256(path) != expected_sha256:
            raise AttachmentIntegrityError("L'empreinte SHA-256 de la pièce est invalide.")
        try:
            media_type = SourceType(str(metadata.get("media_type")))
        except ValueError as exc:
            raise AttachmentIntegrityError("Le type métier de la pièce est invalide.") from exc
        filename = str(metadata.get("filename") or attachment_id)
        attachments.append(
            AttachmentRef(
                attachment_id=attachment_id,
                media_type=media_type,
                path=str(path),
                filename=filename,
                content_type=str(metadata.get("content_type")) if metadata.get("content_type") else None,
                size_bytes=expected_size,
                sha256=expected_sha256,
                source_ref_base=filename,
            )
        )
        form_attachments.append({"path": filename, "type": media_type.value})

    normalized_form = {**form_data, "claim_id": claim_id, "attachments": form_attachments}
    return AgentInput(
        claim_id=claim_id,
        domain=domain,
        form_data=normalized_form,
        attachments=attachments,
        run_id=run_id,
    )


def build_synthetic_agent_input(form_data: dict, *, claim_id: str, domain: str, run_id: str) -> AgentInput:
    """Resolve official synthetic references inside the immutable data root."""

    form = {**form_data, "claim_id": claim_id, "domain": domain}
    agent_input, routing_errors = build_agent_input(
        form,
        DATA_ROOT / "synthetic-dataset" / "claims.json",
        DATA_ROOT,
    )
    if routing_errors:
        messages = "; ".join(str(item.get("message", "pièce invalide")) for item in routing_errors)
        raise AttachmentIntegrityError(messages)
    return agent_input.model_copy(update={"run_id": run_id})


__all__ = [
    "AttachmentIntegrityError",
    "build_persisted_agent_input",
    "build_synthetic_agent_input",
]
