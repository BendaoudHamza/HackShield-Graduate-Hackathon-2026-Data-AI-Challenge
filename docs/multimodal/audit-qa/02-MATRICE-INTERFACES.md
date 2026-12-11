# 2. Matrice de tests des 10 interfaces

Sources de vérification :
- **E2E** : la suite Playwright de `frontend/e2e/app.spec.ts`, avec une API simulée par des fixtures. **58 tests sur 58 passent**, sur desktop et mobile, dont 2 tests ajoutés par cet audit.
- **Réel** : un parcours dans le navigateur sur l'API d'audit isolée (vraie base MongoDB, 15 dossiers).

Légende : ✅ validé · ⚠️ validé, avec une anomalie listée · — non applicable.

| # | Interface | Route | Navigation et affichage | Interactions et formulaires | Erreurs (404, API absente) | Réel | Remarques |
|---|---|---|---|---|---|---|---|
| 1 | Dashboard | `/` | ✅ E2E, sans débordement mobile | ✅ liens vers déclaration et labs | ✅ « API non démarrée », « serveur injoignable » | ✅ | état des 11 briques affiché à partir de `/capabilities` |
| 2 | Gestion des sinistres | `/claims`, `/claims/new` | ✅ | ✅ champs obligatoires, pièce refusée, envoi complet (création, upload binaire, traitement) | ✅ | ⚠️ | liste tronquée à 100 (QA-15) ; aucun garde-fou contre le double envoi d'une même pièce (QA-01) |
| 3 | Détail du dossier | `/claims/[id]`, `/claims/[id]/decision` | ✅ | ✅ graphe : sélection d'un nœud, liste textuelle, affichage des preuves non reliées | ✅ dossier inconnu : 404 explicite | ✅ | liens en double après retraitement : **corrigé** (QA-04) ; citation inventée signalée |
| 4 | Laboratoire Vision | `/lab/vision` | ✅ | ✅ upload, aperçu, verdict à unanimité | ✅ type refusé (415) | ✅ | lab sans authentification (QA-09) |
| 5 | Laboratoire OCR | `/lab/document` | ✅ | ✅ PDF texte et PDF scanné | ✅ | ✅ | espaces supprimés dans les zones d'un scan (A7) |
| 6 | Laboratoire Audio | `/lab/audio` | ✅ | ✅ segments horodatés, date et montant cités | ✅ | ✅ | aucune analyse de l'émotion ou du mensonge, et c'est affiché |
| 7 | Revue humaine | `/review` | ✅ revues fraude en tête | ✅ demande de pièces, décision ; jeton absent : actions désactivées | ✅ « non configuré » | ⚠️ | dossier fantôme dans l'historique et dossier « Traité » dans la file (QA-03, QA-14) ; CSRF **corrigé** (QA-07) |
| 8 | Détection de fraude | `/fraud` | ✅ | ✅ choix du dossier, signaux et preuves | ✅ « non évaluable » et « non évalué » distingués | ✅ | jamais présenté comme « fraude confirmée » (vérifié par test) |
| 9 | Centre multi-agents | `/command` | ✅ | ✅ rafraîchi toutes les 3 s, chronologie par run | ✅ agents silencieux affichés comme tels | ⚠️ | compteurs cumulés sur tous les runs (QA-04) |
| 10 | Analytics et évaluation | `/lab/evaluation` | ✅ | ✅ métriques recalculées, OCR, VehiDE | ✅ | ✅ | 100 % décisions, routage et citations, sur 4 dossiers |

## Vérifications transverses
- **Accessibilité de base** : les tables du graphe et des liens ont un nom accessible ; le graphe a une version texte.
- **Erreurs JavaScript** : aucune erreur de page dans les tests E2E (`trackPageErrors`). Les erreurs réseau 500 relevées dans la console pendant l'audit viennent des scénarios S10 (backend), pas du frontend.
- **Mobile** (375 px) : aucun défilement horizontal sur les pages testées.

## Tests ajoutés par l'audit
1. `proxy de revue : requêtes d'un autre site et corps non JSON refusés (CSRF)`.
2. `dossier retraité : une relation répétée par un second run n'est affichée qu'une fois`.
