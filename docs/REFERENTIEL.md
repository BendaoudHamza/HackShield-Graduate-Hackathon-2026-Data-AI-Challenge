# Référentiel des consignes de l'organisateur

Ce fichier rassemble **toutes les consignes officielles** de HackShield E2, track Data & IA (VeriClaim). Il sert de checklist à relire **à chaque étape** avant de valider un travail.

Sources : e-mail de l'organisateur du 9 décembre 2026 (13:28), `README.md`, `BRIEF.md`, `ARCHITECTURE.md`, `DATASETS.md`, `EVALUATION.md`, `EVALUATOR_GUIDE.md`, `RESULTS_EXPECTATIONS.md`, `SUBMISSION.md`, la fiche projet `.docx` et `data/synthetic-dataset/`.

> En cas de contradiction, **l'e-mail de l'organisateur prime sur le README** (confirmé par l'organisateur).

---

## 1. Rendu et calendrier (e-mail de l'organisateur)

| # | Consigne | Vérifié |
| --- | --- | --- |
| R1 | **Date limite : 11 décembre 2026 à minuit.** Tout doit être poussé avant cette heure. | [ ] |
| R2 | Travailler dans **un fork** de `BendaoudHamza/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge` (un seul fork par groupe). Fork : `ayachmerouane/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge`. | [x] |
| R3 | Créer la branche **`BRANCH_<Nom-équipe>`** avec le nom **exact** de l'inscription, espaces remplacés par des tirets (ex. `BRANCH_Data-Wizards`). | [x] |
| R4 | Pousser **tout le code et les fichiers utiles** sur cette branche. C'est le nom de branche qui identifie le groupe. | [x] |
| R5 | **Ne jamais pousser dans le dépôt central** et ne pas demander d'accès en écriture. Ignorer la partie du README et de `COLLABORATION.md` qui en parle. | [x] |
| R6 | Les autres membres du groupe peuvent être ajoutés comme collaborateurs du fork (Settings → Collaborators). | [ ] |
| R7 | Livrables obligatoires : **README**, **résultats des tests sur les cas synthétiques**, **rapport PDF**, et le code. | [x] |
| R8 | Contact pour toute question : `axahackshield.hackthon@axa.com`. | — |

Nom de l'équipe : **Netro** → branche finale : `BRANCH_Netro`

---

## 2. Règles non négociables (README, ARCHITECTURE)

| # | Règle | Vérifié |
| --- | --- | --- |
| N1 | Uniquement des **données synthétiques** : aucune donnée personnelle réelle (nom, immatriculation, adresse, signature). | [x] |
| N2 | **L'arbitre ne lit que l'EvidenceStore**, jamais les pièces brutes. Test minimal : exécuter l'arbitre avec les pièces brutes indisponibles. | [x] |
| N3 | Toute affirmation de décision cite un **`evidence_id` qui existe**. | [x] |
| N4 | Une **sortie invalide est rejetée explicitement** et reste observable (journalisée, régénérée). | [x] |
| N5 | Les **secrets** restent dans un `.env` local, jamais commité (seul `.env.example` est versionné). | [x] |
| N6 | Le **coordinateur est du code** : un LLM ne décide pas dynamiquement quelles étapes de contrôle exécuter. | [x] |
| N7 | Un **score de fraude n'est jamais présenté comme une preuve** ni comme une certitude (clause C-04). | [x] |
| N8 | Pas de dataset dont la licence interdit la redistribution, et pas d'images VehiDE ou CarDD commitées. Citer la licence de chaque dataset externe utilisé. | [x] |
| N9 | Aucune affirmation de décision d'assurance réelle : c'est un prototype. | [x] |

---

## 3. Fonctions minimales du prototype (README, « Travail demandé »)

| # | Le prototype doit… | Vérifié |
| --- | --- | --- |
| F1 | recevoir et **valider** un dossier de sinistre ; | [x] |
| F2 | analyser **au moins deux modalités** (ex. formulaire + image, formulaire + document) ; | [x] |
| F3 | produire des conclusions structurées dans l'**EvidenceStore** (conforme à `contracts/evidence-store.schema.json`) ; | [x] |
| F4 | rechercher les **clauses du contrat** pertinentes et citer les preuves ; | [x] |
| F5 | calculer un **score de risque de fraude** avec des signaux explicables ; | [x] |
| F6 | **décider** ou orienter vers une **revue humaine** ; | [x] |
| F7 | gérer au moins **un fichier manquant, une information contradictoire ou une sortie invalide** ; | [x] |
| F8 | fournir une **démonstration, des tests et des mesures** ; | [x] |
| F9 | documenter les **choix techniques, les limites, la latence et le coût estimé**. | [x] |
| F10 | (souhaité) produire un **projet de lettre** de sortie. | [x] |

Niveau visé : **avancé** (BRIEF.md), en plus de tout le niveau intermédiaire :

| # | Élément du niveau avancé | Vérifié |
| --- | --- | --- |
| A1 | **Chaîne multimodale** : images + formulaire + devis (audio optionnel), conflits entre modalités détectés | [x] |
| A2 | **Orchestration parallèle** des agents spécialistes (coordinateur = code) | [x] |
| A3 | **Arbitre aveugle** aux pièces brutes, prouvé par un test (pièces supprimées) | [x] |
| A4 | **Portail de revue** humaine (dossier, preuves, décision, score, validation/correction) | [x] |
| A5 | **Tableau de bord d'évaluation** (métriques des 4 cas, perturbations, vision) | [x] |

Démonstration exigée (BRIEF.md) : un dossier **normal** et un dossier **ambigu ou suspect**, en affichant **les preuves utilisées, la décision, le score de fraude et les limites connues**.

### États d'erreur minimaux (ARCHITECTURE)

- [x] `invalid_input` : dossier incomplet ou type de fichier non supporté
- [x] `low_quality` : image, audio ou document inutilisable
- [x] `extraction_failed` : extraction partielle ou en échec
- [x] `citation_invalid` : preuve citée absente de l'EvidenceStore
- [x] `needs_human_review` : ambiguïté, risque élevé ou confiance insuffisante

---

## 4. Tests imposés : les 4 cas synthétiques (EVALUATOR_GUIDE, RESULTS_EXPECTATIONS)

| Cas | Attendu | Citations requises | Obtenu |
| --- | --- | --- | --- |
| `CLM-SYN-001` | `covered`, route **automatique**, risque **faible**, franchise appliquée (1850 − 300 = **1550 EUR**) | `C-01`, `C-05` | [x] |
| `CLM-SYN-002` | **revue humaine** (pièce importante manquante), ne pas inventer de conclusion, fraude `unknown` | `C-03` | [x] |
| `CLM-SYN-003` | **revue fraude**, contradictions signalées, **pas d'accusation automatique**, risque élevé | `C-01`, `C-04` | [x] |
| `CLM-SYN-004` | `not_covered`, route automatique, risque **faible** | `C-02` | [x] |

- [x] Plus **au moins un test perturbé** : supprimer une pièce, modifier une date ou fournir un fichier illisible. Le système doit **expliquer son échec et rester dans un état exploitable**.
- [x] Les métriques finales sont mesurées sur des **cas non utilisés pour le réglage** (jeu de test séparé), et pas seulement sur ces 4 cas.

---

## 5. Fichier de sortie minimum (RESULTS_EXPECTATIONS)

- [x] `results/example-decision.json` existe (ou une sortie équivalente est montrée en démonstration).
- [x] Champs indispensables : `claim_id`, `decision`, `route`, `fraud_score`, `fraud_signals`, `citations`, `confidence`, `needs_human_review` (plus `eligible_amount_eur` et `explanation`).
- [x] Si les noms des champs diffèrent, le schéma est documenté.

---

## 6. Métriques à fournir (RESULTS_EXPECTATIONS)

**Décision et routage**
- [x] exactitude des décisions
- [x] précision du routage automatique et de la revue humaine
- [x] taux d'abstention / revue humaine
- [x] taux de décisions sans citation valide (**doit être 0 %**)

**Fraude**
- [x] précision, rappel, F1
- [x] matrice de confusion
- [x] distribution des scores et seuil de revue
- [x] exemples de faux positifs et de faux négatifs

**Extraction et preuves**
- [x] exact match ou précision/rappel des champs extraits
- [x] taux de citations existantes dans l'EvidenceStore (**100 %**)
- [x] taux de citations qui soutiennent réellement la conclusion
- [x] nombre d'erreurs de schéma et de sorties régénérées

**Exploitation**
- [x] latence moyenne et p95 par dossier
- [x] taux d'échec par agent
- [x] coût estimé par dossier
- [x] comportement si une image, un document ou le modèle est indisponible

---

## 7. Grille de notation (EVALUATION, EVALUATOR_GUIDE)

| Critère | Points | Pour avoir le maximum |
| --- | ---: | --- |
| Fonctionnement et complétude | 25 | chaîne complète, erreurs gérées, sorties structurées, démo reproductible |
| Approche multimodale | 20 | plusieurs modalités, **conflits détectés** et comportement documenté |
| Fraude et décision | 15 | score mesuré, signaux cités, **faux positifs discutés**, humain dans la boucle |
| Évaluation et mesures | 15 | **split de test séparé**, perturbations, erreurs par étape, limites rapportées |
| Traçabilité | 10 | preuves validées automatiquement, **arbitre aveugle**, rejet si citation invalide |
| Code et documentation | 10 | tests, schémas, erreurs et choix techniques documentés, pas de secret |
| Présentation | 5 | démo courte, résultats chiffrés, limites maîtrisées |
| **Total** | **100** | |

### Signaux d'alerte qui font perdre des points

- [x] évité : affirmer qu'un score élevé **prouve** une fraude
- [x] évité : accepter une décision sans preuve ou avec un identifiant inventé
- [x] évité : données de démo identiques aux données de test sans en discuter
- [x] évité : modèle qui reçoit les pièces brutes alors qu'on prétend avoir un arbitre aveugle
- [x] évité : clés ou données personnelles dans le dépôt

> Une citation inexistante ou une décision qui dépend d'une pièce interdite **annule les points de traçabilité**, même si la décision est juste.

---

## 8. Ce que l'évaluateur va vérifier

**Avant la soutenance** : lien du dépôt et instructions d'installation, commande ou URL de lancement, modèles et services externes utilisés, jeu de test et chiffres, limites et coûts.

**Traçabilité, sur une décision tirée au hasard**
1. relever chaque `evidence_id` cité ;
2. vérifier qu'il existe dans l'EvidenceStore ;
3. vérifier que le texte de la preuve soutient la conclusion ;
4. vérifier que l'arbitre n'a pas reçu les pièces brutes ;
5. vérifier que les clauses citées existent dans le contrat.

**Code à montrer** : le schéma Pydantic ou JSON de l'EvidenceStore, le validateur qui rejette une citation inexistante, l'orchestrateur (erreurs et revue humaine), le calcul du score de fraude, et les tests automatisés des 4 cas plus au moins une perturbation.

---

## 9. Démonstration et soutenance (SUBMISSION, BRIEF)

Durée : **présentation de 5 à 8 minutes**. Montrer **un dossier normal et un dossier ambigu ou suspect**.

Déroulé imposé :
1. présenter le dossier entrant ;
2. montrer les sorties des spécialistes ;
3. montrer l'EvidenceStore et les identifiants de preuves ;
4. afficher la décision, les citations et le score de fraude ;
5. exécuter un cas dégradé et expliquer le comportement.

Questions à préparer :
- [x] Quelle partie est déterministe, laquelle est probabiliste ?
- [x] Comment empêchez-vous l'arbitre d'utiliser une pièce brute ?
- [x] Comment détectez-vous une citation inventée ?
- [x] Quels cas doivent obligatoirement aller à un humain ?
- [x] Qu'avez-vous mesuré, et quelles erreurs restent non mesurées ?

---

## 10. Checklist finale avant la date limite (SUBMISSION et e-mail)

- [x] dépôt lisible avec instructions d'installation (README)
- [x] prototype exécutable sur au moins un dossier complet
- [x] schéma ou contrat de l'EvidenceStore
- [x] au moins une décision avec citations vérifiables
- [x] score de fraude et explication des signaux
- [x] cas d'erreur ou de revue humaine
- [x] évaluation avec protocole et chiffres (résultats des 4 cas synthétiques)
- [x] limites, coût, latence et risques documentés
- [x] **rapport PDF** (`report/rapport-vericlaim.pdf`)
- [x] présentation de 5 à 8 minutes (`report/presentation.pdf`)
- [x] aucune donnée personnelle ni secret dans le dépôt
- [x] tout est poussé sur **`BRANCH_<Nom-équipe>`** dans le fork, **avant le 11/12 à minuit**
- [x] rien n'a été poussé sur le dépôt central

---

## Données à disposition

- `data/synthetic-dataset/` : 4 dossiers (`claims.json`), polices (`policies.json`), contrat de 5 clauses C-01 à C-05 (`contracts/auto-policy-synthetic.md`), résultats attendus (`expected-results.json`).
- `data/sample-claim/` : dossier démo `CLM-DEMO-001` (formulaire, 3 images SVG, devis `.txt`) et un EvidenceStore d'exemple.
- VehiDE (Kaggle, Apache 2.0, environ 2,35 Go) : optionnel, à télécharger en local dans `data/vehide/`, **jamais commité**.

## Technologies proposées (non obligatoires)

Python, Pydantic, FastAPI, pytest, Next.js et TypeScript ; en option LiteLLM, Transformers, Supabase et Langfuse. La fiche projet indique un **modèle local** comme fournisseur LLM. Une solution sans cloud est recevable si elle est reproductible.
