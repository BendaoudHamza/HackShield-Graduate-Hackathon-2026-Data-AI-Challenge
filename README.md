# VeriClaim — HackShield Graduate Hackathon 2026 (Data & AI Challenge E2)

Prototype complet de tri et d'arbitrage de sinistres automobiles : un dossier entrant
(déclaration JSON + devis + images) est traité par un pipeline déterministe multi-agents
qui produit une décision traçable (`COVERED` / `NOT_COVERED` / `HUMAN_REVIEW`), un
score de risque de fraude explicable (0-100), un projet de lettre et un journal
d'audit complet. Toute conclusion cite une preuve vérifiable de l'`EvidenceStore`.

> VeriClaim Mutual est un assureur fictif ; toutes les données de démonstration sont
> synthétiques. Aucune donnée personnelle réelle n'est utilisée (conformité DATASETS.md).

---

## 1. Démarrage rapide

### 1.1 Option Docker Compose (production locale)

```bash
cp .env.example .env          # renseigner un VERICLAIM_JWT_SECRET fort
docker compose up --build
# application : http://localhost:3000   (frontend nginx + proxy /api → backend)
# API docs    : http://localhost:3000/api/docs
```

### 1.2 Option locale (développement, sans Docker)

Prérequis : Python 3.12+, Node 20+, Tesseract (`apt install tesseract-ocr`).

```bash
# 1. Backend
cd backend
pip install -r requirements.txt
python -m app.seed          # crée la base, les utilisateurs et les 5 dossiers officiels
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000

# 2. Frontend (second terminal)
cd frontend
npm install
npm run dev                 # port 3000, proxy /api → http://localhost:8000
```

L'interface est disponible sur `http://localhost:3000`.

### 1.3 Comptes de démonstration

| Utilisateur | Mot de passe       | Rôle     | Accès |
|-------------|--------------------|----------|-------|
| `admin`     | `admin-vericlaim`  | admin    | tout + lancement des évaluations |
| `ajusteur`  | `ajusteur-vericlaim` | adjuster | revue humaine et décisions |

### 1.4 Modèles IA (entraînement)

Les artefacts sont versionnés dans `backend/ml/artifacts/`. Pour les régénérer :

```bash
cd backend
python ml/train_fraud_model.py            # RandomForest calibré (dataset Kaggle CC0, 15 420 dossiers)
python ml/generate_synthetic_damage_images.py   # jeu d'images de secours (synthétique)
python ml/train_damage_classifier.py      # classifieur dommages (VehiDE si présent, sinon synthétique)
```

Si le dataset VehiDE est téléchargé sous `data/vehide/` (Apache 2.0 — voir
`data/vehide/README.md`), le script l'utilise automatiquement ; sinon le jeu de secours
synthétique est utilisé et les métriques sont étiquetées comme telles.

---

## 2. Ce que fait le système

1. Réception et validation — formats autorisés, tailles, pièces requises ;
   états d'erreur observables (`invalid_input`, `low_quality`, `extraction_failed`,
   `citation_invalid`, `needs_human_review`).
2. Intelligence documentaire — PyMuPDF (PDF natif), OCR Tesseract fra+eng (PDF
   scanné / images), extraction des devis (montant, date, zones) avec provenance
   exacte de chaque champ.
3. Analyse d'images — illustrations SVG : détection des zones de dommage annotées
   (OpenCV) ; photographies : classifieur entraîné (type + gravité) avec confidences.
4. Analyse du contrat (RAG) — indexation hybride BM25 + TF-IDF des clauses
   C-01 à C-05 ; chaque clause applicable est citée dans la décision.
5. Détection de fraude — signaux par règles croisées (dates, montants, zones,
   souscription récente…) + probabilité d'un RandomForest calibré (dataset réel CC0) ;
   fusion complémentaire bornée 0-100 ; le score n'est jamais une preuve de fraude.
6. Arbitre aveugle — décision finale à partir de l'EvidenceStore uniquement, avec
   citations vérifiées, confiance, informations manquantes et projet de lettre.
7. Revue humaine — portail ajusteur (approuver / refuser / demander une pièce),
   décisions historisées ; + portail client (dépose et suivi).
8. Audit et évaluation — journal horodaté de chaque étape ; harness d'évaluation
   exécutable depuis l'interface (admin) ou l'API.

---

## 3. Tests et évaluation

```bash
cd backend
python -m pytest tests/ -q              # 52 tests : scénarios métier + validateurs + API
python -m app.evaluation                # protocole complet (10 dossiers) → results/
```

Résultats du dernier harness (`results/evaluation-metrics.json`) :

| Contrôle | Résultat |
|---|---|
| Exactitude de décision / routage / risque fraude | 10/10 |
| Citations obligatoires présentes | 10/10 |
| Validité des citations (anti-hallucination) | 100 % |
| Conformité au schéma officiel EvidenceStore | 100 % |
| Taux de revue humaine | 50 % (5/10 dossiers) |
| Latence moyenne / p95 par dossier | 846,4 ms / 3 843 ms |

Le modèle de fraude a été entraîné sur le jeu de données Kaggle (15 420 dossiers). Sur les 3 084 dossiers du test, il obtient une accuracy de 87,91 %, une précision de 22,19 %, un rappel de 40,54 % et un F1 de 28,68 %. Le seuil utilisé est 0,15. La matrice de confusion contient 2 636 vrais négatifs, 263 faux positifs, 110 faux négatifs et 75 vrais positifs. Le score aide à repérer les dossiers à vérifier, mais ne constitue pas une preuve de fraude. Une vérification humaine reste nécessaire.

Le modèle de dommages a été entraîné sur 880 images synthétiques générées localement. VehiDE n'était pas disponible pendant l'entraînement. En validation croisée à 5 plis, il obtient 65,8 % pour le type de dommage et 63,86 % pour la gravité. Ces résultats concernent uniquement les images synthétiques et ne garantissent pas les mêmes performances sur de vraies photos d'accidents.

Sur les 10 cas du test d'évaluation (4 officiels, 1 démo et 5 cas supplémentaires), les 10 cas ont réussi. Les résultats de décision, de routage, de risque de fraude, de citations et de format sont de 100 %. Le taux de revue humaine est de 50 %. Le temps moyen de traitement est de 846,4 ms et le p95 de 3 843 ms. Ces résultats concernent uniquement les 10 cas testés et ne représentent pas une garantie de performance sur de vrais sinistres.

Rapport détaillé : `docs/Rapport-VeriClaim-HackShield-E2.pdf`.

---

## 4. Structure du dépôt

```text
backend/                 API FastAPI, pipeline à 8 agents, modèles, tests, tessdata/
  app/                   main, config, database, security, services, évaluation
  app/pipeline/agents/   validation, form, document (OCR), image (vision),
                         contract (RAG), fraud (ML), consistency, arbiter
  ml/                    scripts d'entraînement + artefacts + data/
  tests/                 52 tests pytest
frontend/                SPA React 18 + TypeScript + Tailwind (Vite, port 3000)
contracts/               contrat JSON officiel EvidenceStore (inchangé)
data/                    données officielles (inchangées) + data/evaluation/
results/                 example-decision.json, métriques d'évaluation
docs/                    ARCHITECTURE_TECHNIQUE.md + rapport PDF
docker-compose.yml       backend + frontend nginx + PostgreSQL 16
.env.example             variables VERICLAIM_* (aucun secret commis)
```

Les documents officiels du hackathon (`BRIEF.md`, `ARCHITECTURE.md`, `DATASETS.md`,
`EVALUATION.md`, `EVALUATOR_GUIDE.md`, `RESULTS_EXPECTATIONS.md`, `SUBMISSION.md`,
`COLLABORATION.md`) sont conservés à la racine, inchangés.

---

## 5. Configuration

Toutes les variables sont préfixées `VERICLAIM_` (voir `.env.example`) :
`DATABASE_URL` (SQLite par défaut, PostgreSQL en Docker), `JWT_SECRET` (obligatoire
en production), `FRAUD_REVIEW_THRESHOLD` (45), `MIN_CONFIDENCE_AUTO` (0,60),
tolérances de cohérence, limites d'upload. Les clés optionnelles (LLM, Langfuse,
Supabase) ne sont pas requises : le prototype fonctionne entièrement en local.

---

## 6. Principes non négociables (respectés)

- Les données de démonstration sont synthétiques — aucune donnée personnelle réelle.
- L'arbitre ne lit que l'EvidenceStore (signature vérifiée par test unitaire).
- Toute affirmation de décision cite un `evidence_id` existant ou une clause vérifiée ;
  une citation inventée rejette la sortie (état `citation_invalid` observable).
- Les secrets restent dans un `.env` local — rien de sensible n'est commis.
- Un score de risque élevé déclenche une revue humaine, jamais une accusation.

## 7. Licences des données

| Source | Licence | Usage |
|---|---|---|
| data/sample-claim + data/synthetic-dataset | fournis par l'organisateur | démonstration |
| Kaggle `shivamb/vehicle-claim-fraud-detection` | CC0 (indiquée sur la page) | entraînement fraude |
| VehiDE (optionnel) | Apache 2.0 (indiquée sur la page) | entraînement vision |
| Images synthétiques générées | créées par l'équipe | secours vision |

## 8. Déploiement ZCode Sites (prototype en ligne)

Le prototype est publié sur ZCode Sites : le paquet embarque le frontend
compilé (`frontend/dist`, servi par FastAPI — même origine `/` + `/api`) et le
backend avec ses dépendances wheel linux x86-64 épinglées sur
l'environnement testé.

Adaptations spécifiques au cloud (documentées, testées) :

- 4 librairies natives > 25 Mo/fichier (limite du paquet) : `cv2.abi3.so`,
  `libopenblasp`, `libscipy_openblas`, `libmupdf` sont livrées fendues et
  compressées (xz, parties ≤ 20 Mo) dans `vendor-extra-parts/`, réassemblées
  au premier démarrage dans `$DATA_DIR/vendor-extra` avec vérification SHA-256
  du manifeste (aucun réseau, aucune compilation — lzma stdlib). Sur le rootfs
  contraint du cloud (~504 Mo), chaque partie consommée est supprimée pour
  maintenir le solde disque positif.
- `libavdevice` remplacé par un stub (3 symboles versionnés, no-op) : la
  chaîne réelle dépend de `libxcb`, absente de l'image cloud minimale ; la
  capture vidéo n'est pas utilisée par le système. Les bibliothèques orphelines
  de cette chaîne (`libavfilter`, `libxcb*`, `libXau`) sont retirées du paquet.
- OCR indisponible dans le cloud (binaire Tesseract non installable) :
  les pièces PDF natif (PyMuPDF) et texte restent analysées ; un PDF scanné ou
  une photo est marquée `unreadable` de façon observable et le dossier continue
  (information manquante → revue humaine). En local/Docker, l'OCR complet
  fra+eng fonctionne (`backend/tessdata/`).
- SQLite sous `$DATA_DIR` (PostgreSQL reste la cible Docker Compose) ; les
  données sont temporaires par instance — le seed recrée les 5 dossiers de
  démonstration à chaque démarrage ; le secret JWT est régénéré à chaque boot
  (aucun secret empaqueté).
- Démarrage durci : prévol d'import (cv2 exercé réellement), vérification
  du manifeste, et serveur de secours exposant le journal de démarrage si
  l'initialisation échoue — aucun crash silencieux.
