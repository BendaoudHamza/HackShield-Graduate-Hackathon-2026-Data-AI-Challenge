# Guide de Soutenance — VeriClaim (Team Nexora-Ai)

## 1. Script de Demonstration (5 a 8 minutes)

1. **Lancer la plateforme unique (FastAPI + Interface 360° francaise `web/index.html`)** :
   ```bash
   uv run vericlaim run-synthetic --offline --write-example
   uv run vericlaim serve-api
   ```
   Ouvrir `http://127.0.0.1:8000` (verifier la pastille **API CONNECTÉE • YOLO11S-SEG** dans l'en-tete ; ajouter `+ LLM` si `FreeLLMAPI` tourne sur `:3001`).
2. **Cas 1 — Dossier complet (`CLM-SYN-001` / Upload photo VehiDE + devis PDF)** :
   - Cliquer sur `CAS 01` ou deposer une photo VehiDE reelle + un devis PDF via **NOUVEAU SINISTRE** (`POST /claims/upload`).
   - Executer le pipeline $\rightarrow$ decision `covered`, `route: automatic`, indemnite nette `1 550 €`, citations verifiees (`ev-*`, `C-01`, `C-05`).
   - Montrer les zones cartographiees en 3D sur le vehicule (`CarStage`) et ouvrir **AUDIT PREUVES** pour afficher les masques de segmentation `YOLO11s-seg` (classes, surface `%`, `pHash`) et le projet de courrier client.
3. **Cas 2 — Frontiere Arbitre Aveugle & Traceabilite** :
   - Expliquer via **AUDIT PREUVES** que la pastille `CITATIONS 100% VÉRIFIÉES (0 HALLUCINATION)` valide chaque `ev-*` et clause `C-*`.
   - Rappeler que `BlindArbitrator.arbitrate(evidence_store, clauses)` ne recoit ni chemins de fichiers ni octets bruts (`tests/test_arbitrator_blind.py` le prouve meme apres suppression des pieces sources).
4. **Cas 3 — Dossier incomplet (`CLM-SYN-002`), Fraude (`CLM-SYN-003`) & Exclusion (`CLM-SYN-004`) + Revue Humaine** :
   - `CLM-SYN-002` (`CAS 02`) : devis manquant $\rightarrow$ `human_review`, `fraud_risk: unknown`, cite `C-03` (*absence de preuve $\neq$ fraude*).
   - `CLM-SYN-003` (`CAS 03`) : devis antidate (`2026-11-18 < 2026-11-25`) + ecart montant (`9 800` vs `1 850 €`) $\rightarrow$ `fraud_review` (score `0,92 >= 0,55`), cite `C-01` & `C-04` sans accusation directe.
   - Valider la **Décision Gestionnaire** directement dans le panneau lateral (`POST /review/CLM-SYN-003`) et montrer la persistance SQLite.
   - `CLM-SYN-004` (`CAS 04`) : `mechanical_failure` $\rightarrow$ `not_covered` automatique avec citation `C-02` (exclusion pre-paiement, risque fraude `0,08`).
5. **Cas 4 — Test Perturbe Live & Rapport Evaluation** :
   - Basculer le selecteur **Scénario** (`Devis manquant`, `Photo corrompue`, `Injection prompt`) sur `CAS 01` et montrer l'etat d'erreur explicite (`low_quality`, `fraud_review`) sans plantage.
   - Ouvrir **RAPPORT** (`GET /eval/report/pdf`) et resumer les chiffres clés (27 cas + 1 161 images VehiDE + 18 controles propres).

---

## 2. Reponses aux 5 Questions de Soutenance (`SUBMISSION.md`)

1. **Quelle partie est deterministe et quelle partie est probabiliste ?**
   - **Deterministe (code Python)** : ingestion et garde domaine (`auto`), controle qualite image (Laplacian/resolution/corruption), extraction EXIF et calcul SHA-256/`pHash`, sniffing magic-byte PDF/TXT + sanitization anti-injection, BM25 + TF-IDF RRF, auditeur de coherence croisee, calculs d'indemnite (`montant - franchise`), validateur de citations a 3 niveaux, orchestrateur `asyncio.TaskGroup` et gestion des 5 `ErrorState`.
   - **Probabiliste (Modeles IA / LLM)** : detection & segmentation locale CPU `YOLO11s-seg` ONNX (`40,6 Mo`, Epoch 43/45, calibration par classe sur `VehiDE val`), enrichissement optionnel Vision/Document/Audio via `FreeLLMAPI`/`LiteLLM`, signaux faibles narratifs bornes (`delta <= 0.15`), et redaction/arbitrage LLM avec fallback deterministe si hors-ligne.

2. **Comment empechez-vous l'arbitre d'utiliser une piece brute ?**
   - Isolation structurelle par signature : `BlindArbitrator.arbitrate(evidence_store: EvidenceStore, clauses: list[PolicyClause])` n'accepte ni `ClaimBundle`, ni `Path`, ni octets de pieces jointes.
   - Prouve par test automatise (`test_blind_arbitrator_succeeds_when_raw_files_are_deleted` dans `tests/test_arbitrator_blind.py`).

3. **Comment detectez-vous une citation inventee ?**
   - `CitationValidator` (`src/vericlaim/arbitrator/citation_validator.py`) applique 3 niveaux :
     1. Schema Pydantic & presence obligatoire de citations `ev-*` et `C-*`.
     2. Integrite referentielle : chaque `ev-*` doit exister dans `evidence_store.evidence_ids()`, chaque `C-*` dans les clauses du contrat.
     3. Coherence mathematique/semantique (franchise exacte, clauses obligatoires `C-01`..`C-05`, interdiction des formulations accusatoires).
   - Tout echec declenche jusqu'a 2 retries avec feedback ; apres epuisement, le systeme emet `ErrorState.CITATION_INVALID` et bascule vers `human_review`.

4. **Quels cas doivent obligatoirement etre transmis a un humain ?**
   - Pieces justificatives manquantes ou insuffisantes (`C-03`, ex. `CLM-SYN-002`), ou photo reelle sans detection confirmee / classe fragile `scratch` seule (`weak_class`).
   - Contradictions materielles, image dupliquee (`pHash`), ou score de fraude $\ge$ `0.55` (`C-04`, ex. `CLM-SYN-003`).
   - Echec d'extraction / faible qualite / citation invalide (`invalid_input`, `low_quality`, `extraction_failed`, `citation_invalid`).

5. **Qu'avez-vous mesure, et quelles erreurs restent non mesurees ?**
   - **Mesure (Benchmark v2.0, 27 cas offline)** : `decision_accuracy = 1.0`, `core_route_accuracy = 1.0`, `route_accuracy = 0.9259`, `invalid_citation_rate = 0.0`, `fraud_f1 = 0.8571` au seuil `0.55` (`TP=6, FP=1, FN=1, TN=19`), `ocr_scanned_pdf_pass_rate = 1.0`, `mean_field_exact_accuracy = 1.0`, RAG 25 clauses `Recall@4 = 1.0`, latence moyenne `77.83 ms` (`P95 = 308.22 ms`, `$0.00`).
   - **Mesure (Vision `YOLO11s-seg` ONNX sur `VehiDE test` verrouille + 18 controles propres)** : `1 161` images evaluees, `quality_pass_rate = 0.9914`, `damage_detection_recall = 0.8872`, `confirmed_damage_rate = 0.6262`, latence CPU moyenne `656.55 ms` (`491.40 ms` inférence brute ONNX), `Box mAP@0.5 = 0.4720` / `Mask mAP@0.5 = 0.4028` (vs Baseline Det `0.4291`), et `specificity = 0.8333` (`3/18` FP sur voitures saines).
   - **Non mesure / Limites** : evaluation de bout en bout sur vrais sinistres d'assurance non disponibles (respect des regles zero-PII), estimation de cout de reparation a partir d'un masque 2D seul, et variabilite stochastique si un LLM externe est active.

---

## 3. Licences et Confidentialite

- **Donnees publiques du kit** : entierement synthetiques (`CLM-DEMO-001`, `CLM-SYN-001..004`), aucune donnee personnelle ni cle API commitee.
- **VehiDE** : licence **Apache 2.0** (Kaggle).
- **YOLO11s-seg (Ultralytics)** : poids & architecture sous licence **GNU AGPL-3.0**.
- **Controles negatifs** : 36 photos Wikimedia Commons CC0 / CC BY / Domaine Public inventoriees dans `entrainement de model/data/negative_controls/MANIFEST.json`.
