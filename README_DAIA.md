# VeriClaim - Team DAIA (HackShield 2026)

## Installation
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    |  Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
```
## Lancer
```bash
python -m pytest -q                      # 25 passed attendus
PYTHONPATH=src python -m vericlaim.cli   # traite les 4 cas -> results/
```
(Windows PowerShell : `$env:PYTHONPATH="src"; python -m vericlaim.cli`)

## Organisation du code
| Dossier | Proprietaire | Role |
|---|---|---|
| `src/vericlaim/schemas.py` | AI | contrats Pydantic (EvidenceStore, Decision) |
| `src/vericlaim/extractors/` | AI | formulaire, image SVG, devis |
| `src/vericlaim/consistency.py` | AI | contradictions inter-pieces (codes) |
| `src/vericlaim/retrieval.py` | AI | RAG contrat : chunks par clause + BM25, seules les clauses retrouvees sont citables |
| `src/vericlaim/matrix.py` | AI | matrice de contradictions cross-modales (OK / CONFLICT / UNKNOWN) |
| `src/vericlaim/arbiter.py` | AI | arbitre aveugle (EvidenceStore seul) |
| `src/vericlaim/validators.py` | AI | rejet des citations inexistantes ou qui ne soutiennent pas la conclusion |
| `src/vericlaim/pipeline.py` | AI | orchestrateur deterministe + etats d'erreur |
| `src/vericlaim/fraud/` | **Data (Bilal)** | `score_fraud(store) -> FraudResult` (interface figee) |
| `eval/`, `data/generated/` | **Data (Bilal)** | evaluation, dossiers synthetiques, perturbations |
