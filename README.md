# VeriClaim | CTRLC_CTRLV

**[Consulter le rapport technique public (PDF, 7 pages)](reports/VeriClaim-CTRLC_CTRLV.pdf)**

VeriClaim instruit un sinistre automobile à partir d'une déclaration, d'un devis et d'une police synthétique. Le résultat comprend la décision, le montant éligible, les preuves citées, les signaux de risque et un projet de lettre. Le mode local permet de reproduire la démonstration sans clé API.

## Installation depuis le fork

Exemple pour Windows PowerShell avec Python 3.11, Node.js 24 et npm. Depuis le répertoire parent du projet, exécuter les commandes suivantes.

```powershell
git clone --branch BRANCH_CTRLC_CTRLV https://github.com/ILYASSMOUMNI/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge.git
cd HackShield-Graduate-Hackathon-2026-Data-AI-Challenge
py -3.11 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
npm --prefix frontend ci
```

Sous Linux ou macOS, créer l'environnement avec `python3.11 -m venv .venv` et utiliser `.venv/bin/python` dans les commandes Python.

## Tests et démonstration

Depuis la racine du dépôt, exécuter les tests, la démonstration et les mesures.

```powershell
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python run_demo.py --offline
.\.venv\Scripts\python scripts/evaluate.py --offline
npm --prefix frontend run build
```

Pour la démonstration interactive, lancer l'API dans un terminal et le tableau de bord dans un second terminal, tous deux à la racine du dépôt.

```powershell
.\.venv\Scripts\python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

```powershell
npm --prefix frontend run dev
```

Ouvrir [le tableau de bord](http://localhost:5173) et activer le mode hors ligne. La documentation interactive de l'API est disponible sur [FastAPI](http://127.0.0.1:8000/docs).

1. Analyser `CLM-SYN-001`. Ouvrir le devis de 1 850 EUR et la preuve de franchise de 300 EUR. Les clauses C-01 et C-05 justifient les 1 550 EUR éligibles.
2. Simuler une pièce manquante sur ce dossier. Vérifier le transfert au gestionnaire, l'absence de montant et la lettre de revue.
3. Analyser `CLM-SYN-003`. Comparer les dates et les montants pour expliquer le score de 0,88 et la transmission en revue fraude.
4. Consulter le rapport de mesures et le détail par dossier. La démonstration et l'évaluation réécrivent leurs fichiers respectifs dans `results/`.

## Données et résultats

Les quatre dossiers étiquetés, la police Markdown et les SVG proviennent du kit HackShield. Les tests ajoutent 18 cas limites étendus et un PDF texte généré en mémoire. Une évaluation séparée sur photos réelles **VehiDE** (`scripts/evaluate_vehide.py`, 28 photos stratifiées du split de validation `0Val_via_annos.json`, `gemini-3.5-flash-lite`) est publiée dans [results/vehide-benchmark.md](results/vehide-benchmark.md) : **100,0 %** de détection de dommage, **96,4 %** d'extraction de zone structurée, **67,9 %** d'exactitude gravité 3 classes (**85,7 %** à ±1 niveau), **0** erreur API/schéma et **3/3** dossiers end-to-end live avec **100 %** de citations valides. Les images VehiDE restent locales (`data/vehide/` est exclu de Git).

Les quatre décisions et les quatre routages attendus sont reproduits hors ligne. Deux dossiers nécessitent une revue. Le rapport chiffré donne la latence de cette exécution, les citations et la matrice de confusion. [Résultats](results/evaluation-report.md) · [Mesures JSON](results/evaluation-metrics.json) · [Architecture et limites](ARCHITECTURE.md)

Le benchmark publie le taux de fausses acceptations avec son dénominateur, les résultats individuels et huit variations contrôlées. Consulter le [rapport complet](reports/evaluation_summary.md) et le [JSON](reports/evaluation_summary.json). Le cas OEM illustre un faux positif sur une réparation légitime. Les quatre cas de référence gardent leurs propres métriques.

### Vérification complète (mode hors ligne)

La suite complète exécute **70 tests automatisés** (`pytest`, hors 1 test Gemini live opt-in), la compilation Vite, la démonstration CLI, les 4 dossiers de référence, **8 scénarios de perturbation**, **5 tests de robustesse** (dont injection de prompt PDF et indisponibilité modèle 503) et **18 cas limites étendus** (`data/edge-cases/`, incluant les 4 modalités : formulaire, PDF/TXT, image et déclaration audio).

| Mesure hors ligne | Résultat |
| --- | --- |
| Décisions et routages corrects (4 cas obligatoires) | 4 sur 4 chacun (100 %) |
| Acceptations erronées (cas obligatoires + 18 cas limites) | 0 sur 3 (base) · 0 sur 11 (cas limites attendus en revue ou en refus) |
| Revue humaine, fraude comprise | 2 sur 4 |
| Citations résolues & ancrage des justifications (`reasoning`) | 31 sur 31 (100 %, 0 % invalide) |
| Exact match des champs extraits (`extraction_and_grounding`) | 13 sur 13 (100 %, 0 erreur de schéma) |
| Fraude à risque élevé (4 cas de base) | 1 vrai positif, 3 vrais négatifs, 0 faux positif, 0 faux négatif |
| Tests de robustesse (fichier manquant, hallucination, entrée invalide, injection PDF, panne modèle 503) | 5 sur 5 PASS |
| Variations contrôlées (`scenarios.py`) | 8 sur 8 PASS (dont sonde de faux positif `legitimate-oem-repair`) |
| Cas limites étendus (`data/edge-cases/`, 18 dossiers dont audio) | 94,4 % exactitude décision · 88,9 % routage · 100 % citations valides · 2 sondes de faux drapeaux (`EDGE-004`, `EDGE-007`) |
| Coût fournisseur hors ligne | 0 USD par dossier |

## Modifications Made to Starter Project

| Module existant | Extension intégrée |
| --- | --- |
| Ingestion et graphe Python | Validation des dates et montants, tri du domaine et du type, exécution parallèle bornée des pièces, trace chronométrée par étape, déduplication des entrées d'audit (`record_audit_checks`) et marquage explicite `ev-missing-image`. |
| Extracteurs et EvidenceStore | 4 modalités typées Pydantic (Formulaire, PDF/TXT, Image SVG/raster, Audio WAV/MP3/VTT via Whisper/Gemini/transcription), contrôle de lisibilité, schéma synchronisé (`contracts/evidence-store.schema.json`). |
| Moteur de police | Recherche hybride BM25 + concepts bilingues (ou encodeurs neuronaux), clauses conditionnelles (`When:`), priorité avenant > exclusion > couverture de base. |
| Fraude et cohérence | Points justifiés par dates, montants, pièces visibles, cohérence photo intacte vs devis, fourchette gravité/coût et recoupement audio (type & zone). |
| Arbitrage | Entrée JSON typée (arbitre aveugle), résistance vérifiée aux injections de prompt PDF, 3 tentatives bornées pour citation invalide, calcul déterministe du montant et bascule humaine sur panne 503. |
| API et interface | En-tête AXA avec statut modèle & sélecteur `FR | EN`, IDs auto-générés par dossier, vue comparative **Déclaré vs. Extrait** + aperçu d'image, upload audio, citations cliquables, **File de revue** SQLite et tableau de bord d'évaluation complet. |

Pour la démo, ouvrir **File de revue** après le cas 003, suivre le signal chronologique jusqu'aux deux dates et motiver la décision humaine. Le cas 001 reste l'exemple d'acceptation et le cas 004 celui d'exclusion.

## Mode Gemini facultatif

Copier `.env.example` vers `.env` et y définir `GEMINI_API_KEY` et, si nécessaire, `GEMINI_MODEL`. Lancer la démo sans `--offline` pour utiliser le service configuré. Dans ce mode, les spécialistes peuvent envoyer une photo ou du texte extrait au fournisseur. Utiliser les dossiers synthétiques pour la démonstration. Le chargement personnalisé utilise une police de démonstration couvrant l'année 2026.

### Routage et recherche par modèles

Installer les dépendances facultatives avec `python -m pip install -r requirements-models.txt`. Configurer `VERICLAIM_NLI_MODEL` (par exemple `facebook/bart-large-mnli`) et, pour la recherche neuronale, les deux variables `VERICLAIM_DENSE_MODEL` et `VERICLAIM_RERANK_MODEL` avec des modèles SentenceTransformer et CrossEncoder ou leurs chemins locaux. Le premier chargement peut télécharger les poids. Le drapeau `--offline` désactive ces appels et Gemini. Le test fournisseur facultatif se lance sous PowerShell avec `$env:VERICLAIM_LIVE_TESTS='1'` puis `python -m pytest -q -k live_synthetic_arbitration` sur les seules données synthétiques.

## Livraison

Le code de l'équipe se trouve sur la branche `BRANCH_CTRLC_CTRLV` du fork. Le PDF de soumission contient les coordonnées d'inscription et se transmet séparément. Le dossier local `output/pdf/private/`, le fichier `.env` et les notes de revue humaine sont exclus de Git.
