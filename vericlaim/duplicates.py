"""Reused-photo detection across dossiers (classic fraud pattern: the same damage photo sent
in two claims, sometimes resized or re-compressed).

Each stored photo keeps its sha256 (exact copy) and a 64-bit difference hash (dHash, robust to
resizing / JPEG re-compression / small brightness changes). A new web dossier is compared with
the photos of every OTHER web dossier in the case database. A match becomes a cited image
evidence and a high-severity contradiction `photo_reused` -> fraud review (a human decides:
a reused photo is a signal, not proof).
If the other dossier has the SAME policy and the SAME incident date, it is a re-submission of the
same accident: recorded as information (`ev-image-resubmitted-k`, possible duplicate file), not as
a fraud signal.

Synthetic demo / evaluation dossiers are never compared (they share pictures on purpose).
Disable with VERICLAIM_DUPLICATE_CHECK=off.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

from .evidence_store import Evidence, EvidenceStore

# dHash distance threshold. The same photo resized or re-saved as JPEG usually stays within a
# few bits; unrelated photos land around half of the 64 bits apart. 6/64 keeps us far from
# false matches while still catching a re-compressed copy.
MAX_HAMMING = 6  # out of 64 bits


def dhash(path: Path | str, size: int = 8) -> str | None:
    # Difference hash: shrink to 9x8 grey pixels and keep one bit per "is this pixel brighter
    # than its right neighbour". Only the gradient structure survives, so resizing, JPEG
    # quality and global brightness barely change it. exif_transpose first, otherwise a phone
    # photo and the same photo rotated by a viewer would hash differently.
    try:
        from PIL import Image, ImageOps
        with Image.open(path) as im:
            g = ImageOps.exif_transpose(im).convert("L").resize((size + 1, size), Image.LANCZOS)
            px = list(g.getdata())
    except Exception:  # noqa: BLE001 - not a raster image (svg...) or unreadable
        return None
    bits = 0
    for r in range(size):
        for c in range(size):
            bits = (bits << 1) | (px[r * (size + 1) + c] > px[r * (size + 1) + c + 1])
    return f"{bits:016x}"


def hamming(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def fingerprint(path: Path) -> tuple[str, str | None]:
    return hashlib.sha256(path.read_bytes()).hexdigest(), dhash(path)


def enabled() -> bool:
    return os.environ.get("VERICLAIM_DUPLICATE_CHECK", "on").lower() != "off"


def check(claim: dict[str, Any], base_dir: Path, store: EvidenceStore, cases) -> list[dict[str, Any]]:
    """Adds `ev-image-reused-k` evidences; returns the matches (for the UI / PDF)."""
    if cases is None or not enabled() or claim.get("reported_by") != "web":
        return []
    # Only web uploads are compared: the kit and synthetic dossiers reuse the same pictures by
    # design and would all flag each other.
    known = cases.image_fingerprints(exclude_claim=claim["claim_id"])
    if not known:
        return []
    matches, k = [], 0
    for a in claim.get("attachments") or []:
        if not isinstance(a, dict) or a.get("type") != "image":
            continue
        p = Path(a["path"]) if Path(a["path"]).is_absolute() else Path(base_dir) / a["path"]
        if not p.is_file():
            continue
        sha, dh = fingerprint(p)
        inc = (claim.get("incident") or {}).get("date")
        hits = 0
        for other in known:
            if hits >= 3:  # three earlier dossiers are enough for the reviewer; avoid flooding the store
                break
            exact = other["sha256"] == sha
            dist = hamming(dh, other["phash"]) if dh and other.get("phash") else None
            if exact or (dist is not None and dist <= MAX_HAMMING):
                k += 1
                hits += 1
                # Same policy + same accident date = the customer re-sent the same claim (common
                # after an upload error). That is a duplicate to merge, not fraud.
                same = other.get("policy_id") == claim.get("policy_id") and other.get("incident_date") == inc
                how = "copie exacte (sha256 identique)" if exact else f"quasi identique (dHash, {dist}/64 bits differents)"
                m = {"file": p.name, "view": a.get("view"), "other_claim": other["claim_id"],
                     "other_file": other["filename"], "exact": exact, "hamming": 0 if exact else dist,
                     "same_accident": same}
                matches.append(m)
                if same:
                    store.add(Evidence(f"ev-image-resubmitted-{k}", "image",
                                       f"La photo {p.name} figure deja dans le dossier {other['claim_id']} (meme police, "
                                       f"meme date de sinistre) : redepot probable du meme sinistre, a verifier (doublon).",
                                       0.9, p.name, {"resubmitted_from_claim": other["claim_id"], "exact_copy": exact,
                                                     "informational": True}, "sha256+dhash"))
                else:
                    store.add(Evidence(f"ev-image-reused-{k}", "image",
                                       f"La photo {p.name} a deja ete deposee dans le dossier {other['claim_id']} "
                                       f"({other['filename']}, autre police ou autre date de sinistre) : {how}.",
                                       0.95 if exact else 0.8, p.name,
                                       {"reused_from_claim": other["claim_id"], "other_file": other["filename"],
                                        "exact_copy": exact, "hamming_bits": m["hamming"]}, "sha256+dhash"))
    return matches
