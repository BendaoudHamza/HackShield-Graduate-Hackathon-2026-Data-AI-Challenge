"""Amorçage : utilisateurs de démonstration et dossiers officiels.

Charge les 4 cas synthétiques du dépôt + le dossier de démonstration et
exécute le pipeline sur chacun — le système est démontrable immédiatement
après `python -m app.seed` (aucune donnée réelle, conformité DATASETS.md).
"""
from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal, init_db
from app.models_db import Claim, User
from app.security import hash_password
from app.services import (audit, create_claim, load_demo_claim_payload,
                          process_claim)

DEMO_USERS = [
    {"username": "admin", "password": "admin-vericlaim", "role": "admin",
     "display_name": "Administrateur (démo)"},
    {"username": "ajusteur", "password": "ajusteur-vericlaim", "role": "adjuster",
     "display_name": "Ajusteur sinistres (démo)"},
]


def seed_users(db: Session) -> None:
    for u in DEMO_USERS:
        if not db.query(User).filter(User.username == u["username"]).first():
            db.add(User(
                username=u["username"],
                password_hash=hash_password(u["password"]),
                role=u["role"],
                display_name=u["display_name"],
            ))
    db.commit()


def seed_claims(db: Session) -> list[str]:
    """Charge les cas officiels du dépôt et exécute le pipeline."""
    processed: list[str] = []
    synthetic_dir = settings.vehide_dir.parent / "synthetic-dataset"
    claims_file = synthetic_dir / "claims.json"

    cases: list[tuple[dict, list[tuple[str, str, bytes]], str]] = []

    # 1. Cas synthétiques officiels
    if claims_file.exists():
        claims = json.loads(claims_file.read_text(encoding="utf-8"))
        for c in claims:
            attachments: list[tuple[str, str, bytes]] = []
            for idx, rel in enumerate(c.get("attachments", []), start=1):
                p = (synthetic_dir / rel).resolve()
                if p.exists():
                    attachments.append((f"attachment-{idx:02d}", p.name, p.read_bytes()))
            cases.append((c, attachments, str(claims_file)))

    # 2. Dossier de démonstration officiel
    demo_dir = settings.vehide_dir.parent / "sample-claim"
    if demo_dir.exists():
        form, att = load_demo_claim_payload(demo_dir)
        if not any(c[0].get("claim_id") == form.get("claim_id") for c in cases):
            cases.append((form, att, str(demo_dir / "claim.json")))

    for form, attachments, source in cases:
        claim_id = str(form.get("claim_id"))
        if db.query(Claim).filter(Claim.claim_id == claim_id).first():
            processed.append(claim_id)
            continue
        form_dir = settings.upload_dir / claim_id
        form_dir.mkdir(parents=True, exist_ok=True)
        form_path = form_dir / "claim.json"
        form_path.write_bytes(json.dumps(form, ensure_ascii=False, indent=2).encode("utf-8"))
        claim = create_claim(db, claim_id, form, "claim.json", form_path, attachments)
        try:
            process_claim(db, claim, actor="seed")
            processed.append(claim_id)
        except Exception as exc:  # un cas en échec reste observable
            audit(db, claim.id, "seed_case_failed", level="error", error=str(exc))
            db.commit()
    return processed


def main() -> list[str]:
    init_db()
    db = SessionLocal()
    try:
        seed_users(db)
        processed = seed_claims(db)
        print(f"Seed terminé : {len(processed)} dossiers traités -> {processed}")
        return processed
    finally:
        db.close()


if __name__ == "__main__":
    main()
