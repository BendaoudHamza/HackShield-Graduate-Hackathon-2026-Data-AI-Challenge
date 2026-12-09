# Guide de Soutenance — VeriClaim (Team Nexora-Ai)

## 1. Script de Demonstration (5 a 8 minutes)

1. **Lancer la plateforme unique (FastAPI + Next.js static export)** :
   ```bash
   uv run vericlaim serve-api
   ```
   Ouvrir `http://127.0.0.1:8000` (verifier le badge **FreeLLMAPI** dans le header si `freellmapi` tourne sur `:3001`, ou le mode deterministe offline).
2. **Cas 1 — Dossier complet (`CLM-DEMO-001` / `CLM-SYN-001`)** :
   - Montrer les 3 SVGs dans l'apercu client + le devis (`1850 EUR`, franchise `300 EUR`).
   - Executer le pipeline $\rightarrow$ decision `covered`, `route: automatic`, `eligible_amount_eur: 1550 EUR`, citations verifiees (`ev-*`, `C-01`, `C-05`).
3. **Cas 2 — Frontiere Arbitre Aveugle (Onglet 2)** :
   - Cliquer sur les badges `ev-*` et `C-*` pour surligner les preuves dans l'`EvidenceStore` et les clauses recuperees par Hybrid RAG.
   - Montrer que l'Arbitre ne recoit ni chemins de fichiers ni octets bruts (`tests/test_arbitrator_blind.py` le prouve meme lorsque le dossier brut est supprime).
4. **Cas 3 — Dossier incomplet (`CLM-SYN-002`) & Revue Fraude (`CLM-SYN-003`) + Exclusion (`CLM-SYN-004`)** :
   - `CLM-SYN-002` : devis manquant $\rightarrow$ `human_review`, `fraud_risk: unknown`, cite `C-03` (*absence de preuve $\neq$ fraude*).
   - `CLM-SYN-003` : devis date 7 jours avant l'incident (`2026-11-18 < 2026-11-25`) + ecart montant (`9800` vs `1850 EUR`) $\rightarrow$ `fraud_review`, `fraud_risk: high`, cite `C-01` & `C-04` sans accusation directe.
   - `CLM-SYN-004` : `mechanical_failure` $\rightarrow$ `not_covered` automatique avec citation `C-02` (exclusion pre-paiement).
   - Ouvrir **Onglet 3 (Portail Agent)** pour valider une revue humaine persistee dans SQLite.
5. **Cas 4 — Test Perturbe Live & Dashboard Evaluation (Onglet 4)** :
   - Appliquer une perturbation live (`Supprimer le devis`, `Corrupt image`, ou `Prompt injection`) et montrer l'etat d'erreur explicite (`extraction_failed`, `low_quality`) sans crash.
   - Lancer le **Benchmark Complet v2.0 (27 cas + OCR + RAG 25 clauses)** dans l'Onglet 4 et telecharger `eval_report.pdf`.

---

## 2. Reponses aux 5 Questions de Soutenance (`SUBMISSION.md`)

1. **Quelle partie est deterministe et quelle partie est probabiliste ?**
   - **Deterministe (100% code Python)** : ingestion et garde domaine (`auto`), controle qualite image (Laplacian/resolution/corruption), extraction EXIF, sniffing magic-byte PDF/TXT + sanitization anti-injection, BM25 + TF-IDF RRF, auditeur de coherence croisee, calculs d'indemnite (`montant - franchise`), validateur de citations a 3 niveaux, orchestrateur `asyncio.TaskGroup` et gestion des 5 `ErrorState`.
   - **Probabiliste (via `LiteLLM` / `FreeLLMAPI`)** : analyse Vision de photos reelles, transcription audio ASR, extraction semantique de PDF libres, signaux faibles narratifs bornes (`delta <= 0.15`), embedding dense optionnel RAG, arbitrage sur `EvidenceStore` et redaction de lettre — avec fallback deterministe si indisponible.

2. **Comment empechez-vous l'arbitre d'utiliser une piece brute ?**
   - Isolation structurelle par signature : `BlindArbitrator.arbitrate(evidence_store: EvidenceStore, clauses: list[PolicyClause])` n'accepte ni `ClaimBundle`, ni `Path`, ni octets de pieces jointes.
   - Prouve par test automatise (`test_blind_arbitrator_succeeds_when_raw_files_are_deleted` dans `tests/test_arbitrator_blind.py`).

3. **Comment detectez-vous une citation inventee ?**
   - `CitationValidator` (`src/vericlaim/arbitrator/citation_validator.py`) applique 3 niveaux :
     1. Schema Pydantic & presence obligatoire de citations `ev-*` et `C-*`.
     2. Integrite referentielle : chaque `ev-*` doit exister dans `evidence_store.evidence_ids()`, chaque `C-*` dans les clauses du contrat.
     3. Coherence mathematique/semantique (franchise exacte, clauses obligatoires `C-01`/`C-02`/`C-03`/`C-04`/`C-05`, interdiction des formulations accusatoires).
   - Tout echec declenche un retry avec feedback d'erreur ; apres epuisement des retries, le systeme emet `ErrorState.CITATION_INVALID` et bascule vers `human_review`.

4. **Quels cas doivent obligatoirement etre transmis a un humain ?**
   - Pieces justificatives manquantes ou insuffisantes (`C-03`, ex. `CLM-SYN-002`).
   - Contradictions materielles ou score de fraude >= `0.55` (`C-04`, ex. `CLM-SYN-003`, EXIF antidate, divergence audio, prompt injection).
   - Echec d'extraction / faible qualite / citation invalide (`invalid_input`, `low_quality`, `extraction_failed`, `citation_invalid`).

5. **Qu'avez-vous mesure, et quelles erreurs restent non mesurees ?**
   - **Mesure (mode deterministe offline v2.0, 27 cas : 4 `synthetic_dev` + 23 `held_out` / `ocr_scanned_pdf` / `perturbation` / `adversarial` / `borderline`)** :
     - `decision_accuracy = 1.0` (`100%`), `core_route_accuracy = 1.0` (`100%`), `route_accuracy = 0.9259` (incluant 2 cas limites FP/FN deliberes), `invalid_citation_rate = 0.0` (`0%`), `fraud_f1 = 0.8571` au seuil `0.55` (`TP=6, FP=1, FN=1, TN=19`), `ocr_scanned_pdf_pass_rate = 1.0`, `mean_field_exact_accuracy = 1.0`, RAG 25 clauses `Recall@4 = 1.0` (`Precision@4 = 0.4107`), `mean_latency_ms = 44.8 ms`, `p95_latency_ms = 73.92 ms`.
   - **Non mesure par defaut sans jeu externe** : precision Vision LLM sur les 13 945 photos reelles de VehiDE (non telechargees dans le depot ; script `vericlaim eval-vehide` fourni pour l'evaluer localement) et variabilite stochastique des modeles en ligne selon la disponibilite des fournisseurs gratuits.

---

## 3. Licences et Confidentialite

- **Donnees publiques du kit** : entierement synthetiques (`CLM-DEMO-001`, `CLM-SYN-001..004`), aucune donnee personnelle ni cle API commitee.
- **VehiDE** (si telecharge localement) : Apache 2.0 (`https://www.kaggle.com/datasets/hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection`).
- **FreeLLMAPI** (passerelle locale optionnelle) : licence MIT.
