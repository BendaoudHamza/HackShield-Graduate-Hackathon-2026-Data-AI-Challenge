"""API HTTP de VeriClaim (FastAPI).

Lancement : uvicorn api.main:app --reload
L'API ne prend aucune decision elle-meme : elle appelle l'orchestrateur
(vericlaim.pipeline.process_claim) et renvoie la decision et l'EvidenceStore.
"""

import json
import re
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from vericlaim.pipeline import process_claim
from vericlaim.validation import SUPPORTED_EXTENSIONS

ROOT = Path(__file__).resolve().parent.parent
SYN_DIR = ROOT / "data" / "synthetic-dataset"
METRICS_PATH = ROOT / "results" / "metrics.json"

# Taille maximale d'un fichier televerse
MAX_FILE_SIZE = 10 * 1024 * 1024

app = FastAPI(title="VeriClaim API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _claims() -> list[dict]:
    return _load_json(SYN_DIR / "claims.json")


def _policies() -> list[dict]:
    return _load_json(SYN_DIR / "policies.json")


def _response(claim: dict, base_dir: Path) -> dict:
    """Traite un dossier et renvoie la decision et l'EvidenceStore en JSON."""
    decision, store = process_claim(claim, base_dir, _policies())
    return {
        "decision": decision.model_dump(mode="json"),
        "evidence_store": store.model_dump(mode="json"),
    }


def _safe_name(nom: str, deja_pris: set[str]) -> str:
    """Nom de fichier nettoye : sans chemin, caracteres simples, sans doublon."""
    nom = Path(nom or "").name
    nom = re.sub(r"[^A-Za-z0-9._-]+", "_", nom).strip("._") or "fichier"
    base, extension = Path(nom).stem, Path(nom).suffix
    candidat, numero = nom, 1
    while candidat.lower() in deja_pris:
        numero += 1
        candidat = f"{base}_{numero}{extension}"
    deja_pris.add(candidat.lower())
    return candidat


def _to_amount(valeur: Optional[str]):
    """Convertit le montant saisi ; une valeur illisible est transmise telle quelle
    pour que la validation la signale (invalid_input)."""
    if valeur is None or not valeur.strip():
        return None
    try:
        return float(valeur.replace(",", "."))
    except ValueError:
        return valeur


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/cases")
def list_cases() -> list[dict]:
    cas = []
    for claim in _claims():
        incident = claim.get("incident") or {}
        cas.append({
            "claim_id": claim.get("claim_id"),
            "incident_type": incident.get("type"),
            "description": incident.get("description"),
            "estimated_amount_eur": claim.get("estimated_amount_eur"),
        })
    return cas


@app.post("/api/cases/{claim_id}/analyze")
def analyze_case(claim_id: str) -> dict:
    for claim in _claims():
        if claim.get("claim_id") == claim_id:
            return _response(claim, SYN_DIR)
    raise HTTPException(status_code=404, detail=f"Dossier inconnu : {claim_id}")


@app.post("/api/analyze")
async def analyze_upload(
    claim_id: Optional[str] = Form(None),
    policy_id: Optional[str] = Form(None),
    incident_date: Optional[str] = Form(None),
    incident_type: Optional[str] = Form(None),
    description: Optional[str] = Form(None),
    estimated_amount_eur: Optional[str] = Form(None),
    files: list[UploadFile] = File(default=[]),
) -> dict:
    with tempfile.TemporaryDirectory(prefix="vericlaim-") as dossier:
        base_dir = Path(dossier)
        noms: list[str] = []
        pris: set[str] = set()

        for fichier in files:
            nom = _safe_name(fichier.filename, pris)
            extension = Path(nom).suffix.lower()
            if extension not in SUPPORTED_EXTENSIONS:
                raise HTTPException(
                    status_code=400,
                    detail=f"Extension non autorisee : {fichier.filename} "
                           f"(autorisees : {', '.join(sorted(SUPPORTED_EXTENSIONS))})",
                )
            contenu = await fichier.read()
            if len(contenu) > MAX_FILE_SIZE:
                raise HTTPException(
                    status_code=400,
                    detail=f"Fichier trop volumineux : {fichier.filename} (limite 10 Mo)",
                )
            (base_dir / nom).write_bytes(contenu)
            noms.append(nom)

        # Dossier au format data/synthetic-dataset/claims.json
        claim = {
            "claim_id": claim_id,
            "policy_id": policy_id,
            "incident": {
                "date": incident_date,
                "type": incident_type,
                "description": description,
            },
            "estimated_amount_eur": _to_amount(estimated_amount_eur),
            "attachments": noms,
            "reported_by": "policyholder",
        }
        return _response(claim, base_dir)


@app.get("/api/metrics")
def metrics() -> dict:
    if not METRICS_PATH.is_file():
        raise HTTPException(
            status_code=404,
            detail="Metriques indisponibles : results/metrics.json est absent "
                   "(lancer d'abord le script d'evaluation).",
        )
    return _load_json(METRICS_PATH)
