# Organisation du travail dans le depot central

## Acces necessaire

Un depot public permet de cloner le code, mais ne permet pas de pousser une branche. Pour pousser directement dans `K0UM0RI/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge`, chaque equipe doit recevoir le role **Write** comme collaborateur GitHub. Il est recommande d'ajouter un seul representant GitHub par equipe.

## Regle de branche

Chaque equipe cree une branche depuis `main` :

```powershell
git clone git@github.com:K0UM0RI/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge.git
cd HackShield-Graduate-Hackathon-2026-Data-AI-Challenge
git checkout -b BRANCH_<nom>
```

Puis elle publie sa branche :

```powershell
git add .
git commit -m "Implement VeriClaim prototype"
git push -u origin BRANCH_<nom>
```

Les branches suivent la convention `BRANCH_<nom>`. Les equipes ne doivent pas pousser directement sur `main`.

### Branches existantes

| Branche | Responsable |
|---|---|
| `BRANCH_leekan` | leekan |
| `BRANCH_snoopyzak` | snoopyzak |

## Ce que l'organisateur doit verifier

- le representant a accepte l'invitation GitHub ;
- la branche de l'equipe existe sur le depot central ;
- l'equipe a documente son lancement dans son README ;
- aucune cle, donnee personnelle ou dataset interdit n'est pousse ;
- les resultats sont fournis selon [RESULTS_EXPECTATIONS.md](RESULTS_EXPECTATIONS.md).