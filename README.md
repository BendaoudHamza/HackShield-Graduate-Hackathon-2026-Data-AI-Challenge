# VeriClaim : tri et arbitrage tracables de sinistres automobiles

VeriClaim recoit un dossier de sinistre automobile (formulaire, police, devis PDF, photos) et produit une decision tracable : `covered`, `not_covered` ou `undetermined`. La decision est accompagnee d'un routage (automatique, revue humaine, revue fraude), d'un score de risque de fraude explique par des signaux, et d'une explication dont chaque phrase cite des preuves verifiables.

Prototype de l'equipe Mohssine & Anouar pour le AXA HackShield Graduate Hackathon 2026 (E2 Data & AI, niveau avance). Branche de rendu : **`BRANCH_89`**. Tout tourne **hors ligne par defaut, sans cle API, pour 0 EUR** (avec adaptateur vision local/cloud optionnel pour les photos reelles PNG/JPG).

| Resultat (jeu held-out gele, 32 dossiers jamais utilises pour le reglage) | Valeur |
| --- | --- |
| Exactitude de la decision / du routage | 100 % / 100 % |
| Citations obligatoires toutes presentes | 90,6 % (29/32, voir [Limites](#limites-connues)) |
| Decisions avec une citation invalide | 0 % |
| Revue fraude : precision / rappel / F1 | 100 % / 100 % / 100 % (9 VP, 0 FP, 0 FN) |
| Extraction des champs du devis (montant, date, zones) | 100 % |
| Latence par dossier p50 / p95 | 0,51 s / 0,60 s |
| Cout API par dossier | 0 EUR |

Chiffres complets : [results/metrics.json](results/metrics.json). Rapport : [report/VeriClaim_Report.pdf](report/VeriClaim_Report.pdf). Slides de soutenance : [report/VeriClaim_Slides.pdf](report/VeriClaim_Slides.pdf).

## Sommaire

- [Installation](#installation)
- [Commandes](#commandes)
- [Architecture](#architecture)
- [EvidenceStore et contrats](#evidencestore-et-contrats)
- [Matrice des conflits entre modalites](#matrice-des-conflits-entre-modalites)
- [Choix techniques et exclusions volontaires](#choix-techniques-et-exclusions-volontaires)
- [Evaluation](#evaluation)
- [Latence et cout](#latence-et-cout)
- [Donnees et licences](#donnees-et-licences)
- [Limites connues](#limites-connues)
- [Questions de soutenance](#questions-de-soutenance)
- [Kit d'origine du hackathon](#kit-dorigine-du-hackathon)

## Installation

### Prerequis

- **Python 3.11**.
- **Tesseract OCR** avec la langue **French** (`fra`), utilise uniquement pour les PDF scannes :
  - Windows : build UB Mannheim (https://github.com/UB-Mannheim/tesseract/wiki), cocher **French** a l'installation. Si `tesseract` n'est pas dans le `PATH`, renseigner `TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe` dans `.env` ;
  - macOS : `brew install tesseract tesseract-lang` ;
  - Debian/Ubuntu : `sudo apt install tesseract-ocr tesseract-ocr-fra` ;
  - verification : `tesseract --list-langs` doit afficher `fra` et `eng`.

  Sans Tesseract, tout fonctionne : un PDF scanne est signale `extraction_failed` avec sa raison et le test OCR reel est ignore (`skipped`). Les chiffres held-out ci-dessus ont ete mesures avec Tesseract (1 devis scanne sur 32).

### Installation

Depuis la racine du depot :

```powershell
# Windows (PowerShell)
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest -q
```

```bash
# macOS / Linux
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q
```

Optionnel : `python -m pip install -r requirements-optional.txt` ajoute `sentence-transformers` pour la recherche dense de clauses (`BAAI/bge-small-en-v1.5`, environ 130 Mo, telecharge une fois puis mis en cache).

### Mode hors ligne et `.env`

**Aucun fichier `.env` n'est necessaire.** Avec l'installation de base (`requirements.txt`), sans `LLM_API_KEY` ni `VERICLAIM_VISION_MODEL`, le projet tourne entierement hors ligne : aucun appel reseau dans le chemin critique. (L'activation optionnelle de `VERICLAIM_VISION_MODEL` envoie les photos raster vers `LLM_BASE_URL` meme sans `LLM_API_KEY`, par ex. vers Ollama local ; l'installation optionnelle de `sentence-transformers` peut telecharger le modele dense au premier usage s'il n'est pas en cache.) `.env` sert seulement a regler des options locales ; on le cree en copiant [.env.example](.env.example), et il n'est jamais commite.

| Variable | Role | Defaut |
| --- | --- | --- |
| `VERICLAIM_RUNS_DIR` | Dossier des sorties par sinistre | `runs` |
| `TESSERACT_CMD` | Chemin de Tesseract s'il n'est pas dans le `PATH` | `tesseract` |
| `VERICLAIM_OCR_LANG` | Langues OCR | `fra+eng` |
| `VERICLAIM_OCR_MIN_CHARS` | Une page PDF avec moins de caracteres numeriques est passee a l'OCR (0 desactive l'OCR) | `20` |
| `VERICLAIM_EMBEDDING_MODEL` | Modele dense de recherche de clauses ; `none` = BM25 seul | `BAAI/bge-small-en-v1.5` |
| `VERICLAIM_VISION_MODEL` | Optionnel : modele vision OpenAI-compatible pour vraies photos PNG/JPG (ex. `qwen2.5vl` local Ollama). Vide = hors ligne (`skipped` -> revue humaine) | vide |
| `LLM_BASE_URL` | Endpoint OpenAI-compatible utilise avec `VERICLAIM_VISION_MODEL` (`LLM_API_KEY` optionnelle en local) | `http://127.0.0.1:11434/v1` |
| `VERICLAIM_VISION_TIMEOUT_S` | Timeout I/O `httpx` (secondes) pour une requete vision ; en cas d'erreur, bascule en `skipped` -> revue humaine | `30` |

Sans `sentence-transformers` ou sans reseau pour le premier telechargement, la recherche passe en BM25 seul et le signale dans les avertissements. La decision ne change pas, car les clauses citees sont choisies par les regles et la recherche ne fait que retrouver et verifier leur texte.

## Commandes

`python -m vericlaim run ...` est equivalent a `python -m vericlaim.pipeline ...`.

### Un seul dossier, ou un dossier inconnu

```powershell
python -m vericlaim run data/sample-claim/claim.json      # un seul dossier (CLM-DEMO-001)
python -m vericlaim run chemin/vers/claims.json --policies chemin/vers/policies.json --allowed-root chemin/vers/dossier
```

`run` accepte un fichier contenant un seul dossier ou une liste. Un fichier de dossiers jamais vu passe directement avec ses polices (`--policies`) ; les pieces jointes ne sont lues qu'a l'interieur de `--allowed-root` (par defaut `data/`).

### Les 4 cas du jeu de developpement

```powershell
python -m vericlaim run data/synthetic-dataset/claims.json
```

| Cas | Decision | Routage | Risque fraude | Clauses citees | Montant |
| --- | --- | --- | --- | --- | --- |
| `CLM-SYN-001` | `covered` | automatique | faible (0,00) | C-01, C-05 | 1550 EUR (1850 - franchise 300) |
| `CLM-SYN-002` | `undetermined` | revue humaine | `unknown` | C-03 (devis manquant) | - |
| `CLM-SYN-003` | `undetermined` | revue fraude | eleve (0,65) | C-01, C-04 | - |
| `CLM-SYN-004` | `not_covered` | automatique | faible (0,00) | C-02 (exclusion mecanique) | - |

Chaque dossier produit dans `runs/<claim_id>/` :

- `evidence-store.json` : EvidenceStore valide, avec les blocs fraude et coherence calcules ;
- `result.json` : statuts, etapes, informations manquantes, avertissements et `decision_status` ;
- `decision.json` (decision validee) ou `decision.rejected.json` (citation invalide) ;
- `letter.md` : projet de lettre de decision deterministe (francais, Markdown), genere uniquement a partir d'une decision validee et ne citant que les identifiants de `decision.citations` (supprime en cas de rejet).

Exemple : [results/example-decision.json](results/example-decision.json). La commande sort avec le code 1 si une decision est rejetee ou refusee.

Autres modes :

```powershell
python -m vericlaim run data/heldout/claims.json --policies data/heldout/policies.json --allowed-root data/heldout
python -m vericlaim run data/synthetic-dataset/claims.json --extract-only --runs-dir runs/extract             # EvidenceStore seul
python -m vericlaim run data/synthetic-dataset/claims.json --extract-only --contract --runs-dir runs/extract  # + preuves de clauses
python -m vericlaim.contract                  # evaluation de la recherche de clauses (recall@k)
python -m vericlaim.contract --bm25-only
```

### Perturbations controlees (`perturb`)

```powershell
python -m vericlaim perturb CLM-SYN-001 --swap-estimate backdated     # devis anti-date -> revue fraude (C-04)
python -m vericlaim perturb CLM-SYN-001 --shift-date +8d              # ou -3d, ou une date ISO
python -m vericlaim perturb CLM-SYN-001 --drop estimate               # ou photo -> revue humaine (C-03)
python -m vericlaim perturb CLM-SYN-001 --corrupt estimate            # ou photo -> extraction_failed
python -m vericlaim perturb CLM-SYN-001 --swap-image front-bumper     # conflit image / devis
python -m vericlaim perturb CLM-SYN-001 --inject-fake-citation        # ou irrelevant -> citation_invalid
```

Le dossier est copie dans un espace temporaire, donc les fichiers d'origine ne sont jamais modifies. Il est ensuite traite deux fois par le pipeline complet : tel quel, puis perturbe. La commande affiche les deux decisions cote a cote, les etats d'erreur declenches et le nombre de preuves formulaire/police conservees. Les perturbations se combinent, et `<claim>` peut aussi etre un fichier JSON contenant un seul dossier. Les sorties vont dans `runs/perturb/<claim_id>/{baseline,perturbed}/`. Resultats attendus par option : [docs/contracts.md](docs/contracts.md#perturbations-vericlaimperturb-issue-6).

### Evaluation

```powershell
python -m vericlaim eval                       # dev + held-out gele -> results/metrics.json + results/charts/
python -m vericlaim eval --no-charts
python -m vericlaim eval --build-report report # regenere aussi le rapport et les slides PDF
```

L'evaluation force le mode hors ligne (pas de LLM, recherche BM25 seule). L'empreinte du manifeste SHA-256 du held-out et le commit sont enregistres dans les metadonnees, et `tests/test_heldout_manifest.py` verifie chaque fichier contre ce manifeste.

### Tests

```powershell
python -m pytest -q
```

La suite couvre les 4 cas d'acceptation, toutes les perturbations, l'arbitre aveugle avec les pieces supprimees et tout acces fichier ou reseau rendu impossible, le rejet des citations inventees et hors sujet, l'OCR, le held-out et le CLI.

### Interface web (revue et metriques)

```powershell
python -m vericlaim.api                     # lance le portail sur http://127.0.0.1:8000
python -m vericlaim.api --port 8080 --runs-dir runs
```

Le backend FastAPI ([vericlaim/api](vericlaim/api)) sert un portail HTML/JS/CSS autonome ([vericlaim/api/ui/index.html](vericlaim/api/ui/index.html), sans Node ni CDN, 100 % hors ligne) :

- **Revue des dossiers** : liste des sinistres, flux visuel du pipeline avec frontiere aveugle, jauge de risque de fraude, explications structurees a citations cliquables (surlignage dans l'EvidenceStore, texte exact des clauses et apercu des pieces), projet de lettre de decision (`letter.md`) avec bouton de copie, perturbations en un clic (`POST /claims/{id}/perturb` : devis anti-date, echange d'image, PDF corrompu, citation inventee ou hors sujet avec bandeau rouge `citation_invalid`, reinitialisation), televersement d'une vraie photo PNG/JPG/SVG (`POST /claims/{id}/upload-photo`, bouton *Upload Photo*) et formulaire de revue humaine persiste dans `runs/<claim_id>/review.json` (`POST /claims/{id}/review`).
- **Evaluation et metriques** : onglet alimente par `GET /metrics` ([results/metrics.json](results/metrics.json)) et `GET /metrics/charts/*.png`, sans aucun chiffre code en dur.

## Architecture

```text
claims.json + polices + pieces jointes
        |
        v
  Intake (validation, chemins surs, types de fichiers)   -> invalid_input
        |
        v
  Orchestrateur deterministe (code, pas un LLM)
        |                 |                     |
        v                 v                     v
  Formulaire/police   Document (PDF,         Image (SVG : metadonnees
  (registre)          PyMuPDF + OCR)         niveau A + pixels niveau B)
        \                 |                     /
         v                v                    v
                   EvidenceStore (preuves typees, avec source et confiance)
                          |
        +-----------------+------------------+
        v                 v                  v
  Contrat (regles     Audit de coherence   Score de fraude
  C-01..C-05 + texte  (conflits entre      (signaux ponderes
  des clauses)        modalites)           explicables)
        \                 |                  /
         v                v                 v
              Arbitre aveugle (lit l'EvidenceStore seul)
                          |
                          v
          Validateur de citations type   -> citation_invalid (decision rejetee)
                          |
                          v
          decision.json : decision, routage, risque, explication citee
```

| Etape | Module | Role |
| --- | --- | --- |
| intake | [vericlaim/intake](vericlaim/intake) | Valide le dossier, resout les pieces jointes dans `allowed_root`, rejette les types non supportes |
| formulaire/police | [vericlaim/agents/form_policy.py](vericlaim/agents/form_policy.py) | Transcrit le formulaire et la police en preuves `ev-form-*`, `ev-policy-*` |
| document | [vericlaim/agents/document.py](vericlaim/agents/document.py), [estimate.py](vericlaim/agents/estimate.py), [ocr.py](vericlaim/agents/ocr.py) | Lit le texte du PDF, passe a l'OCR si la page est scannee, puis extrait montant, date, zones, reference et vehicule du devis |
| image | [vericlaim/agents/image.py](vericlaim/agents/image.py) | SVG hors ligne (niveau A metadonnees + niveau B pixels) ; photos PNG/JPG en `skipped` hors ligne ou via adaptateur vision optionnel (confiance figee a 0,65) |
| contrat | [vericlaim/contract](vericlaim/contract) | Regles de couverture deterministes, puis recherche hybride (BM25 + dense, fusion RRF) du texte exact des clauses |
| coherence | [vericlaim/consistency.py](vericlaim/consistency.py) | Conflits entre modalites : chronologie, montants, zones, images, franchise |
| fraude | [vericlaim/fraud.py](vericlaim/fraud.py) | Somme de signaux ponderes, plafonnee a 1 ; bandes faible < 0,30 <= moyen < 0,60 <= eleve |
| arbitre | [vericlaim/adjudicator.py](vericlaim/adjudicator.py) | Fonction pure de l'EvidenceStore, regles de priorite 1 a 7 |
| citations | [vericlaim/citations.py](vericlaim/citations.py) | Verifie que chaque citation existe et soutient le type d'affirmation qui la porte |
| lettre | [vericlaim/letter.py](vericlaim/letter.py) | Projet de lettre deterministe en francais (`letter.md`) rendu depuis `Decision` seul, avec garde-fou anti-citation inventee |
| orchestrateur | [vericlaim/pipeline](vericlaim/pipeline) | Execute les extracteurs en parallele (`ThreadPoolExecutor`, ordre deterministe garanti) puis l'analyse et l'ecriture atomique des sorties |
| portail web | [vericlaim/api](vericlaim/api) | API FastAPI locale et portail HTML autonome de revue, perturbations, upload photo, lettre et metriques |

Etats d'erreur d'[ARCHITECTURE.md](ARCHITECTURE.md) produits : `invalid_input`, `low_quality`, `extraction_failed`, `citation_invalid`, `needs_human_review`.

## EvidenceStore et contrats

- Schema officiel : [contracts/evidence-store.schema.json](contracts/evidence-store.schema.json). Chaque store est valide contre ce schema ([vericlaim/validation.py](vericlaim/validation.py)).
- Modeles Pydantic partages : [vericlaim/models](vericlaim/models) (preuves, decision, explication structuree, decision rejetee, resultat de traitement).
- Documentation des interfaces et des identifiants de preuves : [docs/contracts.md](docs/contracts.md).

Une preuve porte un `evidence_id` stable (`ev-form-incident-date`, `ev-pdf-estimate-amount`, `ev-image-front-damage`, `ev-contract-c-05`...), sa source, sa valeur, sa confiance et un statut (`ok`, `missing`, `low_quality`, `extraction_failed`, `skipped`). Une decision contient `reasoning: [{statement, kind, cites}]` : chaque affirmation a un type (`coverage`, `exclusion`, `evidence_gap`, `chronology`, `fraud_risk`, `amount`...) et cite ses preuves.

## Matrice des conflits entre modalites

La matrice complete se trouve dans [docs/conflict-matrix.md](docs/conflict-matrix.md). Pour chaque paire de modalites, elle donne les identifiants compares, le seuil, la gravite, le signal de fraude et l'impact sur le routage. En resume :

| Paire | Controle | Seuil | Effet |
| --- | --- | --- | --- |
| Formulaire x formulaire | Date de declaration anterieure au sinistre (`declared_at < incident_date`) | strictement avant | contradiction materielle, revue fraude C-04 |
| Formulaire x devis | Devis date avant le sinistre | strictement avant | contradiction materielle, signal 0,35, revue fraude C-04 |
| Formulaire x devis | Montant declare / devis | ratio > 1,50 ou < 0,67 | materielle, signal 0,30, revue fraude C-04 |
| Formulaire x devis | Ecart modeste | 1,15 < ratio <= 1,50 ou 0,67 <= ratio < 0,87 | mineure, revue humaine |
| Formulaire x devis | Panne mecanique et reparation de carrosserie | vocabulaire exterieur | materielle, mais l'exclusion C-02 decide (refus automatique) |
| Devis x devis | Plusieurs totaux ou dates distincts | plus d'une valeur | materielle, revue fraude C-04 |
| Formulaire x police | Franchise declaree differente | valeurs differentes | mineure ; la police fait foi pour C-05 |
| Formulaire x police | Sinistre hors periode | bornes incluses | refus automatique C-01 |
| Formulaire x police | Police recente / declaration tardive | < 30 jours / > 30 jours | signal 0,10 chacun |
| Devis ou formulaire x image | Vue intacte de la zone declaree, ou degat du cote oppose | zone reconnue | materielle, signal 0,15, revue fraude C-04 |
| Devis ou formulaire x image | La vue ne montre pas la zone declaree | aucune image ne corrobore | mineure, revue humaine |
| SVG niveau A x niveau B | Metadonnees et pixels en desaccord | indicateurs de degat differents | `low_quality` (confiance 0,55), revue humaine |

Modalite manquante : une piece requise absente ou un devis illisible donne `undetermined / human_review` avec un risque `unknown` (C-03). Hors ligne, une photo raster (PNG/JPG) est marquee `skipped` et envoie le dossier en revue humaine ; avec `VERICLAIM_VISION_MODEL`, l'adaptateur vision produit une preuve `ev-image-<vue>-{damage|clear}` a confiance figee a `0,65` (< `0,70`) : il declenche les controles de conflit inter-modalites mais n'auto-approuve jamais seul un dossier.

## Choix techniques et exclusions volontaires

| Choix | Pourquoi |
| --- | --- |
| Python 3.11, Pydantic v2, jsonschema | Contrats types entre agents et validation contre le schema officiel a chaque etape |
| Orchestrateur et regles deterministes | Le sujet demande que le coordinateur soit du code : memes entrees, memes sorties, decisions auditables |
| PyMuPDF puis Tesseract (`fra+eng`) | Texte numerique exact quand il existe ; OCR seulement pour les pages scannees, avec sa confiance propagee |
| Analyse SVG a deux niveaux (metadonnees + pixels) | Les photos de demonstration sont des SVG synthetiques ; le niveau B ignore les metadonnees et detecte une legende trompeuse |
| BM25 (`rank_bm25`) + `bge-small-en-v1.5` en option, fusion RRF en memoire | 5 clauses : un index en memoire suffit. Le texte retrouve est verifie mot pour mot |
| Score de fraude a signaux ponderes | Chaque point du score vient d'un signal nomme et cite ; le seuil de revue est mesure par balayage |
| pytest, matplotlib | Tests d'acceptation, de perturbation et d'arbitre aveugle ; graphiques d'evaluation |

Exclusions volontaires :

- **Pas de LLM dans l'arbitrage ni dans le chemin critique hors ligne.** Une decision d'assurance doit etre reproductible et ne jamais citer une preuve inventee. L'arbitre reste 100 % deterministe (0 EUR, 0 fuite de donnees). L'adaptateur vision (`VERICLAIM_VISION_MODEL`, local Ollama ou cloud) est strictement optionnel, desactive par defaut, valide par schema JSON strict, plafonne a une confiance de `0,65` (revue humaine obligatoire) et bascule en `skipped` en cas d'indisponibilite.
- **Pas de PyTorch entraine ni de YOLO / fine-tuning.** Il n'y a pas d'images reelles annotees dans le perimetre synthetique, donc un detecteur entraine ne serait pas mesurable honnetement ici. Seul `sentence-transformers` (optionnel) tire PyTorch pour le modele d'embedding.
- **Pas de React / Next.js.** L'interface est un fichier HTML unique servi par FastAPI ([vericlaim/api/ui/index.html](vericlaim/api/ui/index.html)) : rien a compiler, aucun appel reseau et la demonstration reste hors ligne.
- **Pas de base vectorielle (ChromaDB, FAISS), de LangChain/LangGraph, de Supabase, de Langfuse ni de microservices.** Ils n'apportent rien a l'echelle de 5 clauses et d'un traitement local, et ajouteraient des dependances et des secrets.
- **Pas de lettre redigee par un LLM.** Le brouillon [vericlaim/letter.py](vericlaim/letter.py) (`letter.md`) est rendu de maniere deterministe depuis la `Decision` validee uniquement, avec redacteur de garde-fou interdisant tout identifiant absent de `decision.citations`.

## Evaluation

Protocole ([vericlaim/eval](vericlaim/eval), `python -m vericlaim eval`) :

- **Developpement** : les 4 cas de [data/synthetic-dataset](data/synthetic-dataset), utilises pour construire les regles.
- **Held-out gele** : 32 dossiers et 12 polices synthetiques ([data/heldout](data/heldout)), generes par [scripts/make_heldout.py](scripts/make_heldout.py). Les labels ont ete ecrits avant l'execution de l'evaluateur, et un manifeste SHA-256 detecte toute modification. Categories : couverts (8), exclusions (4), pieces manquantes ou degradees (6), signaux de fraude (7), accord ou conflit image/document (4), cas limites benins (3). **Aucune regle n'a ete modifiee apres avoir vu les resultats du held-out.**

| Metrique | Dev (4) | Held-out (32) |
| --- | --- | --- |
| Exactitude de la decision | 100 % | 100 % |
| Exactitude du routage | 100 % | 100 % |
| Citations obligatoires presentes | 100 % | 90,6 % |
| Taux de citations invalides | 0 % | 0 % |
| Revue humaine / revue fraude | 50 % / 25 % | 56 % / 28 % |
| Revue fraude P / R / F1 | 100 % | 100 % (VP 9, FP 0, VN 23, FN 0) |
| Extraction du devis | 100 % | 100 % |
| OCR (devis scanne) | - | 100 % (1 cas) |
| Recall@3 (clauses selectionnees par les regles) | 100 % | 100 % |
| Latence p50 / p95 | 0,56 s / 0,58 s | 0,51 s / 0,60 s |

- **Ablation image** (held-out) : sans l'agent image, l'exactitude des decisions tombe de 100 % a 90,6 % et le F1 de revue fraude de 100 % a 87,5 %. Aucun des 3 cas sensibles a l'image n'est alors detecte, contre 3 sur 3 avec l'image.
- **Seuil de fraude** : a 0,30, le score seul atteint un rappel de 78 % ; a 0,60, 22 %. Le routage reste a 100 %, parce que les contradictions materielles envoient en revue fraude independamment du score. Le score n'est donc pas le seul declencheur.
- **Graphiques** : [results/charts](results/charts) (matrice de confusion, ablation image, decomposition de la latence, balayage du seuil).
- **Perturbations** : chaque option de `perturb` est testee sur `CLM-SYN-001` et produit l'etat attendu. Les 11 preuves formulaire/police sont conservees dans tous les cas.
- **Echecs et degradations par agent** (`stage_failures` dans [results/metrics.json](results/metrics.json)) : comptes par etape (`intake`, `document_extraction`, `image_analysis`, `citation_validation`) incluant les entrees rejetees ou degradees (`intake: 1`, `document_extraction: 2`, `image_analysis: 0`, `citation_validation: 0` sur le held-out ; `0` partout sur dev).
- **Correctifs de surete post-gel** : des garde-fous ont ete ajoutes apres le gel sans modifier l'exactitude des decisions (`100 %`), du routage (`100 %`) ni des citations obligatoires (`29/32`) sur le held-out (les latences et compteurs de stages degrades ont ete rafraichis) : detection de `declared_at < incident_date` (C-04), transparence des conflits/signaux sur les refus automatiques regle 3 (C-01), et revue humaine obligatoire pour toute preuve image sous `0,70` ou ignoree (`skipped`).

## Latence et cout

Mesures sur CPU local, mode hors ligne :

| Mesure | Valeur |
| --- | --- |
| Latence par dossier (evaluateur, held-out) | p50 0,51 s, p95 0,60 s, moyenne 0,52 s |
| `run` sur les 4 cas, BM25 seul (`VERICLAIM_EMBEDDING_MODEL=none`) | 3,4 s au total, dont environ 1 s de demarrage Python |
| `run` sur les 4 cas avec `bge-small` (modele en cache) | 14,6 s au total ; le chargement du modele domine |
| `run` sur les 32 dossiers held-out, BM25 seul | 18,2 s au total |
| Cout API | **0 EUR par dossier** : aucun appel externe |
| Cout de calcul | CPU local uniquement ; telechargement unique optionnel d'environ 130 Mo pour `bge-small` |

## Donnees et licences

- **Donnees du depot** : uniquement synthetiques. Elles comprennent le kit du hackathon ([data/sample-claim](data/sample-claim), [data/synthetic-dataset](data/synthetic-dataset)), le held-out genere par l'equipe ([data/heldout](data/heldout)) et deux devis PDF de demonstration ([data/team-fixtures](data/team-fixtures)). Aucune donnee personnelle reelle, aucun secret.
- **Jeux externes** : **aucun n'est utilise ni redistribue.** VehiDE (Apache 2.0 selon sa page, voir [data/vehide/README.md](data/vehide/README.md)) et CarDD ont ete etudies mais pas integres : le perimetre retenu est synthetique et l'agent image travaille sur des SVG.
- **Logiciels** : Pydantic (MIT), jsonschema (MIT), python-dotenv (BSD-3), NumPy (BSD-3), rank_bm25 (Apache 2.0), pytesseract et Tesseract (Apache 2.0), matplotlib (licence PSF), FastAPI (MIT), Uvicorn (BSD-3), httpx (BSD-3), pytest (MIT), sentence-transformers (Apache 2.0) et `BAAI/bge-small-en-v1.5` (MIT), en option. **PyMuPDF est sous AGPL-3.0** : c'est acceptable pour un prototype open source, mais un usage commercial ferme demanderait une licence commerciale Artifex ou un remplacement (par exemple pypdf).

## Limites connues

- **Citations sur 3 cas held-out.** `CLM-HOLD-028`, `030` et `032` ont la bonne decision et le bon routage (revue humaine), mais l'explication cite seulement les preuves en conflit, pas la clause attendue par le label : C-03 pour 028 (vue ne montrant pas la zone), C-01 pour 030 et 032 (ecart de montant modeste). La regle 6 de l'arbitre (ambiguite -> revue humaine) ne cite pas de clause. Nous avons choisi de **ne pas la corriger** apres avoir vu ces resultats, pour garder le held-out comme mesure hors echantillon. D'ou 29/32 (90,6 %) de citations exactes.
- **Photos reelles non evaluees quantitativement.** Par defaut hors ligne, l'agent image analyse des SVG et renvoie toute photo PNG/JPG en revue humaine (`skipped`). L'adaptateur vision optionnel (`VERICLAIM_VISION_MODEL`, Ollama local ou API OpenAI-compatible) permet d'analyser une vraie photo PNG/JPG avec validation JSON stricte et confiance figee a `0,65` (sans jamais auto-approuver), mais sa precision sur des jeux reels (VehiDE/CarDD) n'a pas ete mesuree quantitativement faute de labels de sinistres associes.
- **Held-out petit et ecrit par l'equipe.** 32 cas, generes par les auteurs des regles : 100 % ne garantit pas la robustesse sur des dossiers reels, et l'intervalle de confiance reste large.
- **Score de fraude non calibre et risque de faux positifs.** Le score est une somme de poids heuristiques fixes (`0,30` moyen, `0,60` eleve), pas une probabilite calibree. Le compromis retenu privilegie la prudence (envoyer en revue humaine/enqueteur plutot que manquer une contradiction), ce qui peut generer des faux positifs sur des dossiers atypiques mais legitimes ; c'est pourquoi un signal ne conduit jamais a un refus automatique et n'est jamais presente comme une preuve de fraude.
- **Devis francais au format attendu.** L'extraction repose sur des motifs ; un devis de mise en page tres differente donne `extraction_failed` et une revue humaine plutot qu'une erreur silencieuse.
- **Un seul type de garantie modelise** (collision), et un contrat de 5 clauses.
- **Latence mesuree sur une seule machine.**

## Questions de soutenance

**1. Quelle partie est deterministe et quelle partie est probabiliste ?**
Presque tout est deterministe : intake, orchestrateur, extraction formulaire/police, extraction du devis par motifs, analyse SVG (metadonnees et masque de pixels), regles de couverture, audit de coherence, score de fraude (somme de poids fixes), arbitre, validateur de citations et brouillon de lettre (`letter.md`). Les memes entrees donnent la meme decision, et les tests d'acceptation figent les sorties attendues. Trois composants sont probabilistes, et aucun ne decide seul. L'OCR Tesseract (modele LSTM) ne sert qu'aux pages scannees et a lire la legende d'une image ; sa confiance est propagee, une confiance inferieure a 0,60 donne `low_quality`, et une preuve cle sous 0,70 envoie en revue humaine. La recherche dense `bge-small` est optionnelle et ne fait que classer le texte des clauses ; les clauses citees sont choisies par les regles. L'adaptateur vision optionnel (`VERICLAIM_VISION_MODEL`, desactive hors ligne) n'intervient que sur les photos raster PNG/JPG, voit sa confiance plafonnee a `0,65` (< `0,70`, donc revue humaine obligatoire) et bascule en `skipped` en cas d'erreur. Aucun LLM n'intervient dans l'arbitrage.

**2. Comment empechez-vous l'arbitre d'utiliser une piece brute ?**
Par construction et par test. Par construction, `decide(store)` ([vericlaim/adjudicator.py](vericlaim/adjudicator.py)) ne recoit qu'un EvidenceStore Pydantic valide : pas de chemin, pas de piece jointe, pas de texte du contrat, seulement des faits structures avec leur source. Un store provisoire (blocs `not_assessed`) est refuse. Par test, [tests/test_adjudicator.py](tests/test_adjudicator.py) execute l'arbitre apres avoir supprime les pieces jointes et en faisant echouer `open`, `io.open`, `os.open`, `os.listdir`, `os.stat`, `Path.read_text`, `Path.read_bytes`, `Path.exists` et `socket` : la decision est identique et aucun acces n'a lieu, sur chaque cas de developpement.

**3. Comment detectez-vous une citation inventee ?**
[vericlaim/citations.py](vericlaim/citations.py) controle chaque affirmation de l'explication. D'abord, l'identifiant doit exister dans l'EvidenceStore ou parmi les clauses C-01 a C-05 ; sinon le probleme est `unknown_evidence` ou `unknown_clause` (exemple : `ev-fake-999`). Ensuite, il doit soutenir le type d'affirmation qui le porte. Par exemple, `amount` doit citer le montant du devis, la franchise et C-05, et `chronology` les deux dates et C-04 ; un identifiant reel mais hors sujet donne `irrelevant`, une preuve requise absente `missing_support`. Enfin, la decision doit expliquer et lister ce qu'elle cite. Une decision fautive n'est jamais corrigee en silence : elle est rejetee (`citation_invalid`), ecrite dans `decision.rejected.json`, et la commande sort en erreur. Demonstration : `python -m vericlaim perturb CLM-SYN-001 --inject-fake-citation`, puis `--inject-fake-citation irrelevant`. Taux de citations invalides sur le held-out : 0 %.

**4. Quels cas doivent obligatoirement etre transmis a un humain ?**
Dans l'ordre de priorite de l'arbitre :

- piece requise manquante ou devis illisible (C-03) : revue humaine, risque `unknown` ;
- score de fraude >= 0,60, ou contradiction materielle : devis anterieur au sinistre, montants trop eloignes, deux totaux, image qui contredit le devis. Le dossier part en revue fraude (C-04), en `undetermined` : c'est un renvoi, jamais une accusation ;
- risque moyen (0,30 a 0,60), coherence ambigue, preuve cle de confiance < 0,70 (OCR faible, desaccord SVG A/B), periode ou garantie non verifiable, photo raster non analysee : revue humaine.

Une entree invalide ou un store incomplet est refuse sans decision, et une decision aux citations invalides est rejetee. Seuls deux cas sont automatiques : `covered`, quand tous les controles sont propres, et `not_covered`, quand l'exclusion C-02 ou la periode C-01 est etablie.

**5. Qu'avez-vous mesure, et quelles erreurs restent non mesurees ?**
Nous avons mesure, sur 4 cas de developpement et 32 cas held-out geles : exactitude de la decision et du routage (100 %), citations obligatoires (90,6 %), citations invalides (0 %), P/R/F1 de la revue fraude (100 %), extraction et OCR (100 %), recall@3 des clauses (100 %), latence p50/p95 (0,51 s / 0,60 s), ablation image (-9,4 points de decision sans image), balayage du seuil de fraude et toutes les perturbations. Restent non mesures :

- la reconnaissance de degats sur de vraies photos (angles, lumiere, occlusion) ;
- le taux d'echec de l'OCR sur des devis reels de garages varies ;
- les fraudes coordonnees ou les pieces fabriquees mais coherentes entre elles ;
- la prevalence reelle de la fraude et l'impact sur les paiements ;
- la generalisation au-dela de 32 cas ecrits par l'equipe.

Ces limites sont detaillees dans [Limites connues](#limites-connues).

## Kit d'origine du hackathon

Le depot part du kit fourni par les organisateurs :

| Fichier | Contenu |
| --- | --- |
| [BRIEF.md](BRIEF.md) | Sujet, objectifs et niveaux d'ambition |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Architecture cible et etats d'erreur |
| [DATASETS.md](DATASETS.md) | Donnees autorisees et regles de confidentialite |
| [EVALUATION.md](EVALUATION.md), [RESULTS_EXPECTATIONS.md](RESULTS_EXPECTATIONS.md) | Mesures et resultats attendus |
| [EVALUATOR_GUIDE.md](EVALUATOR_GUIDE.md) | Procedure de notation |
| [SUBMISSION.md](SUBMISSION.md) | Checklist de rendu et questions de soutenance |
| [COLLABORATION.md](COLLABORATION.md) | Workflow des branches |
| [BACKLOG.md](BACKLOG.md) | Plan de travail de l'equipe (issues #1 a #12) |

Principes respectes : donnees synthetiques uniquement ; l'arbitre ne lit que l'EvidenceStore ; toute affirmation cite un `evidence_id` existant ; une sortie invalide est rejetee explicitement et reste observable ; aucun secret commite.
