"""Etape 1 : reception, normalisation et validation du dossier entrant.

Accepte les deux formats presents dans le depot :
- data/sample-claim/claim.json (police incluse, pieces jointes typees) ;
- data/synthetic-dataset/claims.json (police referencee par policy_id).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .models import Attachment, Claim, ErrorState, PipelineIssue, Policy
from .text_utils import infer_incident_type, normalize_coverage, parse_date

IMAGE_EXT = {".svg", ".png", ".jpg", ".jpeg", ".webp", ".bmp"}
PDF_EXT = {".pdf"}
TEXT_EXT = {".txt", ".md"}
MAX_FILE_BYTES = 25 * 1024 * 1024


class IntakeError(Exception):
    """Dossier inexploitable : le pipeline s'arrete avec l'etat invalid_input."""

    def __init__(self, issues: list[PipelineIssue]):
        self.issues = issues
        super().__init__("; ".join(i.message for i in issues))


def load_policies(path: str | Path | None) -> dict[str, Policy]:
    if not path:
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {p["policy_id"]: Policy(**p) for p in data}


def _classify(path: Path, declared: str | None) -> str:
    ext = path.suffix.lower()
    if ext in IMAGE_EXT:
        return "image"
    if ext in PDF_EXT:
        return "pdf"
    if ext in TEXT_EXT:
        # le depot utilise un .txt qui "joue le role d'un PDF" (DATASETS.md)
        return "text"
    return "unknown"


def normalize_claim(
    raw: dict[str, Any],
    base_dir: Path,
    source_path: str,
    policies: dict[str, Policy] | None = None,
) -> tuple[Claim, list[PipelineIssue]]:
    """Construit un Claim normalise et la liste des problemes non bloquants."""
    issues: list[PipelineIssue] = []
    policies = policies or {}

    if not isinstance(raw, dict):
        raise IntakeError([PipelineIssue(state=ErrorState.INVALID_INPUT, step="intake",
                                         message="Le dossier n'est pas un objet JSON.")])
    claim_id = raw.get("claim_id")
    if not claim_id or not isinstance(claim_id, str):
        raise IntakeError([PipelineIssue(state=ErrorState.INVALID_INPUT, step="intake",
                                         message="Champ obligatoire 'claim_id' absent.")])

    incident = raw.get("incident") or {}
    description = incident.get("description") or ""
    incident_date = incident.get("date")
    amount = incident.get("estimated_amount_eur", raw.get("estimated_amount_eur"))

    if not incident_date or parse_date(incident_date) is None:
        issues.append(PipelineIssue(state=ErrorState.INVALID_INPUT, step="intake",
                                    message="Date du sinistre absente ou illisible.",
                                    source_ref="#/incident/date"))
    if not description.strip():
        issues.append(PipelineIssue(state=ErrorState.INVALID_INPUT, step="intake",
                                    message="Description de l'incident absente (exigee par C-03).",
                                    source_ref="#/incident/description"))
    if amount is not None and (not isinstance(amount, (int, float)) or amount < 0):
        issues.append(PipelineIssue(state=ErrorState.INVALID_INPUT, step="intake",
                                    message=f"Montant estime invalide : {amount!r}.",
                                    source_ref="#/estimated_amount_eur"))
        amount = None

    # type d'incident : declare ou deduit de la description
    itype = incident.get("type")
    inferred = False
    if not itype:
        itype = infer_incident_type(description)
        inferred = itype is not None

    # police : incluse dans le dossier ou retrouvee par identifiant
    policy: Policy | None = None
    policy_raw = raw.get("policy")
    policy_id = raw.get("policy_id") or (policy_raw or {}).get("policy_id")
    if isinstance(policy_raw, dict):
        cov = policy_raw.get("coverage", [])
        cov = [cov] if isinstance(cov, str) else cov
        policy = Policy(
            policy_id=policy_raw.get("policy_id", "inconnue"),
            product=policy_raw.get("product"),
            effective_from=policy_raw.get("effective_from"),
            effective_to=policy_raw.get("effective_to"),
            coverage=[normalize_coverage(c) for c in cov],
            deductible_eur=float(policy_raw.get("deductible_eur", 0) or 0),
        )
    elif policy_id and policy_id in policies:
        policy = policies[policy_id]
    if policy is None:
        issues.append(PipelineIssue(state=ErrorState.INVALID_INPUT, step="intake",
                                    message=f"Police introuvable ({policy_id or 'aucun identifiant'})."))

    # pieces jointes
    attachments: list[Attachment] = []
    for item in raw.get("attachments", []) or []:
        rel = item.get("path") if isinstance(item, dict) else item
        declared = item.get("type") if isinstance(item, dict) else None
        view = (item.get("view") or item.get("vue")) if isinstance(item, dict) else None
        if not rel:
            continue
        p = (base_dir / rel).resolve()
        kind = _classify(p, declared)
        exists = p.is_file()
        if not exists:
            issues.append(PipelineIssue(state=ErrorState.INVALID_INPUT, step="intake",
                                        message=f"Piece jointe introuvable : {rel}", source_ref=rel))
        elif kind == "unknown":
            issues.append(PipelineIssue(state=ErrorState.INVALID_INPUT, step="intake",
                                        message=f"Type de fichier non supporte : {rel}", source_ref=rel))
        elif p.stat().st_size > MAX_FILE_BYTES:
            issues.append(PipelineIssue(state=ErrorState.INVALID_INPUT, step="intake",
                                        message=f"Fichier trop volumineux : {rel}", source_ref=rel))
            exists = False
        attachments.append(Attachment(kind=kind, path=str(p), declared_type=declared, exists=exists,
                                      view=str(view) if view else None))

    if not attachments:
        issues.append(PipelineIssue(state=ErrorState.INVALID_INPUT, step="intake",
                                    message="Aucune piece jointe fournie."))

    claim = Claim(
        claim_id=claim_id,
        domain=raw.get("domain", "auto"),
        declared_at=raw.get("declared_at"),
        incident_date=incident_date,
        incident_type=itype,
        incident_type_inferred=inferred,
        description=description,
        location=incident.get("location"),
        estimated_amount_eur=float(amount) if amount is not None else None,
        policy_id=policy_id,
        policy=policy,
        attachments=attachments,
        source_path=source_path,
    )
    return claim, issues


def load_claim_file(path: str | Path, policies: dict[str, Policy] | None = None,
                    claim_id: str | None = None) -> tuple[Claim, list[PipelineIssue]]:
    """Charge un fichier de dossier (objet unique ou liste ; claim_id choisit l'element)."""
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise IntakeError([PipelineIssue(state=ErrorState.INVALID_INPUT, step="intake",
                                         message=f"Dossier illisible : {exc}")]) from exc
    if isinstance(raw, list):
        if claim_id is None:
            raise IntakeError([PipelineIssue(state=ErrorState.INVALID_INPUT, step="intake",
                                             message="Fichier multi-dossiers : claim_id requis.")])
        raw = next((r for r in raw if r.get("claim_id") == claim_id), None)
        if raw is None:
            raise IntakeError([PipelineIssue(state=ErrorState.INVALID_INPUT, step="intake",
                                             message=f"Dossier {claim_id} absent du fichier.")])
    return normalize_claim(raw, path.parent, path.name, policies)
