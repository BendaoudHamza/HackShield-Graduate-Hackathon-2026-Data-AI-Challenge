# Matrice de conformité AXA HackShield

Cette matrice distingue ce qui est réellement implémenté de ce qui reste prévu. Elle sera mise à jour avec les preuves de test et métriques obtenues.

| Exigence officielle | Module ou livrable | Vérification | État |
| --- | --- | --- | --- |
| Valider un dossier entrant | `backend/api`, `backend/security/uploads.py` | schémas, magic bytes, taille, hash | implémenté |
| Au moins deux modalités | agents Ibtissam vers `SpecialistAgent` | tests d’intégration multimodale | prévu |
| EvidenceStore structuré | `backend/evidence/models.py` | échantillon officiel + JSON Schema | implémenté |
| Identifiants de preuve valides et uniques | modèles Pydantic | tests doublon et pattern | implémenté |
| RAG contractuel avec citations | `backend/rag` | BM25, RRF et smoke embeddings | implémenté avec fallback déterministe |
| Citation inexistante rejetée | `backend/evidence/validators.py` | tests citation inventée | implémenté niveaux 1 et provenance initiale |
| Pertinence des citations | `validate_decision_citations` | citation absente d’une assertion rejetée | contrôle structurel déterministe implémenté ; contrôle sémantique prévu |
| Score de fraude explicable | `backend/fraud` | seuils absolus/relatifs, contributions | implémenté et persisté |
| Contradictions multimodales | `backend/coherence` + relations | dates, montants, manquants | implémenté |
| Arbitre aveugle | `ArbiterInput`, `DeterministicBlindArbiter` | rejet des pièces et décision 4 cas | implémenté |
| Décision ou revue humaine | modèles décision/revue + API | file protégée et historique séparé | implémenté |
| Projet de lettre | `backend/letter` | génération et persistance versionnée | implémenté |
| États d’échec observables | `AgentError`, `AgentResult`, `AgentEvent` | persistance par run | implémenté |
| API versionnée | `backend/api/main.py` | test OpenAPI | 1.1.0 compatible, 0 route 501 |
| Evidence Graph | `EvidenceRelation`, route `/relations` | test contrat puis affichage React Flow | contrat implémenté |
| Revue humaine auditée | `ReviewRecord`, routes `/reviews` | token, identité, file/historique | implémenté prototype |
| Protection contre injection | `backend/security/prompts.py` | données non fiables délimitées | implémenté |
| Intégrité SHA-256 | `AttachmentRef.sha256`, upload | test stockage et métadonnées | implémenté |
| Quatre cas officiels | `data/synthetic-dataset` | évaluation sans lecture des labels en inférence | implémenté dans le graphe synthétique et testé |
| Cas perturbé | tests core + audit Antigravity | pièce manquante/date/citation | implémenté, un positif Firewall volontairement plus strict |
| Latence, p95, coût, échecs | `AgentMetrics`, `/evaluation/metrics`, cost tracker | métriques runtime | implémenté |
| Installation reproductible | `pyproject.toml` | environnement Python 3.12 | fondation implémentée |
| Persistance documentaire | `backend/persistence`, MongoDB Compose | connexion, CRUD, redémarrage, index | implémenté et testé sur instance réelle |
| Écritures concurrentes | repository avec champ `version` | deux mises à jour simultanées | implémenté |
| Historique des décisions | collection `decisions` versionnée | insertions successives | implémenté |
| Événements LangGraph | collections `agent_runs` et `agent_events` | événement append-only par `run_id` | graphe synthétique et persistance branchés |
| Aucune donnée réelle ou secret | `.gitignore`, `.env.example` | audit Git et sécurité | contrôles initiaux |

## Alignement avec la grille du jury

- **Fonctionnement et complétude (25)** : priorité aux quatre cas exécutables et aux erreurs contrôlées.
- **Multimodal (20)** : intégration des agents d’Ibtissam via le contrat commun, sans duplication.
- **Fraude et décision (15)** : règles explicables avant tout ML non justifié.
- **Évaluation (15)** : labels officiels réservés aux tests et jeu indépendant documenté.
- **Traçabilité (10)** : EvidenceStore, relations, arbitre aveugle et Citation Firewall.
- **Code et documentation (10)** : modules typés, OpenAPI et tests reproductibles.
- **Présentation (5)** : scénario normal, ambigu et perturbé avec limites visibles.
