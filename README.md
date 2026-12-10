# VeriClaim

**Dossier de sinistre auto, décision traçable, expliquée et vérifiable. 100 % en local.**

## Comment lancer le projet

```powershell
cd vericlaim
py -3.12 -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python scripts\download_models.py
python scripts\serve.py
```

Ensuite ouvrez **https://localhost:8443** dans le navigateur. Le certificat est autosigné : l'avertissement est normal, continuez vers `localhost`.

Seule l'étape `download_models.py` demande internet. Après, tout fonctionne hors ligne. Plus de détails dans la section Démarrage rapide plus bas.

VeriClaim lit un dossier de sinistre automobile (formulaire, photos, devis, constat amiable, contrat, carte grise, déclaration audio) et produit une décision `covered` / `not_covered` / `undetermined`, avec une route `automatic`, `human_review` ou `fraud_review`. Chaque décision s'accompagne d'un score de fraude dont chaque signal est expliqué, de **citations qui renvoient toutes à des preuves existantes** de l'EvidenceStore, d'un rapport PDF et d'un projet de lettre à valider par un gestionnaire.

> Projet de l'équipe **MEGAS** pour l'**AXA HackShield 2026, Graduate Hackathon, défi Data & IA**.
> Aucune API d'inférence, aucun cloud : une fois les modèles téléchargés, tout tourne sur un PC. Toutes les données sont synthétiques.

## Sommaire

1. [Points forts](#points-forts)
2. [Démarrage rapide](#démarrage-rapide-windows)
3. [Essayer avec le kit de test](#essayer-avec-le-kit-de-test)
4. [Architecture](#architecture)
5. [Règles de décision](#règles-de-décision)
6. [Modèles utilisés](#modèles-utilisés)
7. [Résultats mesurés](#résultats-mesurés)
8. [Interface web et API](#interface-web-et-api)
9. [Configuration](#configuration)
10. [Sécurité](#sécurité)
11. [Limites connues](#limites-connues)
12. [Dépannage](#dépannage)
13. [Documentation et structure](#documentation-et-structure)
14. [Équipe](#équipe)

## Points forts

| | |
|---|---|
| **Décisions traçables** | Toute décision cite des identifiants de preuves (`ev-*`) et des clauses (`C-0X`). Une citation inconnue est rejetée, la sortie est régénérée une fois, puis envoyée en revue humaine. |
| **Arbitre aveugle** | L'arbitre ne reçoit que l'EvidenceStore (schéma JSON validé). Il décide avec l'accès aux fichiers bruts bloqué. |
| **Lecture des documents sans LLM** | OCR local RapidOCR + lecture de la mise en page du constat (date, lieu, véhicules A/B, immatriculations, cases cochées, signatures). Tesseract (fra+ara) est utilisé s'il est installé. |
| **Vérification croisée** | Dates, montants, immatriculations, calculs, franchise, barème CID Maroc, score 0 to 100 (VERIFIE / A REVOIR / RISQUE ELEVE / INCOMPLET). |
| **Photos** | Dommages (YOLO11m CarDD) ∩ pièces du véhicule (segmentation) : « bosse sur pare-chocs avant », gravité, qualité d'image, cohérence des vues, estimation du coût comparée au devis. |
| **Photos réutilisées** | Une photo déjà déposée dans un autre dossier devient un signal de fraude cité (`photo_reused`). |
| **Audio** | Déclaration orale (wav/mp3/m4a/ogg/flac) transcrite localement (faster-whisper, optionnel) ou `.txt`, recoupée avec le formulaire et les photos. |
| **Fraude explicable** | Score à règles avec signaux cités. Un second avis TabPFN v2 peut **ajouter** un signal, jamais en retirer. |
| **Routage zero shot** | Domaine auto / habitation / RC / santé : hors auto : revue humaine. |
| **RAG hybride sur le contrat** | BM25 + TF-IDF (RRF) + retrieval dense optionnel. |
| **Base des dossiers** | SQLite locale (`var/vericlaim.sqlite3`) : formulaire, pièces, EvidenceStore, décision, PDF, revues humaines, tableau de bord. |
| **Revue humaine** | Portail protégé par jeton ; la décision humaine s'ajoute, la sortie machine n'est jamais écrasée. |

## Démarrage rapide (Windows)

**Prérequis** : Python **3.12 recommandé** (3.10 à 3.12 ; sous 3.13+ le code bascule sur le paquet `rapidocr`). Aucun GPU, aucune clé d'API.

> Le zip contient un dossier `vericlaim\`. Placez-vous **dedans** : `dir` doit montrer `requirements.txt`, `LANCER.md`, `vericlaim\`, `web\`, `scripts\`.

```powershell
cd vericlaim
py -3.12 -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python scripts\download_models.py      # SEULE étape en ligne
python scripts\serve.py                # https://localhost:8443  (HTTP :8080 redirige)
```

Le certificat est autosigné : le navigateur affichera un avertissement, c'est normal en local.

**Optionnel**

```powershell
python scripts\download_models.py --all-optional      # Whisper (audio), NLI zero shot, embeddings RAG
pip install faster-whisper sentence-transformers
copy <votre>\best.pt models\damage\best.pt            # votre checkpoint YOLOv8s-seg
copy .env.example .env                                # puis choisir VERICLAIM_SECRET et VERICLAIM_REVIEWER_TOKEN
```

<details>
<summary>Linux / macOS</summary>

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python scripts/download_models.py
python scripts/serve.py
```
</details>

### Vérifier que tout fonctionne

```powershell
python -m pytest -q                      # VERICLAIM_DOCAI=off pour ne pas attendre NuExtract3
python -m vericlaim.cli run-all          # les 4 cas officiels, sortie dans results/*.json (+ PDF)
python eval/run_test_kit.py              # dossier 1 donne VERIFIE, dossier 2 donne RISQUE ELEVE
python eval/run_eval.py                  # métriques écrites dans results/eval/REPORT.md et REPORT.pdf
```

Si un modèle manque, le système l'indique et continue avec les autres (TabPFN absent : gradient boosting à la place).

## Essayer avec le kit de test

Dans l'interface, onglet **Nouveau sinistre**, utilisez les fichiers de `test_kit/` (valeurs détaillées dans [`test_kit/LISEZMOI.md`](test_kit/LISEZMOI.md)).

| Dossier | Contenu | Résultat attendu |
|---|---|---|
| `1_dossier_correct` | Choc avant, constat, devis, carte grise et audio cohérents | **VERIFIE**, couvert |
| `2_dossier_faux` | Devis daté avant l'accident, devis pour l'**arrière** alors que le choc est à l'**avant**, immatriculations différentes, somme des lignes ≠ total, franchise oubliée, audio contradictoire | **RISQUE ELEVE**, revue fraude |

Démo photos réutilisées : déposer le dossier 1, puis le même dossier avec une **autre date de sinistre** : revue fraude (`photo_reused`).

L'onglet **Demo & tests perturbés** rejoue les 4 cas officiels et 6 perturbations.

## Architecture

```
Dossier (formulaire + photos + devis + constat + contrat + audio…)
  │
  ├─ 1  Validation / ingestion ................ ingest.py
  ├─ 2  Spécialistes en parallèle
  │      ├─ formulaire · police
  │      ├─ devis      (classifieur XLM-R + OCR + contexte auto)
  │      ├─ constat    (RapidOCR + mise en page)
  │      ├─ photos     (dommages ∩ pièces, qualité, cohérence des vues)
  │      └─ audio      (transcription locale)
  ├─ 3  EvidenceStore (schéma JSON validé) ◄── les pièces brutes ne sont lues qu'avant ce point
  ├─ 4  Contrôles de cohérence (4 familles)
  ├─ 5  Score de fraude explicable  +  RAG sur le contrat
  ├─ 6  Arbitre aveugle (reçoit uniquement l'EvidenceStore)
  └─ 7  Vérification des citations (id inconnu, rejet, puis une régénération)
          │
          ▼
  décision + lettre + PDF + enregistrement en base
```

**Ce qui reste sous contrôle humain** : modèle du véhicule, zone endommagée, montant réclamé et date du devis sont **saisis par l'humain**, jamais remplis automatiquement. Le module devis ne lit montant, date et zone que pour des **contrôles croisés** (`use: cross_check_only`).

**Déterministe vs probabiliste** : orchestration, règles, score de fraude, RAG et arbitre sont déterministes. Les modèles de vision, le classifieur de documents, l'OCR et TabPFN sont probabilistes. Détails et réponses aux questions de soutenance : [`docs/DECISIONS.md`](docs/DECISIONS.md).

## Règles de décision

Les 4 cas officiels et leur résultat :

| Dossier | Scénario | Décision | Route | Clauses |
|---|---|---|---|---|
| `CLM-SYN-001` | Collision couverte, dossier complet | covered, **1 850 moins 300 = 1 550 EUR** | automatic | C-01, C-05 |
| `CLM-SYN-002` | Devis absent | undetermined (une pièce manquante n'est pas une fraude) | human_review | C-03 |
| `CLM-SYN-003` | Devis antérieur au sinistre, montants incohérents | undetermined, score 0,873 | fraud_review | C-01, C-04 |
| `CLM-SYN-004` | Panne mécanique exclue | not_covered | automatic | C-02 |

Sortie minimale : [`results/example-decision.json`](results/example-decision.json). Schéma : [`contracts/decision.schema.json`](contracts/decision.schema.json).

**Garde-fous** : un score de fraude élevé déclenche une **revue**, jamais un refus automatique ; tout doute (pièce manquante, document incertain, incohérence, citation invalide, domaine hors auto) envoie le dossier à un gestionnaire.

## Modèles utilisés

Tous s'exécutent en local. Téléchargement unique via `scripts/download_models.py`.

| Rôle | Modèle |
|---|---|
| Dommages (principal) | [`shanexf/car-damage-yolo11m-ft`](https://huggingface.co/shanexf/car-damage-yolo11m-ft) |
| Dommages (2ᵉ détecteur) | YOLO11m CarDD (ReverendBayes), lien dans `scripts/download_models.py` |
| Dommages (optionnel) | Votre YOLOv8s-seg VehiDE à placer dans `models/damage/best.pt` |
| Pièces du véhicule | [`konst22/yolo11n-carparts-seg`](https://huggingface.co/konst22/yolo11n-carparts-seg) (AGPL-3.0) |
| Classification de documents | [`AyoubChLin/XLM-RoBERTa-CompanyDocs-v2`](https://huggingface.co/AyoubChLin/XLM-RoBERTa-CompanyDocs-v2) |
| Type de sinistre (zero shot) | [`MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7`](https://huggingface.co/MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7) |
| Audio | [`Systran/faster-whisper-small`](https://huggingface.co/Systran/faster-whisper-small) |
| Fraude (2ᵉ avis) | [TabPFN v2](https://github.com/PriorLabs/TabPFN), entraîné sur une table **synthétique** (`data/fraud-training/`) |
| OCR | [RapidOCR](https://github.com/RapidAI/RapidOCR) (+ Tesseract optionnel) |
| Plausibilité, gravité, RF-DETR optionnel | règles d'[AutoScan AI](https://github.com/Tarpit59/car-damage-and-parts-segmentation) |
| Constat (optionnel) | NuExtract3 via llama.cpp, Qwen3-VL LoRA si GPU |
| Framework de détection | [Ultralytics YOLO](https://github.com/ultralytics/ultralytics) |

## Résultats mesurés

Chiffres de `python eval/run_eval.py` (généré le 2026-12-10). Rapport complet : [`results/eval/REPORT.md`](results/eval/REPORT.md) et `REPORT.pdf`.

| Mesure | dev (4 cas officiels) | holdout (12 cas) |
|---|---|---|
| Exactitude décision / route | 4/4 · 4/4 | 12/12 · 12/12 (**11/12 au 1ᵉʳ passage**, voir plus bas) |
| Décisions sans citation valide | 0 | 0 |
| Citations existantes dans l'EvidenceStore | 24/24 | 64/64 |
| « supports » portant l'attribut utilisé | 18/18 | 45/45 |
| Revue fraude : précision / rappel | 1,0 / 1,0 (1 positif) | 1,0 / 1,0 (3 positifs) |
| Clauses attendues citées | 4/4 | n/a |
| Latence moyenne / p95 par dossier | 67 / 95 ms | 153 / 380 ms |
| Champs du devis (montant · date · zone) | 11/11 · 11/11 · 11/11 | |

**Robustesse**
* **6 perturbations** (devis supprimé, date déplacée ×2, PDF corrompu, photo floue, ticket de restaurant à la place du devis) : 6/6 routées comme attendu, 6/6 expliquées, 6/6 avec état conservé en base.
* **Falsification** : 4/4 sorties falsifiées rejetées (id inventé, clause C-99, support sans l'attribut, zéro citation).
* **Classifieur de documents** (21 docs : TXT, PDF, PNG scanné, PDF scanné) : 0 document non automobile accepté (11/11 rejetés), 7/10 vrais devis auto acceptés, 3/10 envoyés en revue manuelle, aucun rejeté à tort.
* **Photos réelles** (50 photos, non commitées) : 50/50 nettes acceptées, 50/50 copies floutées détectées, 42/50 avec au moins un dommage détecté, 97/119 détections localisées par recouvrement de masque de pièce, ~484 ms/photo (médiane, CPU).
* **Analyse documentaire NuExtract3** (optionnelle, CPU) : 20/24 champs exacts sur documents synthétiques ([`results/eval/DOCAI_REPORT.md`](results/eval/DOCAI_REPORT.md)), mais plusieurs minutes par document sans GPU.
* **Modèles de fraude comparés** (Python + Orange, dont un MLP) : [`eval/model_comparison/README.md`](eval/model_comparison/README.md).

### Honnêteté sur les résultats
* Au premier passage du holdout, **HO-03** (devis scanné en PNG sans type déclaré) était traité comme une photo. Le bug est corrigé (détection de page scannée par contenu) : ce cas n'est donc plus « aveugle ».
* Les labels du holdout ont été écrits par l'équipe qui a écrit les règles : **biais possible**, 12 cas seulement, intervalles larges.
* Le score seul (seuil 0,50) aurait manqué HO-05 et HO-06 (0,45) : c'est la règle « contradiction de gravité haute alors incohérent » qui les envoie en revue fraude.
* Vision : pas de vérité terrain de dommages sur les photos réelles, donc précision/rappel de détection **non mesurés** ici. mAP50 masque 0,475 = valeur de validation du checkpoint `best.pt`, non re-mesurée.
* Le contrôle « même véhicule » par couleur a échoué sur 5 voitures achromatiques différentes ; le contrôle de cohérence des vues a toutefois routé ce dossier en revue humaine.
* Les poids du score de fraude sont fixés à la main (pas de données de fraude étiquetées) ; la gravité des dommages est une heuristique non calibrée sur des coûts de réparation.

## Interface web et API

Après `python scripts\serve.py` : **https://localhost:8443**

| Onglet | Rôle |
|---|---|
| **Nouveau sinistre** | Formulaire + dépôt des pièces + CAPTCHA, résultat complet, photos annotées, PDF |
| **Demo & tests perturbés** | 4 cas officiels, 6 perturbations, carte d'évaluation |
| **Revue humaine** | File d'attente, décision humaine ajoutée à l'historique |
| **Dossiers enregistrés** | Tableau de bord (routes, décisions, scores, montants, photos réutilisées), recherche, réouverture d'un ancien dossier |

Pour les onglets de revue et de base, saisir le jeton `VERICLAIM_REVIEWER_TOKEN` de votre `.env`, sinon le jeton temporaire affiché au démarrage (`temporary reviewer token: ...`).

<details>
<summary>Routes de l'API</summary>

| Route | Rôle |
|---|---|
| `GET /api/health` | État du service |
| `GET /api/captcha` | CAPTCHA auto-hébergé |
| `GET /api/policies` | Polices disponibles |
| `POST /api/documents/classify` | Classification rapide d'un document |
| `POST /api/claims` | Dépose et analyse un dossier (job asynchrone) |
| `GET /api/jobs/{job_id}` | État d'un job |
| `GET /api/claims/{claim_id}` | Résultat d'un dossier |
| `GET /api/claims/{claim_id}/annotated/{view}` | Photo annotée |
| `GET /api/claims/{claim_id}/report.pdf` | Rapport PDF du dossier |
| `POST /api/demo/{claim_id}` · `GET /api/perturbations` | Démo et perturbations |
| `GET /api/models` | Modèles chargés / manquants |
| `GET /api/dossiers` · `/api/dashboard` · `/api/dossiers/{id}` · `/api/dossiers/{id}/files/{file_id}` | Base des dossiers |
| `GET /api/review/queue` · `POST /api/review/{claim_id}` | Revue humaine (jeton requis) |
| `GET /api/eval` · `GET /api/eval/report.pdf` | Évaluation |
</details>

## Configuration

Copiez `.env.example` en `.env` (jamais commité).

| Variable | Rôle |
|---|---|
| `VERICLAIM_SECRET` | Secret de signature des jetons CAPTCHA |
| `VERICLAIM_REVIEWER_TOKEN` | Jeton du portail de revue |
| `VERICLAIM_FRAUD_THRESHOLD` | Seuil de revue fraude (défaut 0,50) |
| `VERICLAIM_TABPFN=off` | Utiliser le gradient boosting au lieu de TabPFN |
| `VERICLAIM_DUPLICATE_CHECK=off` | Désactiver la détection de photos réutilisées |
| `VERICLAIM_PDF=off` | Désactiver le rapport PDF |
| `VERICLAIM_DB_STORE_FILES=off` | Ne garder en base que chemins et empreintes |
| `VERICLAIM_DOCAI=off` | Ne pas attendre le serveur NuExtract3 (tests) |
| `VERICLAIM_DAMAGE_MODEL`, `VERICLAIM_PARTS_MODEL`, `VERICLAIM_OCR_LANGS`, `VERICLAIM_TESSERACT_CMD` | Emplacements et options des modèles / OCR |
| `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1` | Mode 100 % hors ligne après téléchargement |

## Sécurité

HTTPS (certificat autosigné, HSTS), CAPTCHA auto-hébergé, limitation de débit par IP, uploads en liste blanche avec vérification des octets magiques et limites de taille, en-têtes CSP/anti-framing, échappement côté client, jeton reviewer comparé en temps constant, aucun secret dans le dépôt. Détails **et limites** dans [`docs/SECURITY.md`](docs/SECURITY.md).

Limites à connaître : certificat autosigné (avertissement navigateur), CAPTCHA texte contournable par OCR (ralentisseur, pas une garantie), rate limiting en mémoire, jeton reviewer partagé, uploads non chiffrés au repos.

## Limites connues

* **Petits jeux d'évaluation** : 4 + 12 dossiers, labels écrits par l'équipe.
* **Données synthétiques** : table d'entraînement TabPFN et dossiers de test fictifs ; aucune donnée client réelle.
* **Gravité** non calibrée sur des coûts de réparation réels.
* **Documents** : un devis scanné de mauvaise qualité ou de mise en page inhabituelle peut partir en revue manuelle (3/10 devis auto sur le jeu de test).
* **Constat** : lecture par OCR + mise en page, sans LLM ; les cases cochées et signatures dépendent de la qualité du scan.
* **Photos** : pas de vérité terrain de dommages pour mesurer précision/rappel de détection.
* **NuExtract3 / Qwen3-VL** : optionnels, lents sans GPU.

Voir aussi [`docs/DECISIONS.md`](docs/DECISIONS.md).

## Dépannage

| Problème | Solution |
|---|---|
| `No module named vericlaim` | Vous n'êtes pas dans le dossier qui contient `requirements.txt` (il y a un dossier `vericlaim` imbriqué : faites `cd vericlaim` une fois de plus). |
| PowerShell refuse `Activate.ps1` | `Set-ExecutionPolicy -Scope Process RemoteSigned`, ou utilisez `cmd` avec `.venv\Scripts\activate.bat`. |
| Avertissement de certificat dans le navigateur | Normal (certificat autosigné local) : continuer vers `localhost`. |
| `rapidocr_onnxruntime` introuvable (Python 3.13+) | `pip install rapidocr onnxruntime`, ou utilisez Python 3.12. |
| Un modèle est signalé manquant | Relancer `python scripts\download_models.py` ; le système continue sans lui en attendant. |
| Les tests attendent très longtemps | `set VERICLAIM_DOCAI=off` (cmd) ou `$env:VERICLAIM_DOCAI="off"` (PowerShell). |
| Port 8443 ou 8080 occupé | `python scripts\serve.py --port 8444 --http-port 8081` (ou `--no-redirect`). |

## Documentation et structure

| Document | Contenu |
|---|---|
| [`LANCER.md`](LANCER.md) | Démarrage Windows en 5 minutes |
| [`docs/CONFORMITE.md`](docs/CONFORMITE.md) | Conformité ligne par ligne au kit HackShield |
| [`docs/DECISIONS.md`](docs/DECISIONS.md) | Règles, seuils, déterministe vs probabiliste, soutenance, limites |
| [`docs/DOCUMENT_AI.md`](docs/DOCUMENT_AI.md) | Lecture des documents, mesures, guide Windows |
| [`docs/SECURITY.md`](docs/SECURITY.md) | Mesures de sécurité et limites |
| [`docs/AGENT_KNOWLEDGE.md`](docs/AGENT_KNOWLEDGE.md) | Contexte complet du projet pour un agent IA |
| [`docs/rapport/VeriClaim_Rapport_Final_OBORO.pdf`](docs/rapport/VeriClaim_Rapport_Final_OBORO.pdf) | Rapport final du jury |
| [`contracts/`](contracts) | Schémas JSON : décision et EvidenceStore |
| [`PUSH.md`](PUSH.md) | Publier sur la branche de l'équipe en petits commits |
| [`SUBMISSION.md`](SUBMISSION.md) | Checklist de rendu |

```
vericlaim/
├── vericlaim/          pipeline, ingest, agents, vision, constat_ocr, fraud, arbiter, citations, storage, report_pdf…
├── web/                application FastAPI, CAPTCHA, interface (static/)
├── scripts/            serve.py, download_models.py, generate_cert.py, make_commits.ps1/.sh
├── contracts/          decision.schema.json, evidence-store.schema.json
├── config/             scoring.json
├── data/               dossier d'exemple, jeu synthétique, table d'entraînement fraude
├── test_kit/           dossier 1 (correct) et dossier 2 (faux) avec LISEZMOI.md
├── eval/               run_eval.py, run_test_kit.py, fixtures, holdout, model_comparison/
├── tests/              94 fonctions de test (pytest)
├── results/            décisions, PDF des dossiers, results/eval/ (rapports)
├── docs/               documentation et rapport final
├── models/             poids téléchargés (non versionnés)
└── var/                base SQLite locale (non versionnée)
```

## Équipe

**MEGAS** : _(ajouter les noms et emails des membres)_.

## Licence et données

_À compléter._ À noter : `yolo11n-carparts-seg` est sous licence AGPL-3.0. Les photos du kit de test proviennent du jeu HuggingFace `DrBimmer/comprehensive-car-damage` (licence MIT). Toutes les autres données sont synthétiques.
