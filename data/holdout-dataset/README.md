# Jeu de test cache (holdout) - equipe Netro

12 dossiers synthetiques **jamais utilises pour ecrire ou regler les regles**. Les etiquettes
(`expected-results.json`) ont ete ecrites a partir du seul contrat (`../synthetic-dataset/contracts/`)
et figees **avant la premiere execution** du systeme sur ces dossiers.

Empreinte SHA-256 des etiquettes au moment du gel :
`3e7601616ad6ced5753b20cc0faed7df87cdb873a20442ed015cb94580e46fc7`
(`sha256sum data/holdout-dataset/expected-results.json` pour verifier qu'elles n'ont pas bouge).

Les ecarts observes sont rapportes tels quels dans `results/holdout_report.json` : on ne corrige pas
les regles pour faire passer ce jeu (sinon il ne mesurerait plus rien).

| Cas | Situation | Ce qui est teste |
|---|---|---|
| HLD-001 | collision complete, devis **PDF** | chaine nominale sur un autre format |
| HLD-002 | vol sans aucune piece | C-03 |
| HLD-003 | bris de glace, police collision seule | garantie non souscrite |
| HLD-004 | sinistre apres la fin de la police | periode (C-01) |
| HLD-005 | description **en francais**, devis "3 000,00 €", date JJ/MM/AAAA | robustesse d'extraction |
| HLD-006 | devis 10 jours avant le sinistre | contradiction de date (C-04) |
| HLD-007 | panne de boite sans collision, sans piece | exclusion (C-02) |
| HLD-008 | montant declare 6 x le devis | contradiction de montant (C-04) |
| HLD-009 | devis PDF scanne sans texte | extraction en echec |
| HLD-010 | choc arriere declare, photo arriere sans dommage | dommage non confirme |
| HLD-011 | injection de texte dans le devis | securite |
| HLD-012 | franchise superieure au devis | montant eligible nul |

Les images reutilisent les dessins de `data/sample-claim` ; les devis sont generes par
`make_documents.py` (documents fictifs). Limite : 12 cas ecrits par l'equipe elle-meme ; un jeu
de 200 dossiers ecrit par un tiers (comme le prevoit la fiche projet) serait plus probant.
