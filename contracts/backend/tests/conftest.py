"""Fixtures pytest VeriClaim : pipeline direct, base de test, cas prêts."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.config import settings  # noqa: E402

SAMPLE_DIR = REPO_ROOT / "data" / "sample-claim"
SYNTHETIC_DIR = REPO_ROOT / "data" / "synthetic-dataset"
EVAL_DIR = REPO_ROOT / "data" / "evaluation"


@pytest.fixture(scope="session")
def fraud_model_loaded():
    """Le modèle de fraude doit être présent pour l'évaluation complète."""
    from app.ml.fraud_model import load_fraud_model

    bundle = load_fraud_model()
    if bundle is None:
        pytest.skip("Artefact fraud_model.joblib absent (lancer backend/ml/train_fraud_model.py)")
    return bundle


def load_case(claim_file: Path) -> dict:
    return json.loads(claim_file.read_text("utf-8"))


def attachments_of(case: dict, base_dir: Path) -> list[tuple[str, Path]]:
    """Résout les attachments d'un cas en (doc_id, path)."""
    out: list[tuple[str, Path]] = []
    for idx, att in enumerate(case.get("attachments", []), start=1):
        rel = att["path"] if isinstance(att, dict) else str(att)
        p = (base_dir / rel).resolve()
        if not p.exists():
            p = (REPO_ROOT / rel).resolve()
        out.append((f"attachment-{idx:02d}", p))
    return out


@pytest.fixture(scope="session")
def official_cases() -> dict[str, dict]:
    claims = json.loads((SYNTHETIC_DIR / "claims.json").read_text("utf-8"))
    out = {}
    for c in claims:
        c["_base"] = SYNTHETIC_DIR
        out[c["claim_id"]] = c
    return out


@pytest.fixture()
def tmp_policy_form():
    """Construit un formulaire de test avec police interne."""
    def _build(**overrides):
        form = {
            "claim_id": "CLM-TEST-001",
            "incident": {
                "date": "2026-11-17",
                "type": "collision",
                "description": "Choc lateral gauche lors d'une manoeuvre de stationnement.",
                "estimated_amount_eur": 1850,
            },
            "policy": {
                "policy_id": "POL-TEST-001",
                "coverage": "collision_damage",
                "deductible_eur": 300,
                "effective_from": "2026-01-01",
                "effective_to": "2026-12-31",
            },
            "declared_at": "2026-11-18T09:30:00Z",
        }
        form.update(overrides)
        return form
    return _build


@pytest.fixture()
def estimate_file(tmp_path):
    """Devis de réparation de test (1850 EUR, 2026-11-18)."""
    p = tmp_path / "repair-estimate.txt"
    p.write_text(
        "DOCUMENT SYNTHETIQUE - DEVIS DE REPARATION\n"
        "Reference: DEV-T1\n"
        "Vehicule: modele fictif VC-T1\n"
        "Zone: aile avant gauche et portiere avant gauche\n"
        "Montant total TTC: 1850 EUR\n"
        "Date du devis: 2026-11-18\n",
        encoding="utf-8",
    )
    return p


@pytest.fixture()
def damaged_image(tmp_path):
    """Copie de l'illustration de dommage officielle (marqueur rouge)."""
    p = tmp_path / "damage-left-side.svg"
    p.write_bytes((SAMPLE_DIR / "damage-left-side.svg").read_bytes())
    return p


@pytest.fixture()
def clear_image(tmp_path):
    """Illustration officielle sans dommage."""
    p = tmp_path / "damage-rear-view.svg"
    p.write_bytes((SAMPLE_DIR / "damage-rear-view.svg").read_bytes())
    return p


@pytest.fixture()
def run_pipeline():
    """Exécute run_claim sur (form, [(doc_id, path)...])."""
    from app.pipeline.context import DocumentInfo
    from app.pipeline.orchestrator import run_claim

    def _run(form: dict, attachments: list[tuple[str, Path]]):
        docs = []
        for doc_id, path in attachments:
            suffix = path.suffix.lower().lstrip(".")
            doc_type = {"svg": "image", "png": "image", "jpg": "image",
                        "jpeg": "image"}.get(suffix, "txt" if suffix in ("txt", "md") else "pdf")
            docs.append(DocumentInfo(
                doc_id=doc_id, filename=path.name, path=path,
                doc_type=doc_type, size_bytes=path.stat().st_size if path.exists() else 0,
                status="ok" if path.exists() else "unreadable",
            ))
        # policy_block (cas étendus) → bloc policy du formulaire, comme le
        # harness d'évaluation officiel.
        form = dict(form)
        policy_block = form.pop("policy_block", None)
        if policy_block:
            form["policy"] = policy_block
        return run_claim(form["claim_id"], form, "claim.json", docs)

    return _run
