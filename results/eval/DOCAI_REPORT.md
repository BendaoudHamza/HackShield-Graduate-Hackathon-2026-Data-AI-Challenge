# Evaluation IA documentaire (NuExtract3 local)

Genere le 2026-12-10T00:16:22 - materiel : 2 vCPU, 8 GB RAM, no GPU.

**Exactitude des champs : 20/24** (documents synthetiques, voir labels.json)

## constat_synth_ma.png - nuextract3 - 6/10 - 254.0 s

| champ | attendu | extrait | ok |
|---|---|---|---|
| date_accident | 2026-08-02 | 2026-08-02 | OK |
| immatriculation_A | 12345-A-6 | 12345-A-6 | OK |
| immatriculation_B | 67890-B-1 | 67890-B-1 | OK |
| marque_A | Toyota Corolla | Toyota | OK |
| numero_police_A | POL-SYN-AUTO-001 | POL-SYN-AUTO-001 | OK |
| cases_A | [2] | [1] | **NON** |
| cases_B | [21] | [20] | **NON** |
| signature_A | presente | absente | **NON** |
| signature_B | presente | absente | **NON** |
| degats_apparents_A | pare-choc avant, calandre, phare avant gauche | pare-choc avant, calandre, phare avant gauche | OK |

## devis_synth_front.png - nuextract3 - 7/7 - 314.4 s

| champ | attendu | extrait | ok |
|---|---|---|---|
| date_devis | 2026-08-05 | 2026-08-05 | OK |
| immatriculation | 12345-A-6 | 12345-A-6 | OK |
| total_ht | 4800 | 4800.0 | OK |
| tva | 960.0 | 960.0 | OK |
| total_ttc | 5760.0 | 5760.0 | OK |
| devise | MAD | MAD | OK |
| line_amounts | 5 | 5/5 montants retrouves | OK |

## devis_synth_rear.png - nuextract3 - 7/7 - 285.8 s

| champ | attendu | extrait | ok |
|---|---|---|---|
| date_devis | 2026-07-28 | 2026-07-28 | OK |
| immatriculation | 12345-A-6 | 12345-A-6 | OK |
| total_ht | 5850 | 5850.0 | OK |
| tva | 1170.0 | 1170.0 | OK |
| total_ttc | 7020.0 | 7020.0 | OK |
| devise | MAD | MAD | OK |
| line_amounts | 4 | 4/4 montants retrouves | OK |

## Scenarios de bout en bout

| scenario | statut | attendu | score | route | constats |
|---|---|---|---|---|---|
| coherent | VERIFIED | NEEDS_REVIEW, VERIFIED | 97.0 | automatic | minor:CON-05 Signature(s) non detectee(s) sur le constat<br>info:BAR-01 Proposition de partage de responsabilite (a confirmer) |
| estimate_rear_and_before_accident | HIGH_RISK | HIGH_RISK | 62.0 | fraud_review | critical:DAT-05 Devis anterieur a l'accident<br>critical:DEV-04 Devis : reparation sur une zone opposee au choc declare<br>major:VIS-03 Devis : pieces non visibles endommagees, les photos montrent l'autre extremite<br>minor:CON-05 Signature(s) non detectee(s) sur le constat<br>info:DEV-08 Dommage declare non chiffre dans le devis<br>info:BAR-01 Proposition de partage de responsabilite (a confirmer) |
| constat_missing | INCOMPLETE | INCOMPLETE | 67.8 | human_review | critical:DOC-01 Constat amiable manquant<br>minor:DEV-07 Devis : piece(s) voisine(s) non declaree(s) (operations secondaires possibles) |
