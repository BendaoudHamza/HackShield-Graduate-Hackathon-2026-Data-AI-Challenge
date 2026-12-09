# Journal d'evaluation (equipe AIAC24)

Chaque passage et chaque modification du code entre deux passages sont consignes ici.

## Passage dev n°1 - code initial

`decision 75.0 % | route 64.6 % | conjointe 64.6 % | revue humaine 68.8 % | auto dangereuses 0 | fraude F1 0.778`

Erreurs analysees (17) :

| Cause | Dossiers | Nature |
| --- | --- | --- |
| Libelle d'image "Enfoncement de la carrosserie" non reconnu comme dommage | 13 | Lexique image incomplet |
| "Carrosserie en bon etat" non reconnu comme absence de dommage | 2 vues | Lexique image incomplet |
| "feux arriere" detecte comme incendie (`feu` cherche en sous-chaine) | DEV-037 | **Bug** de correspondance |
| "a percute" non reconnu comme collision | DEV-041 | Lexique incident incomplet |
| Declaration tardive : le dossier devient ambigu, donc revue | DEV-025, DEV-028 | Regle plus stricte que le contrat (aucun delai dans C-01..C-05) |
| Photo raster sans modele de vision | DEV-017, DEV-048 | Limite connue (phase 4) |
| Fraude subtile, score 0.42 < 0.5 | DEV-011 | Limite connue |

## Modifications apres le passage n°1

1. `agents/image_agent.py` : ajout de `enfonc` (dommage) et `bon etat` (absence de dommage). Ce sont **uniquement les termes observes sur dev**.
2. `text_utils.py` : mots courts (<= 4 lettres) et `fire`/`vol` recherches en **mot entier** (correction du bug `feux`) ; mots-cles d'incendie `en feu`, `brule` ; ajout des racines `percut`, `embout`.
3. `consistency.py` : la declaration tardive devient un constat **non bloquant**. Elle reste un signal de fraude faible (poids 0.10), conformement au contrat qui ne fixe aucun delai.
4. Tests de non-regression ajoutes (`tests/test_components.py`).

Non modifie volontairement : le seuil de fraude (0.5) et les poids, car un seul exemple (DEV-011) ne justifie pas un reglage ; et les photos raster, traitees en phase 4.

## Passage dev n°2

`decision 93.8 % | route 93.8 % | conjointe 93.8 % | revue humaine 45.8 % | auto dangereuses 0 | fraude F1 0.952`

Erreurs restantes : DEV-011 (fraude subtile), DEV-017 et DEV-048 (photos raster sans modele de vision).

## Gel du code avant le test

Empreinte SHA-256 du code gele : `e941056d421f6f53412777a955f0fc44858ea617db8e0a85c55a4735bcb9a6aa`

## Passage TEST unique (code gele `e941056d...`, empreinte verifiee dans results/eval/test/metrics.json)

`decision 64.6 % | route 53.1 % | conjointe 53.1 % | revue humaine 78.1 % (attendu 46.9 %) | precision des decisions automatiques 90.5 % | auto dangereuses 2 | fraude P 1.00 / R 0.48 / F1 0.649 | ROC-AUC 0.834 | citations valides 100 % | p95 29.6 ms`

Resultats publies tels quels. Ecart dev -> test : 93.8 % -> 53.1 %. Il s'explique par la **separation du vocabulaire** : le systeme a ete corrige sur les formulations de dev, et les formulations de test lui etaient inconnues. C'est la mesure honnete de sa capacite de generalisation.

### Causes des erreurs (analyse apres coup, aucune modification du code)

| Cause | Occurrences | Effet |
| --- | ---: | --- |
| Montant "Net a payer : ..." non reconnu | 29 devis | Montant absent, donc revue humaine |
| Montant "Amount due: ..." non reconnu | 13 devis | idem |
| Date "Emis le 12 aout 2026" (mois en toutes lettres) | 13 devis | Date absente : le controle devis anterieur au sinistre est inactif |
| Image "Dented panel" / "Impact marks" non reconnues comme dommage | 39 images | Pas de photo de dommage, donc revue humaine |
| "... in good condition" non reconnu comme absence de dommage | 4 vues | Vue ignoree |
| Libelles de zone "Elements remplaces", "Repair area" | plusieurs | Zone absente |
| Photos raster sans modele de vision | 5 | Revue humaine (prevu) |
| Fraude subtile | 3 | Score 0.27 a 0.35 < 0.5 |

### Defaut de securite revele (le plus important)

**CLM-TEST-032 et CLM-TEST-049** (fraud_zone_mismatch) ont ete **acceptes automatiquement** alors que le devis porte sur une autre zone que le dommage. La zone du devis n'a pas ete extraite (`extraction_failed`), le controle de coherence des zones n'a donc pas pu s'executer, et l'arbitre a quand meme decide automatiquement. **Une extraction partielle ne doit pas autoriser une decision automatique** : un controle qui ne peut pas s'executer doit etre traite comme une incertitude.

### Lecture des resultats

- **Point fort** : la tracabilite est de 100 % (aucune citation inexistante, chaque decision finale cite une preuve et une clause). La precision des decisions automatiques est de 90.5 %, la precision de la detection de fraude de 100 % (aucun assure honnete envoye en revue fraude, y compris sur les pieges "police recente" et "declaration tardive"), et tous les scenarios de refus et de pieces manquantes sont corrects.
- **Point faible** : l'extraction par expressions regulieres et lexiques ne generalise pas a des formulations nouvelles, ce qui donne trop de revues humaines (78 % contre 47 % attendu). Le rappel de fraude (48 %) est limite par ces extractions manquees, puisque le systeme ne peut pas comparer ce qu'il n'a pas lu.
- **Consequence pour la suite** : toute amelioration faite apres ce passage devra etre mesuree sur un **nouveau** split (`test-v2`), avec une nouvelle graine et un nouveau vocabulaire ecrit avant le passage. Le split `test` actuel est desormais "vu".

## Stabilisation de l'etape 3 (apres le passage test, sans modifier le pipeline)

- **Horodatage public** : le code gele, les jeux dev/test et les resultats du passage test ont ete commites et pousses (commit `d8b7239`) avant toute amelioration du pipeline.
- **Reproductibilite verifiee** : le split test a ete relance avec le meme code gele (empreinte `e941056d...` inchangee). Les 96 predictions sont **identiques** a celles du commit `d8b7239`, latence exceptee. Il en va de meme pour les 48 predictions de dev. Le pipeline est deterministe.
- **Ajouts au rapport, module `evaluation.py` uniquement** (exclu de l'empreinte, sans effet sur les predictions) :
  - intervalles de confiance a 95 % par bootstrap (2000 reechantillonnages, graine 0) ;
  - intervalles de Wilson pour les proportions : le bootstrap donne `[1.0 ; 1.0]` pour la precision de fraude (12/12), ce qui est trompeur ; Wilson donne `[0.757 ; 1.0]` ;
  - section des 4 cas officiels (4/4 conformes).
- Tests du module d'evaluation ajoutes (`tests/test_evaluation.py`) : Wilson, cas officiels, couverture des 17 scenarios, **vocabulaires dev/test disjoints**, stabilite de l'empreinte.

Lecture avec les intervalles (test) : exactitude conjointe 0.531 [0.43 ; 0.63], precision des decisions automatiques 0.905 [0.71 ; 0.97] (Wilson), rappel de fraude 0.48 [0.30 ; 0.67] (Wilson), precision de fraude 1.0 [0.76 ; 1.0] (Wilson).
