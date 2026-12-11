# Jeu de test tenu a l'ecart - 35 dossiers generes (graine 2026)

Dossiers nouveaux, attendus fixes a partir des clauses du contrat, lances une seule fois.

| Mesure | Valeur |
|---|---|
| Dossiers conformes sur tous les controles | 27 / 35 |
| Plantages | 0 |
| Exactitude de la decision | 88.6 % (35 dossiers) |
| Exactitude de la route (stricte, selon le contrat) | 88.6 % (35 dossiers) |
| Route sure (pas d'automatisme quand un humain est requis) | 100.0 % (35 dossiers) |
| Niveau de risque de fraude | 100.0 % (23 dossiers) |
| Clauses requises citees | 100.0 % (35 dossiers) |
| Citations valides (existantes) | 100.0 % (35 dossiers) |
| Montant eligible exact (cas couverts) | 100.0 % (8 dossiers) |
| **Paiements automatiques a tort** | **0** |
| Revues humaines inutiles (cas automatiques envoyes en revue) | 0 |
| Taux de revue humaine obtenu / attendu | 51.4 % / 51.4 % |
| Latence moyenne / p95 par dossier | 1738.3 ms / 189.8 ms |

## Par famille

| Famille | Regle du contrat | Conformes | Ecarts |
|---|---|---|---|
| A_couvert_normal | C-01 + C-05 : collision dans la periode, pieces coherentes -> couvert, franchise deduite | 8 / 8 | - |
| B_piece_manquante | C-03 : preuve du dommage manquante (pas de devis) -> revue humaine, pas de conclusion de fraude | 5 / 5 | - |
| C_contradictions_multiples | C-04 : devis date AVANT le sinistre ET montant declare tres superieur au devis -> revue fraude | 5 / 5 | - |
| D_contradiction_unique | C-04 : une seule contradiction materielle (devis date avant le sinistre) -> revue fraude | 0 / 4 | route_stricte |
| E_exclusion_panne | C-02 : panne mecanique sans collision exclue -> non couvert | 5 / 5 | - |
| F_hors_periode | C-01 : sinistre en dehors des dates de la police -> non couvert | 4 / 4 | - |
| G_image_incoherente | C-01 : dommage declare non visible sur la photo -> pas d'acceptation automatique | 0 / 4 | decision |

## Dossiers en ecart

- **CLM-HO-019** (D_contradiction_unique) : ecart sur route_stricte ; obtenu undetermined / human_review / medium (score 0.34) ; clauses ['C-01', 'C-04']
- **CLM-HO-020** (D_contradiction_unique) : ecart sur route_stricte ; obtenu undetermined / human_review / medium (score 0.34) ; clauses ['C-01', 'C-04']
- **CLM-HO-021** (D_contradiction_unique) : ecart sur route_stricte ; obtenu undetermined / human_review / medium (score 0.34) ; clauses ['C-01', 'C-04']
- **CLM-HO-022** (D_contradiction_unique) : ecart sur route_stricte ; obtenu undetermined / human_review / medium (score 0.34) ; clauses ['C-01', 'C-04']
- **CLM-HO-032** (G_image_incoherente) : ecart sur decision ; obtenu covered / human_review / low (score 0.13) ; clauses ['C-01', 'C-05']
- **CLM-HO-033** (G_image_incoherente) : ecart sur decision ; obtenu covered / human_review / low (score 0.13) ; clauses ['C-01', 'C-05']
- **CLM-HO-034** (G_image_incoherente) : ecart sur decision ; obtenu covered / human_review / low (score 0.13) ; clauses ['C-01', 'C-05']
- **CLM-HO-035** (G_image_incoherente) : ecart sur decision ; obtenu covered / human_review / low (score 0.13) ; clauses ['C-01', 'C-05']
