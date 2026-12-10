# Décision 001 — Anomalies des jeux de données et normalisation des schémas de sinistre

Statut : acceptée (équipe CORLEONE DUO). Les fichiers fournis par les organisateurs (`data/**`, `contracts/**` et les documents racine) n'ont **pas été modifiés** ; ce document consigne les incohérences constatées et notre traitement.

## 1. `repair-estimate.txt` partagé entre CLM-SYN-003 et CLM-SYN-004

Faits (vérifiés dans les fichiers) :

| Sinistre | Incident | Montant déclaré | Garanties de la police | Pièces jointes | Attendu |
|---|---|---|---|---|---|
| CLM-SYN-003 | 2026-11-25, collision (« nuit ») | 9800 EUR | `collision_damage` | `damage-left-side.svg`, `../sample-claim/repair-estimate.txt` | `undetermined` / `fraud_review` / risque élevé / C-01, C-04 |
| CLM-SYN-004 | 2026-11-28, `mechanical_failure` (« Engine failure without a collision ») | 3100 EUR | `third_party_liability` uniquement | `../sample-claim/repair-estimate.txt` | `not_covered` / `automatic` / risque faible / C-02 |

`repair-estimate.txt` est un unique devis de carrosserie : zone « aile avant gauche et portiere avant gauche », 1850 EUR, daté du 2026-11-18. Lu naïvement, il contredit CLM-SYN-004 (devis daté 10 jours avant l'incident, 1850 contre 3100 EUR) exactement comme CLM-SYN-003, alors que le risque de fraude attendu diffère (élevé contre faible).

### Traitement retenu : trois responsabilités distinctes

Le système sépare strictement trois questions, traitées indépendamment, sans cas particulier par identifiant de dossier :

1. **Pertinence des preuves (séparée de la cohérence).**
   - Pour chaque pièce jointe, le système détermine si elle est pertinente au regard du type et de la nature du sinistre déclaré (par exemple `incident.type`, description de l'incident, nature du document).
   - L'énumération officielle `ConsistencyStatus` du contrat `contracts/evidence-store.schema.json` reste strictement limitée à `consistent`, `ambiguous` et `inconsistent` ; la valeur `not_applicable` n'y est **jamais** ajoutée.
   - La pertinence est représentée séparément selon deux niveaux complémentaires compatibles avec le contrat officiel :
     - dans `Evidence.attributes` (objet extensible autorisé par le schéma) via les champs `relevance_status` (`"relevant"` | `"not_applicable"` | `"uncertain"`) et `relevance_reason` (justification courte et factuelle) ;
     - dans une structure interne typée dédiée du pipeline (par exemple `EvidenceRelevance`, associant `evidence_id`, `status` et `reason`) utilisée pour filtrer les preuves admises dans les comparaisons croisées.
   - Une preuve classée `not_applicable` reste enregistrée dans `EvidenceStore.evidences` avec l'ensemble de sa provenance (`source_type`, `source_ref`), mais elle est exclue des contrôles de cohérence inter-sources (dates, montants, zones) auxquels elle ne peut pas contribuer ; elle n'est pas traitée automatiquement comme une contradiction.
2. **Évaluation de la couverture et rôles distincts des clauses contractuelles.**
   - La couverture est **indépendante du score de fraude**. Le statut de pertinence ne constitue pas, en lui-même, un indicateur de fraude. Il détermine uniquement quelles preuves peuvent soutenir un fait ou participer aux comparaisons susceptibles de produire des signaux de fraude.
   - Les clauses contractuelles interviennent selon des responsabilités distinctes (C-03, C-04 et C-05 ne déterminent pas directement l'éligibilité à la couverture) :
     - **Éligibilité à la couverture** : clause **C-01** (couverture des dommages par collision, sous réserve des dates d'effet et de la cohérence entre le dommage et l'événement déclaré), clause **C-02** (exclusion des pannes mécaniques sans collision assurée), garanties et dates d'effet de la police, ainsi que les faits du sinistre établis par des preuves pertinentes.
     - **Suffisance des preuves** : clause **C-03** (exigences relatives aux preuves). Une preuve manquante ou insuffisante peut entraîner une décision `undetermined` et une orientation `human_review` ; l'absence de preuve ne constitue pas une preuve de fraude.
     - **Calcul de l'indemnisation** : clause **C-05** (déduction de la franchise, appliquée uniquement *après* détermination de la couverture et du montant éligible).
3. **Évaluation du risque de fraude.**
   - Le risque est évalué indépendamment, à partir de **tous les indicateurs pertinents**, y compris lorsque le sinistre n'est pas couvert.
   - Le système ne suppose jamais qu'un sinistre non couvert présente automatiquement un faible risque de fraude : un risque faible ne peut résulter que de l'absence d'indicateur pertinent, pas du statut de couverture.
   - La clause **C-04** encadre l'orientation vers une revue spécialisée (`fraud_review`) lorsque des contradictions matérielles (dates, description, devis, historique) font apparaître des indicateurs de fraude. **`C-04` et les signaux associés ne constituent pas une preuve de fraude** ; l'absence de pièce requise relève de la revue humaine (`C-03`), pas d'une accusation.

| Clause | Responsabilité |
|---|---|
| `C-01` | Conditions de couverture des collisions (dates d'effet et cohérence dommage/événement). |
| `C-02` | Exclusion des pannes mécaniques sans collision assurée. |
| `C-03` | Suffisance des preuves et orientation vers une revue humaine (`human_review`). |
| `C-04` | Revue spécialisée (`fraud_review`) des contradictions présentant des indicateurs de fraude (ne constitue pas une preuve de fraude). |
| `C-05` | Déduction de la franchise après détermination de la couverture et du montant éligible. |

**Rôle et limite du score initial à l'ingestion.** L'ingestion reste neutre : le devis est analysé et enregistré comme preuve pour tout sinistre qui le joint, sans juger la pertinence, la couverture ni la fraude. Le score `0.0` attribué à ce stade répond uniquement à l'exigence structurelle de `fraud.score` dans le contrat officiel ; c'est une **valeur temporaire et neutre** tant que le moteur de fraude n'a pas été exécuté, et elle ne doit **jamais** être interprétée comme une évaluation finale indiquant un risque faible (`low`). Dans le futur pipeline, l'état de l'évaluation de fraude devra être distingué de ce score numérique via un état interne dédié (par exemple `fraud_evaluation_state` : `not_evaluated` | `evaluated` | `insufficient_evidence`, en lien avec la bande de risque `low` | `medium` | `high` | `unknown` attendue notamment pour `CLM-SYN-002`), **sans modifier** le schéma officiel fourni par les organisateurs. Des tests vérifient cette neutralité d'ingestion.

### Application aux cas CLM-SYN-004 et CLM-SYN-003

La règle repose uniquement sur la **nature du sinistre déclaré** et la **pertinence réelle des preuves**, jamais sur un identifiant de dossier, ni sur le statut « non couvert ».

- **CLM-SYN-004 (panne moteur, `mechanical_failure`)** : le devis de réparation de carrosserie (« aile avant gauche et portiere avant gauche ») n'est pas pertinent pour une panne moteur déclarée. Il est classé `not_applicable`. Sa date (2026-11-18) et son montant (1850 EUR) n'entrent donc pas dans les contrôles de cohérence et ne génèrent aucun signal de fraude pour ce dossier. La couverture est évaluée séparément (garantie absente, clause C-02), et le risque de fraude est évalué séparément : il est faible ici parce qu'aucun indicateur pertinent n'est relevé, et non parce que le sinistre est non couvert.
- **CLM-SYN-003 (collision déclarée)** : le même devis de carrosserie est pertinent pour une collision. Ses écarts de date (incident le 2026-11-25, devis le 2026-11-18) et de montant (9800 EUR déclarés contre 1850 EUR) génèrent des signaux de fraude. Ils sont enregistrés avec leurs sources et conduisent à une revue fraude, sans accusation automatique.
- **Cas général** : si un sinistre non couvert présentait des preuves *pertinentes* contradictoires, les signaux de fraude seraient levés normalement, car la couverture n'atténue pas le risque de fraude.

Les règles s'appuient sur le type d'incident, les garanties et les attributs des preuves ; elles se généralisent donc à des cas inédits et ne sont pas ajustées aux quatre étiquettes. Aucune règle n'est codée sur les identifiants des quatre dossiers officiels.

Risque résiduel : la règle « la pertinence d'un devis dépend de la nature du sinistre » est notre interprétation du jeu de test ; elle doit être signalée comme telle dans le rapport d'évaluation. La liste des natures de sinistre et des types de documents jugés pertinents devra être explicite, documentée et testée avec des cas inédits.

## 2. Deux formats d'entrée → `NormalizedClaim`

| Aspect | `data/sample-claim/claim.json` | `data/synthetic-dataset/claims.json` (+ `policies.json`) |
|---|---|---|
| Forme | un objet JSON | une liste JSON de sinistres |
| Montant | `incident.estimated_amount_eur` | `estimated_amount_eur` au premier niveau |
| Police | objet `policy` intégré (`coverage` est une chaîne, `deductible_eur`) | `policy_id` joint à `policies.json` (`coverage` liste, dates, produit, franchise) |
| Incident | `date`, `location`, `description` | `date`, `type`, `description` |
| Autres champs | `domain`, `declared_at` | `reported_by` |
| Pièces jointes | `[{type, path}]` | liste de chemins relatifs (chaînes) |
| Identifiant de police | `POL-SYN-001` (absent de `policies.json`) | `POL-SYN-AUTO-00x` |

`NormalizedClaim` unifie les deux (`source_format` indique l'origine ; une garantie unique sous forme de chaîne devient une liste d'un élément ; le type de pièce jointe est déduit de l'extension, `.txt`/`.pdf` étant traités comme la modalité document). Les chemins des pièces jointes sont résolus par rapport au dossier du fichier de sinistre et doivent rester dans une racine autorisée (par défaut : le dossier du sinistre pour le format exemple, `data/` pour le format synthétique) ; toute sortie lève `invalid_input`. Attention : l'identifiant `POL-SYN-001` et le libellé « dommages collision » du format exemple diffèrent du vocabulaire synthétique `collision_damage` ; la logique de couverture future devra les faire correspondre explicitement.

## 3. Autres incohérences constatées (documentées, sans modifier les sources)

- Citations requises pour CLM-SYN-003 : `expected-results.json` → C-01 + C-04 ; `EVALUATOR_GUIDE.md` → C-04 seulement. Nous citons les deux (satisfait les deux documents).
- Jeu de données image principal : `README.md` et `data/vehide/README.md` → VehiDE ; `DATASETS.md` recommande CarDD à certains endroits et désigne VehiDE comme principal dans le tableau.
- Vocabulaire des résultats : `expected-results.json` sépare `coverage_decision` (`covered`/`not_covered`/`undetermined`) de `route` (`automatic`/`human_review`/`fraud_review`) ; l'énoncé de la mission liste `human_review`/`fraud_review` comme issues. Nous utilisons le modèle à deux champs.
- CLM-SYN-001 réutilise le devis de l'exemple (cohérent : 1850 EUR, image de dommage latéral gauche) ; CLM-SYN-002 n'a pas de devis et seulement une image du pare-chocs avant sans dommage notable (4200 EUR déclarés).
- `COLLABORATION.md` décrit des branches `team-XX` sur le dépôt central ; nous travaillons sur `BRANCH_CORLEONE-DUO` dans notre fork.
