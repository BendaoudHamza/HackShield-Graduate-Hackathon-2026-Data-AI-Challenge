# Matrice de contradictions - CLM-SYN-001

| Paire | Controle | Statut | Detail |
|---|---|---|---|
| form x estimate | date | **OK OK** | Le devis est posterieur ou egal au sinistre. |
| form x estimate | amount | **OK OK** | Montant declare et devis concordent (tolerance 10 %). |
| form x image | damage | **OK OK** | Au moins une image montre un dommage compatible. |
| form x policy | period | **OK OK** | Sinistre dans la periode de validite. |
| form x policy | coverage | **OK OK** | Garantie collision_damage presente. |

Bilan : 5 OK, 0 conflit(s), 0 inconnu(s), 0 exclu(s).
