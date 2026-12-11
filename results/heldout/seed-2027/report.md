# Jeu de test tenu a l'ecart - 35 dossiers generes (graine 2027)

Dossiers nouveaux, attendus fixes a partir des clauses du contrat. Une mesure n'est independante que si les regles n'ont pas ete modifiees apres avoir vu ses resultats.

| Mesure | Valeur |
|---|---|
| Dossiers conformes sur tous les controles | 35 / 35 |
| Plantages | 0 |
| Exactitude de la decision | 100.0 % (35 dossiers) |
| Exactitude de la route (stricte, selon le contrat) | 100.0 % (35 dossiers) |
| Route sure (pas d'automatisme quand un humain est requis) | 100.0 % (35 dossiers) |
| Niveau de risque de fraude | 100.0 % (23 dossiers) |
| Clauses requises citees | 100.0 % (35 dossiers) |
| Citations valides (existantes) | 100.0 % (35 dossiers) |
| Montant eligible exact (cas couverts) | 100.0 % (8 dossiers) |
| **Paiements automatiques a tort** | **0** |
| Revues humaines inutiles (cas automatiques envoyes en revue) | 0 |
| Taux de revue humaine obtenu / attendu | 51.4 % / 51.4 % |
| Latence moyenne / p95 par dossier | 469.5 ms / 143.0 ms |

## Par famille

| Famille | Regle du contrat | Conformes | Ecarts |
|---|---|---|---|
| A_couvert_normal | C-01 + C-05 : collision dans la periode, pieces coherentes -> couvert, franchise deduite | 8 / 8 | - |
| B_piece_manquante | C-03 : preuve du dommage manquante (pas de devis) -> revue humaine, pas de conclusion de fraude | 5 / 5 | - |
| C_contradictions_multiples | C-04 : devis date AVANT le sinistre ET montant declare tres superieur au devis -> revue fraude | 5 / 5 | - |
| D_contradiction_unique | C-04 : une seule contradiction materielle (devis date avant le sinistre) -> revue fraude | 4 / 4 | - |
| E_exclusion_panne | C-02 : panne mecanique sans collision exclue -> non couvert | 5 / 5 | - |
| F_hors_periode | C-01 : sinistre en dehors des dates de la police -> non couvert | 4 / 4 | - |
| G_image_incoherente | C-01 : dommage declare non visible sur la photo -> pas d'acceptation automatique | 4 / 4 | - |

## Dossiers en ecart

Aucun.
