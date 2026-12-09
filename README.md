# VeriClaim Hackathon

> **Solution de l'equipe AIAC24** (branche `BRANCH_AIAC24`). La documentation du kit de depart suit plus bas.

## Installation et lancement (solution AIAC24)

Prerequis : Python 3.10+. Aucune cle API ni service cloud n'est necessaire.

```powershell
pip install -r requirements.txt

# les 4 cas synthetiques imposes, avec comparaison a expected-results.json
python -m vericlaim dataset

# un dossier quelconque (-v affiche l'EvidenceStore complet)
python -m vericlaim run data/sample-claim/claim.json -v
python -m vericlaim run data/synthetic-dataset/claims.json --claim-id CLM-SYN-003

# tests automatises (4 cas, perturbations, validateur, arbitre aveugle)
python -m pytest -q
```

Les sorties sont ecrites dans `results/` : `example-decision.json`, `synthetic/CLM-SYN-00x.json` (decision, EvidenceStore, clauses retrouvees, trace des etapes), `synthetic-run.txt` et `test-report.txt`.

### Chaine implementee

```text
claim.json -> intake (validation) -> agents : formulaire | police | image | document
           -> EvidenceStore (valide contre contracts/evidence-store.schema.json)
           -> audit de coherence -> score de fraude (signaux ponderes et cites)
           -> RAG contractuel (TF-IDF sur les clauses) -> arbitre aveugle (EvidenceStore seul)
           -> validateur de citations (rejet explicite si une citation est inventee) -> decision + projet de lettre
```

| Module | Role |
| --- | --- |
| `vericlaim/intake.py` | Validation du dossier, pieces manquantes ou non supportees (`invalid_input`) |
| `vericlaim/agents/` | Agents specialises : formulaire, police, image (qualite et dommage), document (devis PDF/texte) |
| `vericlaim/consistency.py` | Croisement des modalites : dates, montants, zones, gravite |
| `vericlaim/fraud.py` | Score explicable `1 - (1-base) * prod(1-poids)`, seuil de revue 0.5 |
| `vericlaim/contract.py` | Decoupage du contrat en clauses et recherche TF-IDF |
| `vericlaim/arbiter.py` | Decision a partir de l'EvidenceStore uniquement, chaque affirmation cite ses preuves |
| `vericlaim/validator.py` | Schema JSON, citations existantes, formulations accusatoires interdites |
| `vericlaim/orchestrator.py` | Orchestrateur deterministe : ordre fixe, retries, etats d'erreur, trace |

### Resultats sur les 4 cas imposes

| Cas | Decision | Route | Fraude | Citations clauses |
| --- | --- | --- | --- | --- |
| CLM-SYN-001 | covered (1550 EUR = 1850 - 300) | automatic | 0.05 low | C-01, C-05 |
| CLM-SYN-002 | undetermined | human_review | unknown | C-03 |
| CLM-SYN-003 | undetermined | fraud_review | 0.77 high | C-01, C-04 |
| CLM-SYN-004 | not_covered | automatic | 0.05 low | C-02 |

### Evaluation sur des dossiers jamais vus

Protocole complet : [docs/EVALUATION_PROTOCOL.md](docs/EVALUATION_PROTOCOL.md). Journal des corrections : [docs/EVALUATION_LOG.md](docs/EVALUATION_LOG.md).

```powershell
python scripts/generate_eval_set.py          # regenere data/eval/dev (48) et data/eval/test (96)
python -m vericlaim evaluate --split test    # -> results/eval/test/report.md
```

| Split test (96 dossiers, passage unique, code gele) | Valeur | IC 95 % |
| --- | ---: | ---: |
| Decision et route correctes | 53.1 % | [43 ; 63] |
| Taux de revue humaine (attendu 46.9 %) | 78.1 % | [70 ; 87] |
| Precision des decisions automatiques | 90.5 % (19/21) | [71 ; 97] |
| Fraude : precision / rappel | 100 % (12/12) / 48 % (12/25) | [76 ; 100] / [30 ; 67] |
| Citations valides | 100 % | - |
| Latence p95 / cout | ~20-30 ms / ~0 USD (CPU, aucun appel API) | - |

Le split dev (sur lequel les corrections ont ete faites) atteint 93.8 %. L'ecart avec le test mesure la generalisation limitee de l'extraction par regles a des formulations nouvelles : les causes sont detaillees dans le journal.

---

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