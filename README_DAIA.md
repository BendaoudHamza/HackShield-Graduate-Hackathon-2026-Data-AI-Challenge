# VeriClaim - Team DAIA (HackShield 2026)

## Installation
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    |  Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
```
## Lancer
```bash
python -m pytest -q                      # 48 passed attendus (les 5 tests UI sont ignores si streamlit est absent)
PYTHONPATH=src python -m vericlaim.cli   # traite les 4 cas -> results/
```
(Windows PowerShell : `$env:PYTHONPATH="src"; python -m vericlaim.cli`)

## Evaluation
```bash
python eval/run_eval.py --split official   # les 4 cas des organisateurs
python eval/run_eval.py --split dev        # jeu de reglage (51 dossiers generes)
python eval/run_eval.py --split test       # jeu de test : a lancer pour les chiffres FINAUX uniquement
python eval/generate_claims.py --split dev --seed 11 --per-scenario 3   # regenerer (deterministe)
```
Sorties : `results/eval/<split>.json|.md|-curves.png`. Regle : on regle sur `dev`, on rapporte sur `test`.

## Demo (interface)
```bash
pip install -r requirements-ui.txt
streamlit run app/streamlit_app.py --browser.gatherUsageStats false
```
Barre laterale : choix du dossier + perturbations (retirer les pieces, changer date/montant) pour montrer la robustesse en direct.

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
| `src/vericlaim/letter.py` | AI | projet de lettre (jamais d'accusation, note interne separee) |
| `app/streamlit_app.py` | AI | interface de demo |
| `src/vericlaim/pipeline.py` | AI | orchestrateur deterministe, etats d'erreur (invalid_input, low_quality, extraction_failed, citation_invalid), garde anti-injection de prompt |
| `src/vericlaim/fraud/` | **Data (Bilal)** | `score_fraud(store) -> FraudResult` (interface figee) |
| `eval/`, `data/generated/` | **Data (Bilal)** | generateur de dossiers etiquetes (17 scenarios, easy/hard), run_eval.py (metriques, matrice de confusion, cout) |

## Vision sur de vraies photos (VehiDE) et fraude v2

Le coeur du pipeline fonctionne sans photo reelle. Le module `src/vericlaim/vision/` ajoute une estimation de gravite
a partir d'une photo (jeu VehiDE, Kaggle, Apache-2.0, 13 945 photos annotees ; non commite, voir `data/vehide/README.md`).

```powershell
pip install -r requirements-ui.txt
python -m vericlaim.vision.train --inspect                   # verifie le jeu de donnees
python -m vericlaim.vision.train --n-train 3000 --n-val 1000 # entraine models/vision.json + results/vision/vehide_metrics.json
python eval/vehide_claims.py --n-each 20                     # dossiers construits sur de vraies photos de validation
python eval/run_eval.py --split vehide --compare             # erreurs par etape : vision parfaite / modele / aucune
python -m vericlaim.vision.train --synthetic                 # test de fumee sans donnees (mini-jeu procedural, pas reel)
```

Nouveaux signaux de fraude : `AMOUNT_VS_SEVERITY` (montant incoherent avec la gravite vue sur la photo, plafonds par
gravite = hypothese reglee sur dev), `PHOTO_REUSE` (meme photo sur deux dossiers, empreinte dHash), `DATE_YEAR_TYPO`
(devis date un an avant le sinistre : probable faute de frappe, revue humaine et non fraude). L'interface accepte le depot
d'une photo (barre laterale).

L'entrainement a besoin de scikit-learn ; l'utilisation du modele (`models/vision.json`, poids en JSON) n'a besoin que de
numpy et Pillow. Sur un poste ou scikit-learn est bloque (strategie de controle d'application Windows), on entraine
ailleurs (autre PC, Google Colab) puis on recopie `models/vision.json` et `results/`.
