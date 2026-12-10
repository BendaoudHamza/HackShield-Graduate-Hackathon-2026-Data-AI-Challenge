"""Degraded-input scenarios (the jury's 'test perturbe'): each returns a modified claim
whose attachments live in a temporary directory, so the originals are never touched."""
from __future__ import annotations

import copy
import shutil
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

PERTURBATIONS = {
    "missing_doc": "Suppression du devis de reparation",
    "date_after_estimate": "Date du sinistre deplacee apres la date du devis",
    "date_outside_policy": "Date du sinistre deplacee hors de la periode de validite",
    "unreadable_pdf": "Devis remplace par un PDF corrompu",
    "blurry_image": "Photo remplacee par une image floue",
    "unrelated_doc": "Devis remplace par un ticket de restaurant",
}


def blurry_photo(path: Path) -> Path:
    rng = np.random.default_rng(0)
    arr = (rng.random((480, 640, 3)) * 255).astype("uint8")
    Image.fromarray(arr).filter(ImageFilter.GaussianBlur(25)).save(path, "JPEG")
    return path


def apply(claim: dict, base_dir: Path, kind: str, work: Path) -> tuple[dict, Path]:
    if kind not in PERTURBATIONS:
        raise ValueError(f"unknown perturbation {kind}")
    work.mkdir(parents=True, exist_ok=True)
    c = copy.deepcopy(claim)
    c["claim_id"] = f"{claim['claim_id']}-{kind.upper().replace('_', '-')}"
    atts = []
    for a in c.get("attachments", []):
        src = (base_dir / (a if isinstance(a, str) else a["path"])).resolve()
        dst = work / src.name
        if src.exists():
            shutil.copy(src, dst)
        atts.append({"path": str(dst), "type": "document" if src.suffix in (".txt", ".pdf") else "image"})
    c["attachments"] = atts
    docs = [a for a in atts if a["type"] == "document"]
    imgs = [a for a in atts if a["type"] == "image"]
    if kind == "missing_doc":
        c["attachments"] = imgs
    elif kind == "date_after_estimate":
        c["incident"]["date"] = "2026-11-30"
    elif kind == "date_outside_policy":
        c["incident"]["date"] = "2027-02-10"
    elif kind == "unreadable_pdf":
        bad = work / "repair-estimate.pdf"
        bad.write_bytes(b"%PDF-1.4\n" + bytes(np.random.default_rng(1).integers(0, 256, 2048, dtype=np.uint8)))
        c["attachments"] = imgs + [{"path": str(bad), "type": "document"}]
    elif kind == "blurry_image":
        p = blurry_photo(work / "photo-left-blurry.jpg")
        c["attachments"] = docs + [{"path": str(p), "type": "image", "view": "left"}]
    elif kind == "unrelated_doc":
        r = work / "restaurant-receipt.txt"
        r.write_text("RESTAURANT LE JARDIN\nTable 4 - Serveur : Karim\n2x Tajine poulet 140.00\n"
                     "1x Jus d'orange 25.00\nTOTAL TTC 165.00 MAD\nMerci de votre visite", "utf-8")
        c["attachments"] = imgs + [{"path": str(r), "type": "document"}]
    return c, work
