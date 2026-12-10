"""Step 1 - validate the incoming claim file before any analysis."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".svg"}
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".ogg", ".webm", ".flac"}
DOC_EXT = {".pdf", ".txt", ".md", ".jpg", ".jpeg", ".png"}
MAX_BYTES = 15 * 1024 * 1024
MAGIC = {".pdf": [b"%PDF"], ".png": [b"\x89PNG"], ".jpg": [b"\xff\xd8"], ".jpeg": [b"\xff\xd8"], ".wav": [b"RIFF"],
         ".ogg": [b"OggS"], ".flac": [b"fLaC"]}
# document roles understood by the verification engine
DOC_ROLES = {"repair_estimate", "constat", "contract", "registration", "identity", "other"}
# incident types that need photo + repair estimate evidence
DAMAGE_TYPES = {"collision", "glass", "vandalism"}


@dataclass
class Attachment:
    path: Path
    kind: str  # "image" | "document" | "audio" | "audio_transcript"
    view: str | None = None  # for images: front/rear/left/right/top
    role: str | None = None  # for documents: "repair_estimate"
    issues: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.issues


@dataclass
class IngestReport:
    claim_id: str
    status: str  # ok | invalid_input
    errors: list[str]
    attachments: list[Attachment]
    missing: list[str]  # required evidence kinds that are absent

    def to_dict(self) -> dict[str, Any]:
        return {"claim_id": self.claim_id, "status": self.status, "errors": self.errors, "missing": self.missing,
                "attachments": [{"file": a.path.name, "kind": a.kind, "view": a.view, "role": a.role,
                                 "issues": a.issues} for a in self.attachments]}


def looks_like_document_scan(path: Path) -> bool:
    """Untyped raster attachment: a scanned page is mostly bright, low-saturation pixels;
    a vehicle photo is not. Used only when the claim does not say what the file is."""
    try:
        from PIL import Image

        import numpy as np
        hsv = np.asarray(Image.open(path).convert("RGB").resize((256, 256)).convert("HSV"), dtype=np.int32)
    except Exception:
        return False
    paper = (hsv[..., 1] < 25) & (hsv[..., 2] > 200)
    return float(paper.mean()) >= 0.60


def _classify_attachment(item: Any, base: Path) -> Attachment:
    if isinstance(item, dict):
        p = Path(item.get("path", ""))
        kind = item.get("type")
        view, role = item.get("view"), item.get("role")
    else:
        p, kind, view, role = Path(item), None, None, None
    path = p if p.is_absolute() else (base / p).resolve()
    ext = path.suffix.lower()
    if kind in ("audio", "audio_transcript") or (kind is None and ext in AUDIO_EXT):
        kind = "audio_transcript" if kind == "audio_transcript" or ext in {".txt", ".md"} else "audio"
    elif role in DOC_ROLES and kind != "image":
        kind = "document"
    if kind in ("audio", "audio_transcript"):
        pass
    elif kind in ("pdf", "document", "estimate") or (kind is None and ext in {".pdf", ".txt", ".md"}):
        kind = "document"
        role = role or "repair_estimate"
    elif kind is None and ext in {".jpg", ".jpeg", ".png"} and path.exists() and looks_like_document_scan(path):
        kind, role = "document", role or "repair_estimate"
    elif kind is None or kind == "image":
        kind = "image"
    att = Attachment(path=path, kind=kind, view=view, role=role)
    allowed = {"image": IMAGE_EXT, "audio": AUDIO_EXT, "audio_transcript": {".txt", ".md"}}.get(kind, DOC_EXT)
    if ext not in allowed:
        att.issues.append(f"type de fichier non supporte ({ext})")
    if not path.exists():
        att.issues.append("fichier introuvable")
        return att
    size = path.stat().st_size
    if size == 0:
        att.issues.append("fichier vide")
    elif size > MAX_BYTES:
        att.issues.append("fichier trop volumineux (>15 Mo)")
    elif ext in MAGIC:
        head = path.read_bytes()[:8]
        if not any(head.startswith(m) for m in MAGIC[ext]):
            att.issues.append("contenu ne correspondant pas a l'extension (fichier corrompu ?)")
    return att


def validate_claim(claim: dict[str, Any], base_dir: str | Path) -> IngestReport:
    errors: list[str] = []
    cid = str(claim.get("claim_id") or "").strip()
    if not cid:
        errors.append("claim_id manquant")
    if not claim.get("policy_id"):
        errors.append("policy_id manquant")
    inc = claim.get("incident") or {}
    try:
        date.fromisoformat(str(inc.get("date")))
    except ValueError:
        errors.append(f"date d'incident invalide : {inc.get('date')!r} (format AAAA-MM-JJ attendu)")
    if not inc.get("type"):
        errors.append("type d'incident manquant")
    if not str(inc.get("description") or "").strip():
        errors.append("description de l'incident manquante")
    amt = claim.get("estimated_amount_eur")
    if not isinstance(amt, (int, float)) or amt <= 0:
        errors.append("montant declare (estimated_amount_eur) manquant ou invalide")

    atts = [_classify_attachment(a, Path(base_dir)) for a in claim.get("attachments", [])]
    missing = []
    if inc.get("type") in DAMAGE_TYPES:
        # "missing" = not provided at all. Provided-but-broken files are reported
        # later as extraction_failed / low_quality findings, not as missing.
        if not any(a.kind == "image" and a.path.exists() for a in atts):
            missing.append("damage_photo")
        if not any(a.kind == "document" and a.role == "repair_estimate" and a.path.exists() for a in atts):
            missing.append("repair_estimate")
    status = "invalid_input" if errors else "ok"
    return IngestReport(claim_id=cid or "UNKNOWN", status=status, errors=errors, attachments=atts, missing=missing)
