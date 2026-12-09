"""Validation et normalisation d'un dossier de sinistre entrant.

Deux formats sont acceptes :
- data/synthetic-dataset/claims.json : la police est cherchee dans policies.json
  et les pieces jointes sont une liste de chemins relatifs a base_dir ;
- data/sample-claim/claim.json : la police est incluse dans le bloc "policy"
  et les pieces jointes sont des objets {type, path}.

La fonction validate_claim ne leve jamais d'exception : les problemes bloquants
vont dans `fatal` (prefixes "invalid_input: "), les autres dans `issues`.
"""

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Optional

# Extensions de pieces jointes prises en charge
IMAGE_EXTENSIONS = {".svg", ".png", ".jpg", ".jpeg", ".webp"}
DOCUMENT_EXTENSIONS = {".txt", ".pdf"}
SUPPORTED_EXTENSIONS = IMAGE_EXTENSIONS | DOCUMENT_EXTENSIONS

# Correspondance entre libelles de garantie en francais et codes internes
COVERAGE_LABELS = {
    "dommages collision": "collision_damage",
    "vol": "theft",
    "bris de glace": "glass",
    "responsabilite civile": "third_party_liability",
}

# Mots qui permettent d'inferer une collision quand le type est absent
COLLISION_KEYWORDS = ("choc", "collision", "impact")

FATAL_PREFIX = "invalid_input: "


@dataclass
class Attachment:
    """Piece jointe resolue sur le disque."""

    path: Path
    kind: str  # "image" ou "document"
    exists: bool
    supported: bool


@dataclass
class NormalizedClaim:
    """Dossier normalise, independant du format d'origine."""

    claim_id: Optional[str] = None
    policy: Optional[dict] = None
    incident_date: Optional[str] = None
    incident_type: Optional[str] = None
    description: str = ""
    declared_amount_eur: Optional[float] = None
    attachments: list[Attachment] = field(default_factory=list)
    raw: Any = None
    issues: list[str] = field(default_factory=list)
    fatal: list[str] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        """Le dossier est exploitable s'il n'a aucun probleme bloquant."""
        return not self.fatal


def _add_fatal(result: NormalizedClaim, message: str) -> None:
    result.fatal.append(FATAL_PREFIX + message)


def _normalize_coverage(coverage: Any) -> list[str]:
    """Transforme une garantie (texte ou liste) en liste de codes internes."""
    if isinstance(coverage, str):
        coverage = [coverage]
    if not isinstance(coverage, list):
        return []
    codes = []
    for item in coverage:
        if isinstance(item, str):
            texte = item.strip().lower()
            codes.append(COVERAGE_LABELS.get(texte, texte))
    return codes


def _find_policy(claim: dict, policies: Optional[list]) -> Optional[dict]:
    """Retourne la police du dossier : bloc inclus, sinon recherche par policy_id."""
    inline = claim.get("policy")
    if isinstance(inline, dict):
        policy = dict(inline)
        policy["coverage"] = _normalize_coverage(inline.get("coverage"))
        return policy

    policy_id = claim.get("policy_id")
    if not policy_id or not policies:
        return None
    for policy in policies:
        if isinstance(policy, dict) and policy.get("policy_id") == policy_id:
            policy = dict(policy)
            policy["coverage"] = _normalize_coverage(policy.get("coverage"))
            return policy
    return None


def _parse_date(value: Any) -> Optional[str]:
    """Retourne la date au format ISO (AAAA-MM-JJ), ou None si invalide."""
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value.strip()).isoformat()
    except ValueError:
        return None


def _parse_attachment(entry: Any, base_dir: Path, result: NormalizedClaim) -> None:
    """Resout une piece jointe et l'ajoute au dossier normalise."""
    # Format synthetique : simple chemin ; format exemple : objet {type, path}
    if isinstance(entry, dict):
        chemin = entry.get("path")
    else:
        chemin = entry
    if not isinstance(chemin, str) or not chemin.strip():
        result.issues.append(f"piece jointe illisible : {entry!r}")
        return

    try:
        path = (base_dir / chemin).resolve()
        exists = path.is_file()
    except (OSError, ValueError):
        path = Path(chemin)
        exists = False

    extension = path.suffix.lower()
    kind = "image" if extension in IMAGE_EXTENSIONS else "document"
    supported = extension in SUPPORTED_EXTENSIONS

    if not exists:
        result.issues.append(f"piece jointe introuvable : {chemin}")
    if not supported:
        result.issues.append(f"extension non supportee : {chemin}")

    result.attachments.append(
        Attachment(path=path, kind=kind, exists=exists, supported=supported)
    )


def _validate(claim: Any, base_dir: Path, policies: Optional[list], result: NormalizedClaim) -> None:
    """Remplit `result` ; peut lever une exception, interceptee par validate_claim."""
    if not isinstance(claim, dict):
        _add_fatal(result, "le dossier n'est pas un objet JSON")
        return

    # Identifiant du dossier
    claim_id = claim.get("claim_id")
    if isinstance(claim_id, str) and claim_id.strip():
        result.claim_id = claim_id.strip()
    else:
        _add_fatal(result, "claim_id manquant")

    # Bloc incident
    incident = claim.get("incident")
    if not isinstance(incident, dict):
        _add_fatal(result, "bloc incident manquant")
        incident = {}
    else:
        result.incident_date = _parse_date(incident.get("date"))
        if result.incident_date is None:
            _add_fatal(result, "date du sinistre absente ou invalide")

    # Description
    description = incident.get("description")
    if isinstance(description, str) and description.strip():
        result.description = description.strip()
    else:
        result.issues.append("description absente")

    # Type d'incident : fourni, sinon infere depuis la description
    incident_type = incident.get("type")
    if isinstance(incident_type, str) and incident_type.strip():
        result.incident_type = incident_type.strip()
    elif any(mot in result.description.lower() for mot in COLLISION_KEYWORDS):
        result.incident_type = "collision"
        result.issues.append("type d'incident infere")
    else:
        result.incident_type = "unknown"
        result.issues.append("type d'incident absent")

    # Police
    result.policy = _find_policy(claim, policies)
    if result.policy is None:
        _add_fatal(result, "police introuvable ou absente")

    # Montant declare : a la racine (format synthetique) ou dans l'incident (format exemple)
    montant = claim.get("estimated_amount_eur", incident.get("estimated_amount_eur"))
    if montant is None:
        result.issues.append("montant declare absent")
    elif isinstance(montant, bool) or not isinstance(montant, (int, float)):
        _add_fatal(result, "montant declare non numerique")
    elif montant < 0:
        _add_fatal(result, "montant declare negatif")
    else:
        result.declared_amount_eur = float(montant)

    # Pieces jointes
    attachments = claim.get("attachments")
    if not isinstance(attachments, list) or not attachments:
        result.issues.append("aucune piece jointe")
    else:
        for entry in attachments:
            _parse_attachment(entry, base_dir, result)


def validate_claim(claim: dict, base_dir: Path, policies: Optional[list] = None) -> NormalizedClaim:
    """Valide et normalise un dossier de sinistre, sans jamais lever d'exception."""
    result = NormalizedClaim(raw=claim)
    try:
        _validate(claim, Path(base_dir), policies, result)
    except Exception as erreur:  # filet de securite : l'erreur reste observable
        _add_fatal(result, f"erreur inattendue pendant la validation ({erreur})")
    return result
