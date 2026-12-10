# Pousser VeriClaim sur la branche de l'équipe

Le dépôt central est `BendaoudHamza/Hackathon_src`. Chaque équipe travaille sur sa propre branche, jamais sur `main`.

## 1. Préparer la branche (une seule fois)

```powershell
git clone https://github.com/BendaoudHamza/Hackathon_src.git
cd Hackathon_src
git checkout -b BRANCH_OBORO          # le nom de branche donné par les organisateurs
```

Copiez ensuite le **contenu** du dossier `vericlaim` (celui du zip) dans `Hackathon_src`, en remplaçant les fichiers
existants. Le `.gitignore` empêche déjà d'ajouter `.env`, la base `var/vericlaim.sqlite3`, les poids des modèles
(`*.pt`, `*.ckpt`) et les certificats.

## 2. Créer l'historique en petits commits

```powershell
git config user.name  "Votre nom GitHub"
git config user.email "votre-email-github@exemple.com"
powershell -ExecutionPolicy Bypass -File scripts\make_commits.ps1
```

Le script crée 17 commits dans un ordre logique : squelette, EvidenceStore, ingestion, classifieur de documents,
OCR et constat, vision, agents, vérification croisée, fraude, arbitre et RAG, pipeline, base de données, interface web,
évaluation, comparaison des modèles, documentation. Les étapes sans changement sont sautées. Il refuse de continuer si
un fichier `.env`, `.sqlite3`, `.pt`, `.ckpt` ou `.pem` n'est pas ignoré.

Chaque commit porte **l'identité Git de la personne qui lance le script**. Si plusieurs membres de l'équipe ont écrit
des parties différentes, chacun peut lancer seulement ses étapes, depuis son poste, sur la même branche :

```powershell
git pull                                                          # récupérer les commits des autres
powershell -ExecutionPolicy Bypass -File scripts\make_commits.ps1 -First 6 -Last 8   # ex. : vision, agents, vérification
git push
```

Sous Linux ou macOS : `bash scripts/make_commits.sh 6 8`.

## 3. Publier

```powershell
git push -u origin BRANCH_OBORO
```

Ensuite, poussez régulièrement : `git add <fichiers>`, `git commit -m "..."`, `git push`.

## Avant chaque push

- `git status` : aucun `.env`, aucune base `.sqlite3`, aucun poids de modèle, aucune donnée personnelle.
- `python -m pytest -q` passe.
