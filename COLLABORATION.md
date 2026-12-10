# Organisation du travail dans le depot central

## Acces necessaire

Un depot public permet de cloner le code, mais ne permet pas de pousser une branche. Pour pousser directement dans `BendaoudHamza/Hackathon_src`, chaque equipe doit recevoir le role **Write** comme collaborateur GitHub. Il est recommande d'ajouter un seul representant GitHub par equipe.

## Regle de branche

Chaque equipe cree une branche depuis `main` :

```powershell
git clone https://github.com/BendaoudHamza/Hackathon_src.git
cd Hackathon_src
git checkout -b team-01
```

Puis elle publie sa branche :

```powershell
git add .
git commit -m "Implement VeriClaim prototype"
git push -u origin team-01
```

Les noms recommandes sont `team-01`, `team-02`, etc. Les equipes ne doivent pas pousser directement sur `main`.

## Ce que l'organisateur doit verifier

- le representant a accepte l'invitation GitHub ;
- la branche de l'equipe existe sur le depot central ;
- l'equipe a documente son lancement dans son README ;
- aucune cle, donnee personnelle ou dataset interdit n'est pousse ;
- les resultats sont fournis selon [RESULTS_EXPECTATIONS.md](RESULTS_EXPECTATIONS.md).