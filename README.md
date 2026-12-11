**Deliverables:**

- Online demo, no installation needed: https://vericlaim-demo-zb.azurewebsites.net/

<a href="https://vericlaim-demo-zb.azurewebsites.net/"><img src="docs/img/1796947665479_image.png" alt="VeriClaim demo sign-in screen" width="320"></a>
<a href="https://vericlaim-demo-zb.azurewebsites.net/"><img src="docs/img/demo-dashboard.jpg" alt="VeriClaim live monitor dashboard" width="320"></a>
<a href="https://vericlaim-demo-zb.azurewebsites.net/"><img src="docs/img/VeriClaim_2_Reclamations_step_by_step.jpg" alt="VeriClaim claim review, step by step" width="320"></a>
<a href="https://vericlaim-demo-zb.azurewebsites.net/"><img src="docs/img/1796948039696_image.png" alt="VeriClaim claim declaration form" width="320"></a>

- **Team:** Impact Makers
- **Branch:** `team-impact-makers` on [BAQLOULZINEB/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge](https://github.com/BAQLOULZINEB/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge)
- **Organizers' original README:** on the [`main` branch](https://github.com/BendaoudHamza/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge/blob/main/README.md)

## Architecture

![Architecture VeriClaim](docs/img/1796949388172_image.png)

VeriClaim reçoit un dossier de sinistre automobile (formulaire, devis, photos, contrat) et produit une décision traçable : couvert / non couvert / indéterminé, un routage (automatique, revue humaine, revue fraude), un montant éligible, des signaux de fraude explicables et un projet de lettre.

```
Dossier de sinistre
   │
   ▼
Intake & validation (ClaimInput, Pydantic)  ── invalid_input / low_quality
   │
   ▼
Coordinateur (code, DAG fixe, sans LLM)
   │
   ├── Agent formulaire  → preuves ev-form-*
   ├── Agent document    → ev-pdf-* (ou extraction_failed)
   ├── Agent image       → ev-image-* (zone, gravité)
   └── Agent contrat RAG → ev-contract-* (BM25 sur clauses C-01…C-05)
   │
   ▼            ┄┄┄ frontière aveugle : aucun fichier brut ne passe ┄┄┄
EvidenceStore (ev-*, fraud score, consistency)
   │
   ▼
Auditeur de cohérence → Agrégateur de fraude
   │
   ▼
Arbitre aveugle (table de décision ; LLM optionnel sur cas ambigus)
   │
   ▼
Validateur de citations ── citation invalide → régénération (N max) → revue humaine
   │
   ▼
Sorties : automatic | human_review | fraud_review  +  decision.json, lettre, trace
```

Principes : déterministe pour décider, probabiliste à la marge ; un signal n'est jamais une preuve ; toute décision cite un `evidence_id` existant ; une sortie invalide est rejetée et reste observable.

## Commandes

Prérequis : **Python 3.11** exactement et [uv](https://docs.astral.sh/uv/).

```bash
# Installation
uv sync

# Lancer la chaîne sur les 4 cas synthétiques (résultats dans results/)
uv run python -m vericlaim run data/synthetic-dataset --all

# Lancer le dossier de démonstration
uv run python -m vericlaim run data/sample-claim

# Tests et lint
uv run pytest -q
uv run ruff check .

# Console d'audit (Client / Employé / Jury) sur http://127.0.0.1:8765
cd ui && npm ci && npm run build && cd ..
uv run python -m vericlaim serve

# Docker (une commande) sur http://localhost:7860
docker build -t vericlaim-demo .
docker run --rm -p 7860:7860 vericlaim-demo
```

Lettre par LLM (facultatif, sans clé la lettre type est utilisée) : copier `.env.example` en `.env`, renseigner `LLM_BASE_URL`, `LLM_API_KEY` (jeton GitHub fine-grained, permission « Models: read ») et `LLM_MODEL`, puis :

```bash
uv run python -m vericlaim llm-check
```

Node.js 20.19+ ou 22.12+ est requis pour compiler la console `ui/`.

## Soumission vers le dépôt central

Copie du prototype (dépôt de développement `vericlaim-dev`) vers la branche d'équipe du dépôt central :

    git clone https://github.com/BAQLOULZINEB/vericlaim-dev.git
    git clone https://github.com/BendaoudHamza/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge.git central
    cd central
    git checkout -b team-impact-makers
    rsync -a --delete --exclude .git ../vericlaim-dev/ ./
    mkdir -p screenshots   # y placer les 4 captures VeriClaim_*.jpg
    git add -A
    git status             # vérifier qu'aucun .env, fichier Kaggle, data/vehide/ ni poids de modèle n'apparaît
    git commit -m "VeriClaim prototype - Team Impact Makers"
    git push -u origin team-impact-makers

# VeriClaim Hackathon

VeriClaim est un prototype de tri et d'arbitrage de sinistres d'assurance. Le systeme recoit un dossier de sinistre automobile et produit une decision traceable, un score de risque de fraude et un projet de lettre.

Ce depot est le kit de depart des equipes. Il contient le sujet, le perimetre recommande, les contrats d'echange, un dossier de demonstration et la grille d'evaluation.

## Demarrage rapide

1. Lire [BRIEF.md](BRIEF.md), puis choisir un niveau d'ambition.
2. Prendre connaissance du contrat [contracts/evidence-store.schema.json](contracts/evidence-store.schema.json).
3. Executer la chaine sur [data/sample-claim](data/sample-claim/).
4. Mesurer le resultat avec [EVALUATION.md](EVALUATION.md).
5. Pour noter les equipes, suivre [EVALUATOR_GUIDE.md](EVALUATOR_GUIDE.md).
6. Completer [SUBMISSION.md](SUBMISSION.md) avant la soutenance.
7. Pour le workflow des branches et les acces directs, suivre [COLLABORATION.md](COLLABORATION.md).
8. Pour les resultats et metriques a fournir, suivre [RESULTS_EXPECTATIONS.md](RESULTS_EXPECTATIONS.md).

## Travail demande aux equipes

Construire un prototype qui transforme un dossier de sinistre automobile en decision exploitable et verifiable.

Le prototype doit au minimum :

- recevoir et valider un dossier de sinistre ;
- analyser au moins deux modalites, par exemple formulaire + image ou formulaire + document ;
- produire des conclusions structurees dans l'EvidenceStore ;
- rechercher les clauses pertinentes du contrat et citer les preuves utilisees ;
- calculer un score de risque de fraude avec des signaux explicables ;
- prendre une decision ou orienter le dossier vers une revue humaine ;
- gerer au moins un fichier manquant, une information contradictoire ou une sortie invalide ;
- fournir une demonstration, des tests et des mesures ;
- documenter les choix techniques, les limites, la latence et le cout estime.

Les equipes peuvent choisir le niveau de base, intermediaire ou avance decrit dans [BRIEF.md](BRIEF.md). Elles doivent privilegier une chaine complete et mesuree plutot qu'une couverture superficielle de toutes les modalites.

## Dataset principal recommande

Le projet recommande **VehiDE** pour l'analyse des dommages automobiles. Il contient environ 13 945 photos haute resolution et plus de 32 000 instances annotees. La page du dataset indique une licence Apache 2.0. Les instructions de telechargement reproductibles sont dans [data/vehide/README.md](data/vehide/README.md).

Les images ne sont pas incluses dans GitHub en raison de leur taille ; chaque equipe les telecharge localement.

Le pack de cas synthetiques inclut aussi des declarations, polices, clauses de contrat et resultats attendus pour tester le flux complet : [data/synthetic-dataset/README.md](data/synthetic-dataset/README.md).



## Principes non negociables

- Les donnees de demonstration sont synthetiques : ne jamais deposer de donnees personnelles reelles.
- L'arbitre ne lit que l'EvidenceStore, jamais les pieces brutes.
- Toute affirmation de decision doit citer un `evidence_id` existant.
- Une sortie invalide doit etre rejetee explicitement et rester observable.
- Les secrets restent dans un fichier `.env` local et ne sont jamais commites.

## Structure

```text
BRIEF.md                 Sujet et objectifs
ARCHITECTURE.md          Architecture cible et flux de demo
DATASETS.md              Donnees autorisees et regles de confidentialite
EVALUATION.md            Mesures et grille de notation
SUBMISSION.md            Checklist de rendu des equipes
EVALUATOR_GUIDE.md       Procedure de notation commune
contracts/               Contrats JSON de l'interface entre agents
data/sample-claim/       Dossier synthetique de demonstration
data/synthetic-dataset/  Cas, polices et contrat synthetiques
data/vehide/             Instructions pour le dataset image principal
```

## Services optionnels

Une implementation locale est acceptable. Les services suivants sont facultatifs : un fournisseur LLM, Supabase pour la persistance et Langfuse pour la tracabilite. Les equipes doivent documenter leurs choix et les limites de leur prototype.

## Licence des donnees

Chaque equipe doit verifier la licence des jeux de donnees externes utilises et l'indiquer dans sa presentation. Le dossier `data/sample-claim` est synthetique et fourni uniquement pour la demonstration.
