# 6. Anomalies classées par gravité

Version auditée : `integration/deepvision` @ `2039a68`, le 11/12/2026, dans un environnement isolé :
- MongoDB dans un conteneur dédié (`127.0.0.1:27018`, base `deepvision_audit`) ;
- dossier d'upload temporaire ;
- API `backend.api.main:app`.

La base active n'a pas été touchée. Aucun import réel n'a été lancé.

Les scénarios S1 à S13 sont rejouables avec [`scripts/concurrency_audit.py`](scripts/concurrency_audit.py), qui refuse de tourner hors de la base isolée. Les sorties brutes sont dans [`scripts/concurrency_results.json`](scripts/concurrency_results.json).

Gravité :
- **Critique** : corrompt les données ou bloque un dossier sans issue.
- **Élevée** : contourne une règle métier ou de sécurité.
- **Moyenne** : robustesse ou exploitation.
- **Faible** : hygiène.

Responsable proposé : **Codex** pour le backend, **Ibtissam** pour le frontend et le multimodal.

## Synthèse

| ID | Gravité | Anomalie | Scénario | Responsable | État |
|---|---|---|---|---|---|
| QA-01 | Critique | Même pièce uploadée en parallèle : 8 copies, puis 40 preuves documentaires | S1, S1b | Codex | ouvert |
| QA-02 | Critique | Dossier figé en `processing` après un arrêt du serveur : 409 pour toujours | S4 | Codex | ouvert |
| QA-03 | Critique | Revue humaine sans contrôle d'état : dossier fantôme, override sans revue en attente, 4 décisions concurrentes acceptées | S7, S8, S9 | Codex | ouvert |
| QA-04 | Élevée | Retraitement non idempotent : relations, événements et résultats de tous les runs exposés ensemble | S3 | Codex (API), Ibtissam (graphe) | graphe corrigé, API ouverte |
| QA-05 | Élevée | Pièce orpheline (crash au milieu de `save_attachment`) : dossier en échec définitif | S5 | Codex | ouvert |
| QA-06 | Élevée | Demandes de pièces concurrentes : 3 erreurs 500 (`review_id` à la seconde) | S10 | Codex | ouvert |
| QA-07 | Élevée | CSRF sur le proxy de revue : un autre site pouvait faire poster une décision avec le jeton serveur | sécurité | Ibtissam | **corrigé** |
| QA-08 | Élevée | Upload accepté sur un dossier déjà décidé, sans retraitement ni signalement | S6 | Codex | ouvert |
| QA-09 | Moyenne | Aucune authentification sur la lecture, la création et le traitement des dossiers, ni sur les labs (coût OpenAI) | S12 | équipe | décision à prendre |
| QA-10 | Moyenne | Corps de requête lu entièrement en mémoire avant la vérification de taille ; aucune limite globale | S13 | Codex | ouvert |
| QA-11 | Moyenne | `/process` répond 202 mais traite de façon synchrone dans la requête : les délais client provoquent des relances (voir QA-04) | code | Codex | ouvert |
| QA-12 | Moyenne | Versions de `fraud_assessments` et de `letters` allouées sans nouvelle tentative : risque de 500 en concurrence | code | Codex | ouvert |
| QA-13 | Moyenne | Écriture finale de l'état après la décision, par verrou optimiste : un conflit laisse une décision écrite et un 500 | code | Codex | ouvert |
| QA-14 | Moyenne | État incohérent : dossier « Traité » encore présent dans la file de revue après une demande de pièces | S10, UI | Codex | ouvert |
| QA-15 | Faible | Liste des dossiers tronquée à 100 sans pagination | code | Codex, Ibtissam | ouvert |
| QA-16 | Faible | MongoDB sans authentification ni TLS (accepté en local : port lié à 127.0.0.1) | config | équipe | à documenter |
| QA-17 | Faible | `npm audit` et `pip-audit` non exécutés (pas d'accès réseau pendant l'audit) | outillage | équipe | à faire |
| A7 | Faible | OCR d'un scan : espaces supprimés dans la liste des zones (limite connue) | — | Ibtissam | documenté |

## Détail et reproduction

### QA-01. Upload concurrent de la même pièce (Critique)
- **Reproduire** : créer un dossier, puis envoyer 8 `POST /claims/{id}/attachments` simultanés avec `devis-demo.pdf`, puis lancer `POST /process`.
- **Observé** :
  - 8 réponses 201 ;
  - 8 documents `attachments` de même SHA-256, 8 identifiants liés au dossier, 8 fichiers sur disque ;
  - après traitement : **40 preuves documentaires** (5 par copie), état `completed`.
- **Cause** : l'index `attachments.sha256` n'est pas unique ; ni l'API ni `save_attachment` ne vérifient l'existence d'une pièce identique (`backend/persistence/client.py`, `backend/services/persistence.py:48`).
- **Attendu** : un index unique `(claim_id, sha256)`. Un doublon renvoie la pièce existante (200, idempotent) et supprime le fichier écrit en trop.
- **Test d'acceptation** : relancer S1. Résultat attendu : 1 document `attachments`, 1 identifiant lié, 1 fichier, codes `[201, 200×7]` (ou `409×7`).

### QA-02. Dossier figé en `processing` (Critique)
- **Reproduire** : un dossier en `processing` dont le processus est mort (S4 simule l'état laissé par un crash), puis 3 appels à `POST /process`.
- **Observé** : 409, 409, 409 ; l'état reste `processing` et le run reste `processing`. Aucune route de reprise, aucun délai d'expiration.
- **Cause** : `start_processing` refuse tout dossier `processing`, sans bail (`backend/services/persistence.py:24`). Le `except` de `ClaimProcessingService.process` ne s'exécute pas si le processus est tué.
- **Attendu** : ajouter un champ `lease_expires_at`. `start_processing` accepte un dossier `processing` dont le bail est expiré, et le run orphelin passe en `failed`, avec un événement `coordinator failed`.
- **Test d'acceptation** : relancer S4 avec un bail expiré. Résultat attendu : 202, et l'ancien run en `failed`.

### QA-03. Revue humaine sans contrôle d'état (Critique)
- **Reproduire** :
  - S7 : `request-documents` puis `decision` sur un identifiant qui n'existe pas ;
  - S8 : `decision` sur un dossier `completed` sans revue en attente ;
  - S9 : 4 `decision` simultanées sur le même dossier.
- **Observé** :
  - S7 : 200 et 200 ; 3 revues, 1 décision et 1 lettre écrites pour un dossier fantôme, visibles dans l'historique de la page Revue ;
  - S8 : 200 ; une nouvelle version de décision est créée sans revue en attente ;
  - S9 : `[200, 200, 200, 200]` ; 4 revues terminées, 4 décisions et 4 lettres supplémentaires.
- **Cause** : `submit_human_decision` et `request_documents` (`backend/api/main.py:360` et `:387`) ne vérifient ni l'existence du dossier, ni la présence d'une revue en attente. Ils écrivent en plusieurs étapes non atomiques.
- **Attendu** :
  - 404 si le dossier n'existe pas ;
  - 409 si aucune revue n'est `pending` ;
  - la revue en attente est prise de façon atomique (`find_one_and_update({claim_id, status: "pending"} → "in_progress")`) avant toute écriture, pour qu'un seul réviseur gagne.
- **Test d'acceptation** : S7 renvoie 404 sans écriture ; S8 renvoie 409 ; S9 donne exactement un 200 et trois 409.

### QA-04. Retraitement non idempotent (Élevée)
- **Reproduire** : traiter un dossier, puis rappeler `/process`, comme le ferait un client dont la réponse s'est perdue.
- **Observé** : 202 ; décisions 1 → 2 ; relations 2 → 4 ; événements 14 → 28 ; résultats 4 → 8 ; lettres et évaluations de fraude 1 → 2. `GET /relations` renvoie les relations de **tous** les runs : le graphe affichait chaque lien en double.
- **Correctif fait (Ibtissam)** : le graphe dédoublonne les relations par `(source, type, cible)` (`frontend/src/lib/evidence-graph.ts`). Testé par Playwright, et vérifié en direct : 9 → 7 liens.
- **Attendu côté API** :
  - `relations`, `events` et `results` filtrés sur le dernier run terminé, avec un paramètre `?run_id=` pour l'historique ;
  - en option, un en-tête `Idempotency-Key` sur `/process`.
- **Impact démo** : relancer `/process` sur les 4 dossiers avant la démo (anomalie A6) doublait les liens. Ce n'est plus visible dans le graphe ; les compteurs d'événements du Centre de contrôle restent cumulés.

### QA-05. Pièce orpheline (Élevée)
- **Reproduire** : S5. Le document `attachments` est inséré, mais l'ajout de son identifiant dans `claims.attachment_ids` n'a pas lieu (crash entre les deux écritures de `save_attachment`).
- **Observé** : `/process` renvoie 422 « Les métadonnées des pièces ne correspondent pas à l'inventaire du dossier » ; l'état passe à `failed`. Toute relance renvoie encore 422. `/artifacts` liste la pièce orpheline. Aucune route de réparation n'existe.
- **Attendu** : une seule source de vérité. Par exemple, l'inventaire est dérivé de la collection `attachments`, ou bien le lien est écrit d'abord avec un état `pending` et réconcilié ensuite. MongoDB tourne sans replica set (`docker-compose.yml`), donc les transactions multi-documents ne sont pas disponibles : il faut un ordre d'écriture idempotent.

### QA-06. Demandes de pièces concurrentes : erreurs 500 (Élevée)
- **Reproduire** : S10, soit 4 `request-documents` simultanés.
- **Observé** : `[200, 500, 500, 500]`, avec `DuplicateKeyError` sur `review_id = rev-queue-<claim>-<timestamp en secondes>` (`backend/services/persistence.py:163`).
- **Attendu** : un `review_id` en uuid, et un index unique partiel `{claim_id: 1}` avec le filtre `status: "pending"`. Un doublon renvoie la revue existante.

### QA-07. CSRF sur le proxy de revue (Élevée, corrigée)
- **Reproduire (avant correctif)** : `curl -X POST http://localhost:3001/api/v1/reviews/<id>/request-documents -H "Origin: http://site-malveillant.test" -H "Content-Type: text/plain" --data '{"reason":"x"}'`.
- **Observé avant** : 200. Le proxy ajoute lui-même le jeton : une page d'un autre site, ouverte par le réviseur, pouvait poster une décision sans requête préalable CORS.
- **Correctif (Ibtissam)** : `frontend/src/app/api/v1/reviews/[...path]/route.ts`.
  - Un POST de revue est refusé (403) si `Sec-Fetch-Site` indique un autre site ou si `Origin` ne correspond pas à l'hôte.
  - Il est refusé (415) si le corps n'est pas `application/json`.
  - Un test Playwright couvre ces cas ; le parcours normal passe toujours. Contre-vérification en direct : 403 et 403.

### QA-08. Upload sur un dossier déjà décidé (Élevée)
- **Observé (S6)** : 201. L'état reste `completed` et la décision ne tient pas compte de la nouvelle pièce, sans que rien ne le signale.
- **Attendu** : 409 si le dossier est `processing` ou décidé. Sinon, le dossier passe à un état « à retraiter », visible dans l'interface.

### QA-09. Surface sans authentification (Moyenne)
- **Observé (S12)** :
  - `GET /claims` : 200, tous les dossiers lisibles ;
  - `POST /multimodal/analyze/document` : 200 sans jeton ;
  - seules les routes de revue exigent le jeton (401).
- **Lecture** : acceptable pour un prototype local avec des données synthétiques, mais ce point doit être dit au jury. En production, il faut une authentification (OIDC) et des droits par dossier (OWASP API1 et API2), ainsi qu'une limitation de débit sur les labs (OWASP API4 : consommation de ressources, coût OpenAI).

### QA-10. Corps lu en mémoire avant le contrôle de taille (Moyenne)
- **Observé (S13)** : 40 Mo envoyés → 413, mais seulement après la lecture complète du corps (`bytes` dans `upload_attachment`, `request.body()` dans `/multimodal/analyze`).
- **Attendu** : une limite de corps au niveau du serveur ou du proxy (25 Mo), et une lecture en flux qui s'arrête au-delà de la limite.

### QA-11 à QA-17 (Moyenne et Faible)
- **QA-11** : `process_claim` attend la fin du graphe complet ; avec la vision réelle, la première exécution a pris 58 s. Recommandation : file de tâches, 202 immédiat, puis interrogation de `/status`.
- **QA-12** : `save_fraud_assessment` et `save_letter` lisent la dernière version puis insèrent `version + 1` sans nouvelle tentative ; seul `append_decision` réessaie.
- **QA-13** : dans `process`, `claims.update(..., current["version"])` vient après `append_decision`. En cas de conflit, la décision est écrite, l'état n'est pas mis à jour, et le `except` peut lui-même lever `OptimisticLockError`.
- **QA-14** : `request_documents` ouvre une revue sans changer l'état du dossier. La file affiche un dossier « Traité » en « Revue humaine ».
- **QA-15** : `MongoRepository.list(limit=100)` ; la liste et le Centre de contrôle tronquent sans le signaler.
- **QA-16** : `mongod --bind_ip_all` dans le conteneur, mais le port n'est publié que sur 127.0.0.1. En production : authentification, TLS, utilisateur à moindre privilège.
- **QA-17** : à exécuter avant la remise, avec le réseau : `npm audit --omit=dev` et `pip-audit`.
