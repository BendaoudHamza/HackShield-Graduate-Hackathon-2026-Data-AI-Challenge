# VeriClaim | CTRLC_CTRLV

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

Les quatre dossiers étiquetés, la police Markdown et les SVG proviennent du kit HackShield. Les tests ajoutent des variations ciblées et un PDF texte généré en mémoire. VehiDE est une piste pour une future évaluation sur photos. Les données VehiDE ne participent pas aux chiffres publiés.

Les quatre décisions et les quatre routages attendus sont reproduits hors ligne. Deux dossiers nécessitent une revue. Le rapport chiffré donne la latence de cette exécution, les citations et la matrice de confusion. [Résultats](results/evaluation-report.md) · [Mesures JSON](results/evaluation-metrics.json) · [Architecture et limites](ARCHITECTURE.md)

Le benchmark publie le taux de fausses acceptations avec son dénominateur, les résultats individuels et huit variations contrôlées. Consulter le [rapport complet](reports/evaluation_summary.md) et le [JSON](reports/evaluation_summary.json). Le cas OEM illustre un faux positif sur une réparation légitime. Les quatre cas de référence gardent leurs propres métriques.

### Vérification sur un clone propre

Le 9 décembre 2026, un clone local du commit `f80fffe` a servi à créer un environnement Python 3.11.9 vide et à installer les dépendances avec pip et npm ci (Node 24.11.0). Le contrôle des dépendances, la compilation Vite, la démo CLI et 55 tests ont réussi. Le seul test exclu par défaut sollicite Gemini. Un essai séparé en ligne a rencontré une indisponibilité HTTP 503 et la reprise a également renvoyé le dossier en revue, sans paiement. Les poids NLI et les encodeurs neuronaux facultatifs restent à évaluer. Un essai dans Chrome a suivi une citation du cas 003 puis enregistré une décision motivée dans la file de revue.

| Mesure hors ligne | Résultat |
| --- | --- |
| Décisions et routages corrects | 4 sur 4 chacun |
| Acceptations erronées parmi les dossiers attendus en revue ou refusés | 0 sur 3 |
| Revue humaine, fraude comprise | 2 sur 4 |
| Citations résolues | 33 sur 33 |
| Fraude à risque élevé | 1 vrai positif, 3 vrais négatifs, 0 faux positif, 0 faux négatif |
| Latence moyenne / p95, une passe des quatre dossiers | 5,48 ms / 8,25 ms |
| Coût fournisseur hors ligne | 0 USD par dossier |
| Variations contrôlées avec le comportement attendu | 8 sur 8, dont un faux signal de risque sur réparation légitime |

## Modifications Made to Starter Project

| Module existant | Extension intégrée |
| --- | --- |
| Ingestion et graphe Python | Validation des dates et montants, tri du domaine et du type, exécution parallèle bornée des pièces, trace chronométrée et liste d'actions pour le gestionnaire. |
| Extracteurs et EvidenceStore | Types Pydantic par spécialiste, conservation des faits de chaque devis, contrôle de lisibilité des images et identifiants stables. |
| Moteur de police | Recherche BM25 et similarité de concepts bilingues avec reclassement par titre en local. Des encodeurs neuronaux peuvent remplacer les deux étapes sémantiques. Le moteur de règles vérifie la portée et la priorité des clauses. |
| Fraude et cohérence | Points justifiés par les dates, les montants, les pièces endommagées et une fourchette indicative de réparation. Chaque signal renvoie aux preuves sources. |
| Arbitrage | Entrée JSON typée, deux nouvelles tentatives au plus pour une citation invalide, calcul déterministe du montant et génération de la lettre après validation. |
| API et interface | Onglet **File de revue**, citations cliquables, score décomposé, trace et décisions humaines enregistrées dans SQLite. |

Pour la démo, ouvrir **File de revue** après le cas 003, suivre le signal chronologique jusqu'aux deux dates et motiver la décision humaine. Le cas 001 reste l'exemple d'acceptation et le cas 004 celui d'exclusion.

## Mode Gemini facultatif

Copier `.env.example` vers `.env` et y définir `GEMINI_API_KEY` et, si nécessaire, `GEMINI_MODEL`. Lancer la démo sans `--offline` pour utiliser le service configuré. Dans ce mode, les spécialistes peuvent envoyer une photo ou du texte extrait au fournisseur. Utiliser les dossiers synthétiques pour la démonstration. Le chargement personnalisé utilise une police de démonstration couvrant l'année 2026.

### Routage et recherche par modèles

Installer les dépendances facultatives avec `python -m pip install -r requirements-models.txt`. Configurer `VERICLAIM_NLI_MODEL` (par exemple `facebook/bart-large-mnli`) et, pour la recherche neuronale, les deux variables `VERICLAIM_DENSE_MODEL` et `VERICLAIM_RERANK_MODEL` avec des modèles SentenceTransformer et CrossEncoder ou leurs chemins locaux. Le premier chargement peut télécharger les poids. Le drapeau `--offline` désactive ces appels et Gemini. Le test fournisseur facultatif se lance sous PowerShell avec `$env:VERICLAIM_LIVE_TESTS='1'` puis `python -m pytest -q -k live_synthetic_arbitration` sur les seules données synthétiques.

## Livraison

Le code de l'équipe se trouve sur la branche `BRANCH_CTRLC_CTRLV` du fork. Le PDF de soumission contient les coordonnées d'inscription et se transmet séparément. Le dossier local `output/pdf/private/`, le fichier `.env` et les notes de revue humaine sont exclus de Git.
