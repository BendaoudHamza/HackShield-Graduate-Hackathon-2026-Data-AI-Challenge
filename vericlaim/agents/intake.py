"""Tache 1 - Reception et validation du dossier (F1, F7).

Verifie, sans jamais lever d'exception :
  - la structure du dossier (champs obligatoires, types) via le schema Pydantic ;
  - l'existence de la police et la lisibilite des dates ;
  - chaque piece jointe : presente ? format supporte ? quelle modalite ?

Statuts :
  - "ok"            : dossier complet ;
  - "incomplete"    : dossier exploitable mais une piece jointe manque ou est
                      d'un format non supporte -> la suite tourne, l'arbitre
                      enverra en revue humaine (clause C-03) ;
  - "invalid_input" : dossier inexploitable (champ manquant, police inconnue,
                      date illisible) -> aucune decision automatique possible.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from pydantic import ValidationError

from vericlaim.adapters import normalize_claim
from vericlaim.schemas import Claim, ErrorState, Policy
from vericlaim.utils import parse_date

IMAGE_EXT = {".svg", ".jpg", ".jpeg", ".png", ".bmp", ".webp"}
DOCUMENT_EXT = {".txt", ".pdf"}


@dataclass
class Attachment:
    ref: str              # chemin tel qu'ecrit dans le dossier
    path: Path            # chemin resolu sur le disque
    modality: str         # "image" | "document" | "unsupported"
    exists: bool


@dataclass
class IntakeResult:
    status: str
    claim: Claim | None = None
    policy: Policy | None = None
    attachments: list[Attachment] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    errors: list[ErrorState] = field(default_factory=list)

    @property
    def usable(self) -> bool:
        return self.status != ErrorState.INVALID_INPUT.value


def _classify(path: Path) -> str:
    ext = path.suffix.lower()
    return "image" if ext in IMAGE_EXT else "document" if ext in DOCUMENT_EXT else "unsupported"


def validate_claim(raw_claim: dict, policies: list[dict], base_dir: Path,
                   today: date | None = None) -> IntakeResult:
    issues: list[str] = []
    raw_claim, extra_policies = normalize_claim(raw_claim)   # format data/sample-claim -> format natif
    policies = list(policies) + extra_policies

    # 1) Structure du dossier
    try:
        claim = Claim(**raw_claim)
    except (ValidationError, TypeError) as e:
        msgs = [f"{'/'.join(map(str, err['loc']))} : {err['msg']}" for err in getattr(e, "errors", lambda: [])()] \
            or [str(e)]
        return IntakeResult(ErrorState.INVALID_INPUT.value, issues=["dossier invalide : " + m for m in msgs],
                            errors=[ErrorState.INVALID_INPUT])

    # 2) Dates lisibles et coherentes
    incident = parse_date(claim.incident.date)
    if incident is None:
        return IntakeResult(ErrorState.INVALID_INPUT.value, claim=claim,
                            issues=[f"date du sinistre illisible : {claim.incident.date!r}"],
                            errors=[ErrorState.INVALID_INPUT])
    if today and incident > today:
        issues.append(f"date du sinistre dans le futur : {incident}")

    # 3) Police connue
    match = [p for p in policies if p.get("policy_id") == claim.policy_id]
    if not match:
        return IntakeResult(ErrorState.INVALID_INPUT.value, claim=claim,
                            issues=[f"police inconnue : {claim.policy_id}"], errors=[ErrorState.INVALID_INPUT])
    try:
        policy = Policy(**match[0])
    except ValidationError as e:
        return IntakeResult(ErrorState.INVALID_INPUT.value, claim=claim,
                            issues=[f"police invalide : {e.errors()[0]['msg']}"], errors=[ErrorState.INVALID_INPUT])
    dates_given = policy.effective_from is not None or policy.effective_to is not None
    if dates_given and (parse_date(policy.effective_from) is None or parse_date(policy.effective_to) is None):
        return IntakeResult(ErrorState.INVALID_INPUT.value, claim=claim, policy=policy,
                            issues=["dates de la police illisibles"], errors=[ErrorState.INVALID_INPUT])

    # 4) Pieces jointes
    attachments = []
    for ref in claim.attachments:
        path = (base_dir / ref).resolve()
        att = Attachment(ref=ref, path=path, modality=_classify(path), exists=path.is_file())
        attachments.append(att)
        if not att.exists:
            issues.append(f"piece jointe absente : {ref}")
        elif att.modality == "unsupported":
            issues.append(f"format de piece non supporte : {ref}")
    if not attachments:
        issues.append("aucune piece jointe fournie")

    incomplete = any(not a.exists or a.modality == "unsupported" for a in attachments) or not attachments
    status = "incomplete" if incomplete else "ok"
    return IntakeResult(status, claim, policy, attachments, issues,
                        [ErrorState.INVALID_INPUT] if incomplete else [])
