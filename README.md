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

## Prototype VeriClaim (equipe)

Python 3.11. Depuis la racine du depot :

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest -q
```

Aucune cle API n'est necessaire : sans `LLM_API_KEY`, le projet fonctionne en mode hors ligne. Copier `.env.example` vers `.env` pour configurer un fournisseur.

### Lancer le pipeline complet (Task 09)

```powershell
python -m vericlaim.pipeline data/synthetic-dataset/claims.json                  # pipeline complet + decision
python -m vericlaim.pipeline data/heldout/claims.json --policies data/heldout/policies.json
python -m vericlaim.pipeline data/synthetic-dataset/claims.json --extract-only   # EvidenceStore seul (Task 04)
```

Chaque sinistre produit dans `runs/<claim_id>/` : `evidence-store.json` (EvidenceStore valide, blocs fraude et coherence calcules), `result.json` (statuts, etapes, informations manquantes, avertissements, `decision_status`) et `decision.json` (decision validee) ou `decision.rejected.json` (citation invalide). Etapes : intake, formulaire/police, document (PDF + OCR), image, contrat, coherence, fraude, decision aveugle, validation des citations. Hors ligne, sans cle API. Exemple : [results/example-decision.json](results/example-decision.json) (CLM-SYN-001, `covered`, 1550 EUR).

### Perturbations controlees (issue #6)

```powershell
python -m vericlaim perturb CLM-SYN-001 --swap-estimate backdated     # devis anti-date -> revue fraude (C-04)
python -m vericlaim perturb CLM-SYN-001 --shift-date +8d              # ou une date ISO
python -m vericlaim perturb CLM-SYN-001 --drop estimate               # ou photo -> revue humaine (C-03)
python -m vericlaim perturb CLM-SYN-001 --corrupt estimate            # ou photo -> extraction_failed
python -m vericlaim perturb CLM-SYN-001 --swap-image front-bumper     # conflit image / devis
python -m vericlaim perturb CLM-SYN-001 --inject-fake-citation        # ou irrelevant -> citation_invalid
```

Le dossier est copie dans un espace temporaire (les fichiers d'origine ne sont jamais modifies), puis traite deux fois par le pipeline complet : tel quel et perturbe. La commande affiche les deux decisions cote a cote, les etats d'erreur d'`ARCHITECTURE.md` declenches et le nombre de preuves formulaire/police conservees. Les sorties vont dans `runs/perturb/<claim_id>/{baseline,perturbed}/`. Les perturbations se combinent ; `<claim>` peut aussi etre un fichier JSON contenant un seul dossier. `python -m vericlaim run ...` equivaut a `python -m vericlaim.pipeline ...`, et tout fichier de dossiers inconnu passe avec `--policies` et `--allowed-root`.

### OCR (optionnel) : Tesseract

Les PDF scannes (pages sans texte numerique) sont lus avec Tesseract. `pytesseract` est installe par `requirements.txt`, mais le moteur Tesseract est un programme separe :

- Windows : installer le build UB Mannheim (https://github.com/UB-Mannheim/tesseract/wiki) en cochant la langue **French** ; si `tesseract` n'est pas dans le `PATH`, renseigner `TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe` dans `.env`.
- macOS : `brew install tesseract tesseract-lang` ; Debian/Ubuntu : `sudo apt install tesseract-ocr tesseract-ocr-fra`.
- Verification : `tesseract --list-langs` doit afficher `fra` et `eng`.

Sans Tesseract, tout fonctionne : un PDF scanne est signale `extraction_failed` avec la raison, et le test OCR reel est ignore (`skipped`).

### Contrat : clauses et regles de couverture (Task 05)

```powershell
python -m vericlaim.pipeline data/synthetic-dataset/claims.json --contract   # ajoute les preuves ev-contract-c-0x
python -m vericlaim.contract                                                  # evaluation sur les 4 cas (recall@k)
python -m vericlaim.contract --bm25-only                                      # sans modele d'embedding
```

Les regles de couverture (dates de police, garantie, exclusion C-02, preuves manquantes C-03, franchise C-05) sont deterministes et ne lisent que l'EvidenceStore. La recherche hybride (BM25 + `BAAI/bge-small-en-v1.5`, fusion RRF, en memoire) fournit et verifie le texte exact de chaque clause. Le modele (~130 Mo) est telecharge une fois puis mis en cache ; sans lui, la recherche passe en BM25 seul et le signale. La clause C-04 (revue fraude) est decidee apres l'analyse fraude/coherence.

### Decision aveugle et validation des citations (Task 06)

`vericlaim.adjudicator.decide(store)` decide a partir de l'EvidenceStore seul (aucune lecture de fichier, d'image ou du contrat ; teste avec les pieces jointes supprimees et `open` desactive). Regles par priorite : exclusion C-02, hors periode ou garantie absente (C-01), preuve manquante C-03 (revue humaine, risque `unknown`), score >= 0.60 ou contradiction materielle C-04 (revue fraude), score moyen / ambiguite / confiance < 0.70 (revue humaine), sinon `covered` avec `devis - franchise`. Chaque decision porte une explication structuree `{statement, kind, cites}` ; le validateur `vericlaim.citations` rejette les identifiants inventes (`ev-fake-999`) et les identifiants reels mais hors sujet, et la decision refusee est ecrite dans `decision.rejected.json` (`citation_invalid`). Un signal de fraude n'est jamais presente comme une preuve.

Le paquet `vericlaim/` contient les contrats de donnees partages (`vericlaim/models/`) et la validation de l'EvidenceStore contre le schema officiel (`vericlaim/validation.py`). Voir [docs/contracts.md](docs/contracts.md).
