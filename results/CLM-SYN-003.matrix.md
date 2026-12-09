# Matrice de contradictions - CLM-SYN-003

| Paire | Controle | Statut | Detail |
|---|---|---|---|
| form x estimate | date | **XX CONFLICT** | Le devis (2026-11-18) est date avant le sinistre declare (2026-11-25). |
| form x estimate | amount | **XX CONFLICT** | Montant declare (9800 EUR) different du devis (1850 EUR). |
| form x image | damage | **OK OK** | Au moins une image montre un dommage compatible. |
| form x policy | period | **OK OK** | Sinistre dans la periode de validite. |
| form x policy | coverage | **OK OK** | Garantie collision_damage presente. |

Bilan : 3 OK, 2 conflit(s), 0 inconnu(s), 0 exclu(s).
