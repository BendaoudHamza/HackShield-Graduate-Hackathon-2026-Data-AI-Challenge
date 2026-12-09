# Protocole d'evaluation (equipe AIAC24)

## Objectif

Mesurer honnetement la chaine VeriClaim sur des dossiers qui n'ont pas servi a la regler, comme le demandent `EVALUATOR_GUIDE.md` ("split de test separe, perturbations, erreurs par etape") et `RESULTS_EXPECTATIONS.md` ("mesurer leurs resultats sur des cas non utilises pour regler les prompts").

## Jeux de donnees

| Jeu | Taille | Role |
| --- | ---: | --- |
| `data/synthetic-dataset/` (officiel) | 4 | Cas publics imposes, utilises pendant le developpement (tests pytest) |
| `data/eval/dev/` (graine 7) | 48 | Developpement : analyse des erreurs et corrections autorisees |
| `data/eval/test/` (graine 2026) | 96 | Evaluation finale : **un seul passage, code gele** |

Les jeux sont generes par `scripts/generate_eval_set.py` (reproductible, aucune donnee personnelle, documents et images synthetiques).

## Regles anti-fuite

1. **Labels independants du systeme.** Le label (decision, route, fraude, clauses requises, montant eligible) est fixe par le **scenario** et les regles du contrat C-01..C-05. Le generateur n'importe pas `vericlaim` et n'appelle jamais le pipeline.
2. **Vocabulaire disjoint.** Chaque reservoir de formulations (descriptions, libelles d'images, lignes de montant/date/zone des devis, zones) est coupe en deux : indices pairs pour `dev`, impairs pour `test`. Les corrections lexicales faites sur `dev` n'avantagent pas `test`.
3. **Corrections limitees a `dev`.** Seules les erreurs observees sur `dev` ont ete corrigees, et chaque correction est consignee dans [EVALUATION_LOG.md](EVALUATION_LOG.md). Aucun seuil n'a ete ajuste pour un exemple isole.
4. **Gel du code.** L'empreinte SHA-256 du code (`vericlaim/**/*.py` hors `evaluation.py`) est enregistree avant le passage sur `test`, et elle est recalculee dans `results/eval/test/metrics.json`. Une empreinte differente prouverait une modification posterieure.
5. **Un seul passage sur `test`.** Les resultats sont publies tels quels, erreurs comprises. Le balayage de seuil du rapport sert a l'analyse ; il n'a pas servi a choisir le seuil (0.5, fixe a la conception).

## Scenarios (17) et labels

| Famille | Scenarios | Label attendu |
| --- | --- | --- |
| Couverts | clean, minor_gap (ecart declare/devis < 15 %), new_policy (police recente + montant eleve, *piege a faux positif*), late_declared (declaration a 35-70 jours, *piege*), raster_photo (vraie photo raster) | `covered` / `automatic`, C-01 + C-05, montant = devis - franchise |
| Pieces | missing_estimate, missing_photo, unreadable_photo, photo_shows_no_damage | `undetermined` / `human_review`, C-03 |
| Fraude | estimate_before (devis anterieur), inflated_amount (x1.8 a x6), zone_mismatch, combined, subtle (police de quelques jours, montant eleve, dossier "parfait") | `undetermined` / `fraud_review`, C-01 + C-04 (C-04 seul pour subtle) |
| Refus | mechanical_exclusion, outside_policy_period, no_collision_coverage | `not_covered` / `automatic`, C-02 ou C-01 |

Les difficultes volontaires sont les suivantes : 40 % de devis en vrai PDF, formats de montant (`1 850,00 euros`, HT/TVA/TTC, `Net a payer`) et de date (`18/11/2026`, `18 novembre 2026`) varies, libelles non standards (`Elements remplaces`), 30 % de dossiers sans type d'incident (deduction depuis une description FR/EN), et des vues additionnelles non endommagees.

## Metriques

- decision : exactitude de la decision, du routage et des deux ensemble ; matrice de confusion ; precision/rappel par route ;
- securite : taux d'automatisation, precision des decisions automatiques, nombre de decisions automatiques erronees ("dangereuses") et de renvois prudents ;
- tracabilite : taux de decisions sans citation inexistante, clauses requises citees, exactitude du montant eligible ;
- fraude : positif = route `fraud_review` ; precision, rappel, F1, matrice de confusion, ROC-AUC du score, distribution des scores ;
- extraction : exactitude par champ (montant, date, type d'incident, etat endommage des images) ;
- exploitation : latence moyenne/p50/p95/max, taux d'echec par etape, etats d'erreur, cout estime.

## Incertitude statistique

Les metriques principales sont accompagnees d'intervalles de confiance a 95 % :
- **bootstrap percentile** (2000 reechantillonnages des dossiers, graine 0) pour toutes les metriques ;
- **Wilson** pour les proportions k/n. Il est indispensable quand k = 0 ou k = n, car le bootstrap donne alors un intervalle degenere de largeur nulle.

## Procedure pour toute nouvelle version (`test-v2`, ...)

Le split `test` actuel a ete vu : il ne doit plus servir a mesurer des ameliorations.

1. Ecrire de **nouvelles** formulations (nouveau reservoir) et une nouvelle graine **avant** tout passage.
2. Corriger uniquement sur dev et consigner chaque modification dans `EVALUATION_LOG.md`.
3. **Commiter et pousser le code gele et le nouveau split avant de lancer l'evaluation.** L'horodatage Git prouve alors que le code n'a pas change apres avoir vu les resultats.
4. Lancer un seul passage, puis commiter les resultats tels quels.

## Biais connus

- **Donnees synthetiques** : les distributions ne representent pas un portefeuille reel, et les taux mesures ne sont pas des taux de production.
- **Images SVG** : elles sont lues via leurs metadonnees textuelles. Les resultats image mesurent la logique de la chaine, pas un modele de vision. Les photos raster sans modele configure sont renvoyees en revue humaine.
- **Gel du premier passage test** : le code gele (`e941056d...`) a ete commite *apres* le passage test (commit `d8b7239`) et non avant. La relance avec le meme code redonne des predictions identiques (pipeline deterministe), mais l'anteriorite du gel repose sur l'empreinte declaree. La procedure ci-dessus corrige ce point pour les versions suivantes.
- **Biais d'auteur** : le meme groupe a ecrit le generateur et le systeme. La separation du vocabulaire limite la fuite sans l'annuler.
- **Labels de fraude** : un scenario de fraude injecte n'est pas une fraude averee. Il s'agit de dossiers que le contrat (C-04) impose de verifier.

## Reproduire

```powershell
python scripts/generate_eval_set.py
python -m vericlaim evaluate --split dev
python -m vericlaim evaluate --split test
```
