# 7. Contre-expertise des corrections de Codex

## Constat préalable
Le 11/12/2026 à 17 h, **aucune correction de Codex n'est publiée**. Le message de Douaa mentionne un nouvel importeur, avec 9 tests dédiés et 18 tests de non-régression. Pourtant, `git fetch` sur `origin` ne montre aucune branche ni aucun commit d'importeur : les branches sont `integration/deepvision` @ `2039a68`, `feature/douaa-*`, `feature/ibtissam-multimodal` et `main`. Le code de 2039a68 ne contient aucun module d'import.

La contre-expertise porte donc sur **les problèmes que ces corrections doivent régler**, que l'audit a confirmés sur 2039a68. Elle fixe aussi les **critères d'acceptation** à exiger. Elle sera rejouée dès que le SHA de Codex sera publié.

## Critères d'acceptation à exiger

| Problème | Ce que la correction doit garantir | Comment le vérifier |
|---|---|---|
| Doublons d'upload (QA-01) | Index unique `(claim_id, sha256)` créé par `ensure_indexes`. Le doublon renvoie la pièce existante (200) ou 409, sans laisser de fichier en trop sur disque. Les bases existantes sont migrées : des doublons déjà présents empêcheraient la création de l'index unique. | S1 : 1 pièce, 1 identifiant, 1 fichier ; S1b : 5 preuves documentaires (et non 40) |
| Importeur concurrent | Clé d'idempotence par élément importé ; la reprise après une coupure ne double rien ; aucun `find` puis `insert` non protégé | lancer 2 importeurs en parallèle sur le même lot dans une base isolée : comptes identiques à un seul import |
| Réponse perdue (QA-04) | `/process` rejoué est sans effet (même run) ou crée un run sans doublon visible dans l'API | S3 : `GET /relations` et `/events` inchangés ou filtrés sur le dernier run |
| Serveur interrompu (QA-02) | Bail `lease_expires_at` ; reprise après expiration ; le run orphelin passe en `failed` | S4 : 202 après expiration du bail |
| Lien de pièce absent (QA-05) | Écritures idempotentes et ordonnées, ou réconciliation automatique ; aucun dossier en `failed` définitif | S5 : traitement réussi, ou réparation documentée |
| Revue (QA-03, QA-06) | 404 si le dossier est inconnu ; 409 sans revue en attente ; prise atomique de la revue ; `review_id` en uuid | S7 à S10 : 404, 409, puis exactement un 200 en concurrence, sans 500 |
| Non-régression | 165 tests backend, 58 Playwright, et les 4 dossiers officiels toujours conformes à 100 % | `pytest -q`, `npx playwright test`, `GET /evaluation/metrics` |

## Pièges que les tests habituels risquent de manquer
1. **Un test séquentiel ne prouve rien sur la concurrence.** Il faut des requêtes réellement parallèles (`asyncio.gather` ou plusieurs processus), comme dans `scripts/concurrency_audit.py`.
2. **Ajouter un index unique sur une base existante qui contient déjà des doublons échoue** au démarrage (`ensure_indexes`). Il faut une migration de nettoyage avant.
3. **MongoDB tourne sans replica set** : `start_session().start_transaction()` échoue. Une correction fondée sur les transactions ne marchera pas avec le `docker-compose.yml` actuel.
4. **Le fichier est écrit sur disque avant l'insertion en base.** Si l'insertion échoue pour cause de doublon, il faut supprimer le fichier (c'est déjà fait pour les exceptions génériques dans `upload_attachment`).
5. **Le doublon peut arriver « au même moment ».** Un contrôle `find_one` avant `insert_one` laisse passer les requêtes parallèles ; seul un index unique fait foi.
6. **Le SVG est rasterisé.** Le SHA-256 stocké est celui du PNG produit, pas celui du fichier envoyé. Deux envois du même SVG donnent le même PNG (rendu déterministe), mais l'unicité doit porter sur le SHA du contenu stocké.

## Procédure de contre-expertise (dès que le SHA est publié)
```powershell
git fetch origin
git worktree add ..\repo-codex <sha>
# MongoDB isolé, jamais la base active
docker run -d --name deepvision-audit-mongo -p 127.0.0.1:27018:27017 mongo:8.0
# API avec MONGODB_URI=mongodb://127.0.0.1:27018 et MONGODB_DB=deepvision_audit, puis :
python -I -X utf8 docs\multimodal\audit-qa\scripts\concurrency_audit.py http://127.0.0.1:8000 livrables\demo-pack <REVIEW_API_TOKEN>
```
