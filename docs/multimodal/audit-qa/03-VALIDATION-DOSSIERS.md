# 3. Validation des quatre dossiers officiels

Méthode :
1. Chaque dossier de `data/synthetic-dataset/claims.json` est créé dans la base d'audit isolée, puis traité par `POST /process`.
2. Le résultat est comparé à `expected-results.json`. Ce fichier est lu **uniquement pour la comparaison** ; il n'entre jamais dans le pipeline. Les résultats officiels attendus n'ont pas été modifiés.

## Résultats

| Dossier | Décision obtenue | Route | Montant éligible | Risque de fraude | Citations (toutes présentes dans l'EvidenceStore) | Agents | Attendu | Verdict |
|---|---|---|---|---|---|---|---|---|
| CLM-SYN-001 | couvert | automatique | 1 550 € (1 850 − franchise de 300) | 10 % (faible), 0 signal | 5, dont C-01, C-05 et `ev-pdf-estimate-amount` | form, document, vision : succès ; audio : ignoré | couvert, automatique, C-01 et C-05 | ✅ |
| CLM-SYN-002 | indéterminé | revue humaine | — | non évaluable | 3, dont C-03 | document ignoré (pas de devis) | indéterminé, revue humaine, C-03 | ✅ |
| CLM-SYN-003 | indéterminé | revue fraude | — | 95 % (élevé), 2 signaux : `estimate_before_incident`, `material_amount_mismatch` | 4, dont C-01 et C-04 | les 3 agents utiles en succès | indéterminé, revue fraude, C-01 et C-04 | ✅ |
| CLM-SYN-004 | non couvert | automatique | — | 10 % (faible) | 3, dont C-02 | vision ignorée (pas de photo) | non couvert, automatique | ✅ |

`GET /evaluation/metrics`, qui réexécute le graphe complet : décisions **100 %**, routage **100 %**, citations valides **100 %**, abstention 50 % (2 dossiers sur 4 renvoyés à un humain, comme attendu), latence moyenne 220 ms avec la vision en cache.

## Cohérence entre données, pièces, preuves et décision
- **SYN-001** : le montant éligible vient du devis (`ev-pdf-estimate-amount`, `repair-estimate.txt#…`), et non du formulaire. La relation `ev-pdf-estimate-amount supports C-05` est enregistrée. La page Décision affiche 5 citations vérifiées sur 5.
- **SYN-002** : aucun devis n'est fourni, l'agent document est donc *ignoré* (et non en échec). L'arbitre s'abstient au lieu d'inventer un montant.
- **SYN-003** : la date du devis précède celle du sinistre, et le montant déclaré diffère du devis. Les 2 signaux citent les 4 preuves qui les fondent. La relation `ev-form-declared-amount contradicts ev-pdf-estimate-amount` est présente. La décision reste « indéterminé, revue fraude » et n'est **jamais** présentée comme une fraude confirmée.
- **SYN-004** : la décision « non couvert » est automatique. Elle cite la date et le type d'incident du formulaire, ainsi que la clause C-02 du contrat.

## Preuve que les résultats ne sont pas simulés
Trois variantes de SYN-001 ont été créées. Seule la donnée indiquée change ; les pièces restent les mêmes.

| Variante | Décision obtenue |
|---|---|
| Montant déclaré : 9 800 € | indéterminé, **revue fraude**, risque 50 %, signal `material_amount_mismatch` |
| Date du sinistre : 2020-01-10 | **non couvert**, automatique |
| Type d'incident : `theft` | **non couvert**, automatique |

Changer une seule donnée d'entrée change la décision : elle est calculée à partir des preuves, et non lue dans un résultat préenregistré.

## Point d'attention pour la démo
Relancer `/process` sur un dossier crée un nouveau run. L'API renvoie alors l'historique de tous les runs (QA-04) : le Centre de contrôle cumule les événements. Le graphe est protégé : les liens sont dédoublonnés.
