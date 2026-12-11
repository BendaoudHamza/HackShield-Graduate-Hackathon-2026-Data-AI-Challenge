# VeriClaim - Team DAIA (HackShield 2026)

## Installation
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    |  Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
pip install torch torchvision                      # modele de vision (CPU suffit)
pip install fastapi "uvicorn[standard]" python-multipart   # interface web
pip install -r requirements-ui.txt                 # interface Streamlit (optionnelle)
```
**Torch est optionnel pour demarrer.** Les 4 cas officiels, les tests et l'evaluation sur les jeux generes tournent sans torch. Sans torch (ou si le systeme le bloque), l'application demarre quand meme : les photos reelles sont jugees inexploitables et le dossier part en revue humaine, avec un avertissement dans le terminal. Pour activer la vision (ResNet-18 sur CPU, environ 1 Go d'espace disque) : `pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu`.

Le poids du modele (`models/resnet18_finetuned.pt`, ~43 Mo) est dans le depot. Au premier lancement, torchvision peut telecharger les poids ImageNet de ResNet-18 uniquement pour l'entrainement (pas pour l'inference). `pytest` doit etre en version < 9 (`pip install "pytest>=7.4,<9"`).

## Lancer
```bash
python -m pytest -q                      # 49 passed attendus (les tests UI sont ignores si streamlit est absent)
PYTHONPATH=src python -m vericlaim.cli   # traite les 4 cas -> results/
```
(Windows PowerShell : `$env:PYTHONPATH="src"; python -m vericlaim.cli`)

## Interface web (backend FastAPI + frontend HTML/CSS/JS)
```bash
python api/server.py                     # http://127.0.0.1:8000
```
Le backend (`api/server.py`) charge le pipeline et le modele de vision ; le frontend (`web/`) envoie le dossier (formulaire, photos, devis) et affiche la decision, le score de fraude, les preuves, les clauses citees et le projet de lettre. Dossiers de demonstration inclus. Si `models/vision.json` est absent, les photos partent en revue humaine.

Interface Streamlit (alternative) :
```bash
streamlit run app/streamlit_app.py --browser.gatherUsageStats false
```

## Evaluation
```bash
python eval/run_eval.py --split official   # les 4 cas des organisateurs
python eval/run_eval.py --split dev        # jeu de reglage (51 dossiers generes)
python eval/run_eval.py --split test       # jeu de test (85 dossiers generes)
python eval/generate_claims.py --split dev --seed 11 --per-scenario 3   # regenerer (deterministe)
```
Sorties : `results/eval/<split>.json|.md|-curves.png`. Regle : on regle sur `dev`, on rapporte sur `test`.

## Organisation du code
| Dossier | Role |
|---|---|
| `src/vericlaim/schemas.py` | contrats Pydantic (EvidenceStore, Decision) |
| `src/vericlaim/extractors/` | formulaire, image (SVG et photos), devis |
| `src/vericlaim/consistency.py` | contradictions inter-pieces (codes) |
| `src/vericlaim/retrieval.py` | RAG contrat : chunks par clause + BM25, seules les clauses retrouvees sont citables |
| `src/vericlaim/matrix.py` | matrice de contradictions cross-modales (OK / CONFLICT / UNKNOWN) |
| `src/vericlaim/arbiter.py` | arbitre aveugle (EvidenceStore seul) |
| `src/vericlaim/validators.py` | rejet des citations inexistantes ou qui ne soutiennent pas la conclusion |
| `src/vericlaim/letter.py` | projet de lettre (jamais d'accusation, note interne separee) |
| `src/vericlaim/pipeline.py` | orchestrateur deterministe, etats d'erreur (invalid_input, low_quality, extraction_failed, citation_invalid), garde anti-injection de prompt |
| `src/vericlaim/fraud/` | `score_fraud(store) -> FraudResult` |
| `src/vericlaim/vision/` | estimation de la gravite et des types de dommage sur photo (VehiDE) |
| `api/`, `web/` | backend FastAPI et frontend de l'interface web |
| `app/streamlit_app.py` | interface Streamlit |
| `eval/`, `data/generated/` | generateur de dossiers etiquetes (17 scenarios), run_eval.py (metriques, matrice de confusion, cout) |

## Vision sur de vraies photos (VehiDE) et fraude v2

Le coeur du pipeline fonctionne sans photo reelle. Le module `src/vericlaim/vision/` estime la gravite (minor / moderate / severe), la part de surface endommagee et les types de dommage a partir d'une photo (jeu VehiDE, Kaggle, Apache-2.0, 13 945 photos annotees ; non commite, voir `data/vehide/README.md`).

Modele : ResNet-18 pre-entraine ImageNet, fine-tune de bout en bout sur VehiDE (`vision/finetune.py`, multi-tache), puis tete lineaire entrainee sur les embeddings (`vision/train.py`, embedder `resnet18-ft`). Fichiers utilises a l'inference : `models/vision.json` (tete) et `models/resnet18_finetuned.pt` (backbone). Les deux doivent rester ensemble.

Routage par confiance : une photo dont la confiance est inferieure a `MIN_VISION_CONF` (0,65 par defaut, variable d'environnement `VERICLAIM_MIN_VISION_CONF`) est traitee comme inutilisable et le dossier part en revue humaine.

Resultats (validation VehiDE, 2 324 photos) : gravite 67,8 % (baseline couleur-texture : 44,9 %), F1 des types 0,689. Evaluation de bout en bout sur 120 dossiers : decision + routage 82,5 %, 0 decision automatique fausse, revue humaine 80,8 %. Details et limites : `STATUS.md`.

```powershell
python -m vericlaim.vision.train --inspect                                   # verifie le jeu de donnees
python eval/vehide_claims.py --n-each 20                                     # dossiers construits sur de vraies photos de validation
python eval/run_eval.py --split vehide --compare                             # vision parfaite / modele / aucune
# reentrainement (optionnel, long sur CPU) :
python -m vericlaim.vision.finetune --epochs 3 --img 160 --seed 42           # -> models/resnet18_finetuned.pt
python -m vericlaim.vision.train --embedder resnet18-ft --n-train 11621 --n-val 2324 --seed 42
python -m vericlaim.vision.train --synthetic                                 # test de fumee sans donnees (mini-jeu procedural, pas reel)
```

Signaux de fraude : `AMOUNT_VS_SEVERITY` (montant incoherent avec la gravite vue sur la photo, plafonds par gravite = hypothese reglee sur dev), `PHOTO_REUSE` (meme photo sur deux dossiers, empreinte dHash), `DATE_YEAR_TYPO` (devis date un an avant le sinistre : probable faute de frappe, revue humaine et non fraude).

L'entrainement a besoin de scikit-learn et de torch/torchvision ; l'inference a besoin de numpy, Pillow, torch et torchvision. Les modeles precedents (baseline, ResNet-18 gele, v1) sont conserves dans `models/` pour comparaison.
