# Architecture technique — VeriClaim (HackShield E2)

## 1. Vue d'ensemble

Le système applique strictement l'architecture de référence du dépôt officiel :
un **coordinateur déterministe** (code, jamais un LLM) enchaîne des agents
spécialisés, qui écrivent leurs conclusions dans un **EvidenceStore** typé ;
l'**arbitre** final ne reçoit que cet espace structuré et rend la décision.

```text
Dossier entrant (form JSON + pièces)
   │
   ▼
Validation ──► Spécialistes (formulaire · documents/OCR · images)
   │                   │ écritures structurées uniquement
   │                   ▼
   │            EvidenceStore (contrat officiel contracts/evidence-store.schema.json)
   │                   │
   │      ┌────────────┴────────────┐
   │      ▼                         ▼
   │  Agrégateur fraude      Raisonneur contrat (RAG BM25+TF-IDF)
   │      │                         │
   │      ▼                         ▼
   │  Auditeur de cohérence (dates, montants, zones canoniques)
   │                   │
   │                   ▼
   │            Arbitre aveugle (arbitrate(store) — pièces indisponibles)
   │                   │
   │                   ▼
   │      COVERED · NOT_COVERED · HUMAN_REVIEW (+ lettre, audit)
   ▼
Revue humaine (portail ajusteur) ──► décision humaine historisée
```

## 2. Composants backend (`backend/`)

| Module | Rôle |
|---|---|
| `app/main.py` | Application FastAPI, gestionnaire d'erreurs PipelineError (422 structuré) |
| `app/config.py` | Réglages 12-factor préfixés `VERICLAIM_` (SQLite/PostgreSQL commutables) |
| `app/models_db.py` | ORM : users, claims, documents, evidences, decisions, audit_events, evaluation_runs |
| `app/services.py` | Création de dossiers, exécution pipeline, persistance, revue humaine |
| `app/security.py` | PBKDF2-SHA256 (260k itérations) + JWT HS256 ; secret fort exigé en prod |
| `app/pipeline/orchestrator.py` | Coordinateur déterministe, isolation des pannes, latences par étape |
| `app/pipeline/agents/` | 8 agents spécialisés (détail ci-dessous) |
| `app/pipeline/evidence.py` | Validation jsonschema contre le contrat officiel |
| `app/schemas/evidence_store.py` | Miroir Pydantic du schéma officiel + **validateur de citations** |
| `app/evaluation.py` | Harness : 10 cas, 6 contrôles, métriques et écriture `results/` |
| `app/api/routes/` | auth, claims (upload multipart), review, audit, stats, evaluation |

## 3. Les agents spécialisés

| Agent | Entrées | Méthode | Sorties (preuves) |
|---|---|---|---|
| Validation | fichiers du dossier | extensions, tailles, rôles requis | statuts ok/rejected/unreadable |
| Formulaire | claim.json | extraction sourcée (`#/incident/date`) | `ev-form-*` |
| Documents | PDF/TXT | PyMuPDF, OCR Tesseract fra+eng si scanné | `ev-doc-estimate-*` |
| Images | SVG/PNG/JPG | marqueurs rouges OpenCV (SVG) · classifieur CV+HOG (photo) | `ev-image-*` |
| Fraude | preuves + form | 8 règles croisées + RandomForest calibré ; fusion `rules + (1-rules)·ML` | `store.fraud`, `ev-fraud-signal-*` |
| Cohérence | preuves | montants/dates/zones via facettes canoniques | `store.consistency` |
| Contrat | preuves + signaux | RAG hybride BM25/TF-IDF, boost contextuel C-03/C-04 | `ev-contract-*` |
| Arbitre | **EvidenceStore seul** | machine à états (ordre documenté) + validateur de citations | décision + lettre |

### Garanties d'architecture

1. **Arbitre aveugle** : `arbitrate(store)` ne reçoit structurellement aucune pièce
   brute (testé par `test_signature_aveugle`).
2. **Anti-hallucination** : `validate_citations()` rejette tout identifiant inexistant
   (preuves `ev-*` ou clauses `C-xx` référencées dans les attributs) → la sortie est
   réémise en revue humaine avec `error_state=citation_invalid` observable.
3. **Conformité au contrat officiel** : chaque sortie passe `jsonschema.validate`
   contre `contracts/evidence-store.schema.json`.
4. **Pannes isolées** : chaque étape capture ses erreurs en états observables
   (`invalid_input`, `low_quality`, `extraction_failed`, `citation_invalid`,
   `needs_human_review`) sans casser la chaîne.

### Ordre de décision de l'arbitre (déterministe, documenté)

1. Police hors période de validité → `NOT_COVERED` (C-01)
2. Garantie non souscrite / type exclu → `NOT_COVERED` (C-02)
3. Score fraude ≥ 45 → `HUMAN_REVIEW` route `fraud_review` (C-04)
4. Cohérence `inconsistent` → `HUMAN_REVIEW` route `fraud_review` (C-04)
5. Pièces manquantes (devis, image exploitable) → `HUMAN_REVIEW` (C-03)
6. Cohérence `ambiguous` → `HUMAN_REVIEW` (C-03)
7. Confiance < seuil → `HUMAN_REVIEW` (C-03)
8. Sinon → `COVERED` (C-01, C-05) : montant éligible = devis − franchise

À chaque étape, les citations sont revalidées : toute citation invalide rejette la
sortie (état `citation_invalid`) et bascule en revue humaine.

## 4. Modèles ML

### Fraude (`backend/ml/train_fraud_model.py`)

- Dataset Kaggle « Vehicle Insurance Claim Fraud Detection » (CC0) : 15 420 dossiers,
  923 fraudes (6,0 %).
- Split stratifié 65/15/20 ; RandomForest 320 arbres (balanced) ;
  **calibration isotopique** (cv=5) car `class_weight` déforme `predict_proba` ;
  seuil (0,14) choisi sur la **validation** (F1 max) ; test jamais utilisé pour régler.
- Métriques test : accuracy 0,84 / précision 0,20 / rappel 0,53 / F1 0,29 /
  matrice `[[2507, 392], [87, 98]]`.
- Explicabilité : importances globales + écart à la médiane par dossier + liste des
  champs imputés (`used_defaults`).

### Vision (`backend/ml/train_damage_classifier.py`)

- Priorité **VehiDE** si présent (annotations VIA → crops → gravité par aire relative).
- Sinon jeu synthétique généré (880 images) — métriques explicitement étiquetées
  synthétiques (CV 5 plis : 0,67 type / 0,64 gravité).
- Caractéristiques partagées entraînement/inférence (`app/ml/damage_features.py`) :
  stats CV + HOG b-échelle tronqué (512 dims) ; deux têtes RandomForest (type, gravité).

## 5. Frontend (`frontend/`)

React 18 + TypeScript strict + Tailwind 3 + Recharts. Pages : login, dashboard (KPI +
graphiques), liste filtrable, création (drag & drop multipart), détail à 8 onglets
(overview, documents/OCR, images avec bbox, contrat, fraude avec jauge et facteurs,
décision avec lettre, preuves EvidenceStore, audit), portail de revue, audit global,
évaluation (lancement admin + matrices). Toutes les pièces sont servies via fetch
authentifié (blob) — jamais d'URL directe. Le dev server écoute sur le port 3000 et
proxyfie `/api` vers le backend.

## 6. Déploiement

`docker-compose.yml` : PostgreSQL 16 (healthcheck) + backend (seed au démarrage,
tesseract embarqué, tessdata fra+eng dans l'image) + frontend nginx (SPA + proxy
`/api`). En développement : SQLite automatique, aucun service externe requis.

## 7. Traçabilité et audit

Chaque traitement journalise : `claim_created`, `processing_started`,
`step_completed/failed` (par agent, avec latence), `documents_analyzed`,
`images_analyzed`, `fraud_assessed`, `contract_analyzed`, `decision_produced`,
`document_rejected/unreadable`, actions humaines (`approved_by_human`,
`rejected_by_human`, `info_requested`). Toute décision est rejouable : les preuves,
leurs attributs et leurs confidences sont persistés.
