# 5. Audit de sécurité (référence OWASP Top 10 2021 et OWASP API Security Top 10 2023)

Périmètre : `2039a68`, plus les correctifs frontend de cet audit. Tests réalisés sur l'environnement isolé uniquement.

| Thème | Constat | Gravité | Référence OWASP | Recommandation |
|---|---|---|---|---|
| Authentification | Seules les routes `/reviews/*` exigent un jeton (`x-review-token`, comparé en temps constant avec `secrets.compare_digest`). Lecture, création et traitement des dossiers, ainsi que les labs, sont ouverts. | Moyenne (prototype local) | API2, A07 | OIDC + session côté Next ; jeton de service entre Next et l'API |
| Autorisations | Aucun contrôle par dossier : tout client lit tous les dossiers (`GET /claims`, `/evidence`, `/decision`). | Moyenne | API1 (BOLA), A01 | propriétaire et rôle par dossier ; filtrer les listes |
| Revue humaine | Le jeton n'atteint jamais le navigateur et l'identité est imposée côté serveur. **CSRF trouvé puis corrigé** (QA-07). Absence de contrôle d'état côté API (QA-03). | Élevée → corrigée (CSRF) ; Critique (QA-03) | A01, API5 | QA-03 côté backend |
| Gestion des tokens | Le jeton de revue est statique et partagé, dans `.env` et `.env.local` (fichiers ignorés par git). Aucun secret trouvé dans les fichiers suivis : les seules occurrences sont des exemples factices (`.env.example`, documentation, tests). | Faible | A02, A05 | rotation ; jeton par réviseur ou signé (JWT court) |
| Protection des API | CORS limité à une liste d'origines ; en-têtes `nosniff`, `X-Frame-Options: DENY` et `Referrer-Policy` sur le frontend. Ni rate limit ni quota sur les labs, qui appellent OpenAI. | Moyenne | API4, API6 | limite par IP et par jeton ; budget OpenAI plafonné |
| Validation des fichiers | Liste blanche d'extensions, une seule extension autorisée, signature binaire vérifiée, taille limitée par type, nom de fichier contrôlé, stockage sous un uuid hors de la racine web. SVG nettoyé puis **rasterisé** (aucun SVG actif n'est conservé). SHA-256 revérifié avant traitement. | ✅ bon | A03, A04 | limite de corps avant lecture (QA-10) ; analyse antivirus en production |
| Upload concurrent | Doublons (QA-01) ; upload accepté sur un dossier décidé (QA-08). | Critique, Élevée | API6 (flux métier) | unicité `(claim_id, sha256)`, contrôle d'état |
| Validation des entrées | `claim_id` contraint par regex sur toutes les routes ; corps validés par Pydantic ; identifiants de dossier hostiles (`..%2F`) → 404, vérifié. `form_data` libre mais jamais interprété comme requête Mongo. | ✅ bon | A03 | schéma strict pour `form_data` |
| MongoDB | Sans authentification ni TLS ; port publié sur 127.0.0.1 uniquement ; pas de replica set, donc pas de transaction. | Faible (local) | A05 | authentification, TLS, utilisateur à moindre privilège, replica set |
| Gestion des secrets | `.env` lu sans être injecté dans l'environnement du processus (`common/env.py`) ; `SecretStr` pour l'URI MongoDB ; aucun `print` ni log de clé (recherche sur `backend/`). | ✅ bon | A02 | coffre-fort de secrets en production |
| Erreurs et logs | Un 500 renvoie « Internal Server Error » sans trace au client. La trace complète part dans les logs serveur, avec les identifiants de dossier : c'est acceptable, et aucun secret n'y apparaît. Les messages 4xx sont explicites sans fuite. | Faible | A09 | journal structuré ; corrélation par `run_id` ; collection `audit_logs` (créée, mais pas encore alimentée) |
| Dépendances | Versions épinglées par plage (`pyproject.toml`) et `package-lock.json`. `npm audit` impossible pendant l'audit (pas de réseau). | Faible | A06 | `npm audit --omit=dev`, `pip-audit` avant la remise |
| Déni de service | Corps lu entièrement avant la vérification de taille (QA-10) ; traitement synchrone long dans la requête (QA-11). | Moyenne | API4 | limite de corps ; file de tâches |

## Correctif appliqué : CSRF sur le proxy de revue
`frontend/src/app/api/v1/reviews/[...path]/route.ts`. Un POST est refusé :
- en **403** si `Sec-Fetch-Site` vaut `cross-site` ou `same-site`, ou si l'en-tête `Origin` ne correspond pas à l'hôte ;
- en **415** si le `Content-Type` n'est pas `application/json`. Cela force une requête préalable CORS pour toute requête venant d'un autre site.

Le parcours normal (fetch de même origine en JSON) fonctionne toujours. Couvert par un test Playwright.

## Non-négociables respectés
- Aucune donnée personnelle réelle : les dossiers et pièces de test sont synthétiques.
- Aucune détection de fraude affirmée ni d'analyse vocale émotionnelle.
- Aucune clé dans le dépôt.
