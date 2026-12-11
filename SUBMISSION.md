# Checklist de rendu — Équipe CTRLC_CTRLV (VeriClaim)

## À remettre

- [x] **Dépôt lisible avec instructions d'installation** : voir [README.md](README.md) (installation Python/venv + frontend React/Vite, commandes de test et lancement).
- [x] **Prototype exécutable sur au moins un dossier complet** : `run_demo.py --offline`, API FastAPI (`backend/main.py`) et tableau de bord React AXA (`frontend/`) exécutables sur `CLM-DEMO-001`, les 4 cas synthétiques, 18 cas limites (`data/edge-cases/`) et des dossiers uploadés (photo + PDF + audio).
- [x] **Schéma ou contrat de l'`EvidenceStore`** : modèles Pydantic (`src/vericlaim/schemas.py`) synchronisés avec [contracts/evidence-store.schema.json](contracts/evidence-store.schema.json) et vérifiés par test automatisé (`test_store_schema_matches_published_contract`).
- [x] **Au moins une décision avec citations vérifiables** : [results/example-decision.json](results/example-decision.json) et [results/example-evidence-store.json](results/example-evidence-store.json) — **100 %** des citations résolues (`0 %` d'hallucination).
- [x] **Score de fraude et explication des signaux** : `src/vericlaim/fraud.py` (contradictions temporelles, écarts de montant, cohérence photo/devis, recoupement audio, sans accusation automatique).
- [x] **Cas d'erreur ou de revue humaine** : `CLM-SYN-002` (pièce manquante → `human_review`), `CLM-SYN-003` (contradictions → `fraud_review`), perturbations (fichier manquant, image floue, injection PDF, citation inventée, panne modèle 503) et **File de revue humaine** persistée en SQLite.
- [x] **Évaluation avec protocole et chiffres** : [results/evaluation-report.md](results/evaluation-report.md), [reports/evaluation_summary.md](reports/evaluation_summary.md) et benchmark photos réelles **VehiDE** ([results/vehide-benchmark.md](results/vehide-benchmark.md)) — **70 tests `pytest` hors ligne réussis**. Le test Gemini en ligne du 11 décembre a rencontré une erreur HTTP 503. Le dossier a été orienté en revue humaine sans paiement.
- [x] **Limites, coût, latence et risques** : documentés dans [ARCHITECTURE.md](ARCHITECTURE.md) et [results/evaluation-report.md](results/evaluation-report.md) (latence moyenne offline `7,55 ms` / p95 `11,46 ms` ; coût `0 USD` hors ligne, ~`$0,0005` à `$0,002`/dossier en mode Gemini ; faux positifs documentés sur `EDGE-004`, `EDGE-007` et `legitimate-oem-repair`).
- [x] **Présentation de 5 à 8 minutes** : [VeriClaim_Demonstration.pptx](VeriClaim_Demonstration.pptx) prêt pour la soutenance.
- [x] **Aucune donnée personnelle ni secret dans le dépôt** : `.env`, `data/vehide/` et les notes locales sont exclus par `.gitignore` ; seules des données synthétiques et des métriques agrégées sont publiées.

## Format de démonstration (5–8 min)

1. Présenter le dossier entrant (`CLM-SYN-001` : formulaire + image + devis 1 850 EUR).
2. Montrer les sorties des spécialistes (vue comparative **Déclaré vs Extrait**).
3. Montrer l'`EvidenceStore` et les identifiants de preuves (`ev-...`, `C-01`, `C-05`).
4. Afficher la décision (`covered`, `1 550 EUR`), les citations cliquables, le score de fraude (`0.08`) et la lettre client.
5. Exécuter un cas dégradé (perturbation *pièce manquante* ou `CLM-SYN-003` fraude `0.88`) et montrer la **File de revue humaine** SQLite + le **Tableau de bord d'évaluation** (dont les résultats sur 28 photos réelles **VehiDE**).

## Réponses préparées aux questions de soutenance

- **Quelle partie est déterministe et quelle partie est probabiliste ?**
  - *Déterministe (code Python)* : validation d'entrée, graphe d'orchestration et retries, parsing des champs structurés, règles d'applicabilité contractuelle (priorité Avenant > Exclusion > Couverture), calcul final du montant (`devis - franchise`), validateur de citations et garde-fous de routage humain/fraude.
  - *Probabiliste (modèles IA)* : extraction vision sur photos réelles (Gemini Vision), transcription audio (Whisper/Gemini), classification Zero-Shot (`facebook/bart-large-mnli`, optionnel), classement neuronal des clauses (`SentenceTransformer` + `CrossEncoder`, optionnel), rédaction de l'explication et de la lettre par l'arbitre Gemini.
- **Comment empêchez-vous l'arbitre d'utiliser une pièce brute ?**
  - Frontière de type stricte : la fonction d'arbitrage (`src/vericlaim/arbiter.py`) n'accepte que l'objet `EvidenceStore` typé Pydantic (aucun chemin de fichier, aucun binaire image/PDF/audio). Validé par le test automatisé `test_blind_arbiter_runs_without_raw_files` et `test_pdf_boundary_contains_only_extracted_fields`.
- **Comment détectez-vous une citation inventée ?**
  - `validate_citations` compare chaque identifiant cité par l'arbitre à `evidence_store.valid_citation_ids()`. Toute citation absente déclenche un rejet explicite (`citation_invalid`), jusqu'à 3 tentatives bornées de régénération, puis un transfert obligatoire en `human_review`.
- **Quels cas doivent obligatoirement être transmis à un humain ?**
  - Pièce justificative manquante ou illisible/floue (`C-03`), contradictions matérielles / risque fraude élevé (`C-04`, jamais d'accusation automatique), dossier hors domaine, échec d'extraction ou panne modèle (503), ou citation invalide après retries.
- **Qu'avez-vous mesuré, et quelles erreurs restent non mesurées ?**
  - *Mesuré* : 4 cas synthétiques (100 % exactitude/routage/citations), 18 cas limites étendus (94,4 % décision, 88,9 % routage, 0 fausse acceptation), 8 perturbations, 5 tests de robustesse (dont injection PDF), et 28 photos réelles **VehiDE** (100 % détection dommage, 96,4 % zone, 67,9 % gravité 3 classes / 85,7 % à ±1 niveau).
  - *Non mesuré / limites* : pas de jeu réel de 200 sinistres assurés confidentiels, pas de calibration statistique de la fraude sur un grand volume réel FNOL (d'où les faux positifs documentés `EDGE-004` / `EDGE-007`), et latence mesurée en local sur une seule machine.
