# VeriClaim — rendu Tensor Duo

**Pour la soutenance, ouvrir [la démonstration hors ligne](demonstration.html) dans un navigateur.** Elle présente les captures du portail, puis les sorties des agents sur les quatre dossiers synthétiques. Le [conducteur de six minutes](SOUTENANCE.md) indique où cliquer et quelle preuve montrer.

### Exécuter le prototype

Le fichier `vericlaim.bundle` est un dépôt Git autonome. Depuis ce dossier, avec Git et Docker Desktop démarré, exécuter dans PowerShell :

```powershell
git clone ./vericlaim.bundle VeriClaim
cd VeriClaim
docker compose up -d --build --wait
```

Le premier démarrage télécharge les images et dépendances. Le dépôt contient les sources de cette version et les pièces synthétiques. L’espace client s’ouvre sur http://127.0.0.1:3000/ et la file agent sur http://127.0.0.1:3000/agent. Les références visibles dans les captures appartiennent à l’instance de démonstration. Un nouveau dépôt génère sa propre référence. Le README du projet décrit également le lancement sans Docker.

### Rejouer l’évaluation

Depuis le clone, avec Python 3.11 ou 3.12 :

```powershell
py -m venv .venv
.\.venv\Scripts\python -m pip install -r backend/requirements-dev.txt
.\.venv\Scripts\python scripts/evaluate_workflow.py
```

Le mode local exécute les API FastAPI en mémoire, sans clé. Il écrit les sorties détaillées dans `results/global-workflow-validation.json` et renvoie un code non nul en cas d’écart. Pour évaluer les services démarrés dans Docker sur leurs ports par défaut, ajouter `--docker`. Le raisonneur, l’agrégateur, l’auditeur, l’arbitre et le rédacteur acceptent une configuration LLM facultative. Le client utilise Groq, avec `openai/gpt-oss-20b` par défaut. Pour l’activer, copier `.env.example` en `.env`, renseigner la clé localement et recréer le backend.

### Pièces du rendu

| Demande du jury | Pièce à ouvrir |
|---|---|
| Installation, exécution, schémas Python et tests | Dépôt portable `vericlaim.bundle` et commandes ci-dessus |
| Dossier entrant, police, contrat et devis | [Dossiers](donnees/claims.json), [polices](donnees/policies.json), [clauses](donnees/auto-policy-synthetic.md), [devis](donnees/repair-estimate.txt) |
| Contrat d’échange et entrée exacte de l’arbitre | [Schéma commun](preuves/evidence-store.schema.json), [EvidenceStore enrichi pour 001](preuves/evidence-store.json) |
| Décision citée et courrier proposé | [Décision 001](preuves/example-decision.json), [brouillon de lettre](preuves/example-letter.json) |
| Signaux, contradictions, abstentions, perturbations | [Sorties des sept exécutions locales](preuves/global-workflow-validation.json) |
| Mesures, risques et coût | [Autoévaluation](EVALUATION-FINALE.md), [métriques du boosting](preuves/fraud_metrics.json) |
| Démonstration de 5 à 8 minutes | [Parcours interactif](demonstration.html), [conducteur](SOUTENANCE.md), [six captures du portail](captures/) |

Le prototype cible des données synthétiques, avec revue manuelle dans le portail. Les API des agents sont évaluées par un adaptateur de test qui lit le formulaire et le devis TXT et charge des observations visuelles de référence. Les captures du portail utilisent uniquement le devis. Les résultats d’agents présentés proviennent du banc d’essai.

Le bundle correspond aux sources de la demonstration avant la fusion des nouveaux agents. Les sources fusionnees figurent sur BRANCH_Tensor-Duo.
