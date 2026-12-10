# VeriClaim v6 - lancer le projet (Windows, 5 minutes)

> **Important : le zip contient un dossier `vericlaim\`.** Apres l'extraction, placez-vous DEDANS avant toute commande :
> ```powershell
> cd C:\chemin\ou\vous\avez\extrait\vericlaim-v6\vericlaim
> dir    # vous devez voir requirements.txt, LANCER.md, vericlaim\, web\, scripts\
> ```
> Si `dir` montre seulement un dossier `vericlaim`, faites encore `cd vericlaim`.

**Python 3.12 recommande** (3.10 a 3.12). Sous 3.13+ `rapidocr_onnxruntime` n'existe pas : le code bascule sur le paquet `rapidocr` (`pip install rapidocr onnxruntime`).

```powershell
cd vericlaim                 # le dossier qui contient requirements.txt
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python scripts/download_models.py          # seule etape en ligne (XLM-R, YOLO parts, 2 YOLO11m dommages, TabPFN)
python scripts/download_models.py --all-optional   # optionnel : Whisper (audio), NLI zero-shot, embeddings RAG
pip install faster-whisper sentence-transformers  # optionnel, avec la ligne precedente
copy <votre>\best.pt models\damage\best.pt  # optionnel : votre checkpoint VehiDE
python scripts/serve.py                     # https://localhost:8443
```

Aucun binaire a installer pour l'OCR : `rapidocr_onnxruntime` (installe par pip) lit le constat.
Tesseract reste utilise s'il est installe (detecte automatiquement dans `C:\Program Files\Tesseract-OCR`).

## Verifier que tout marche

```powershell
python -m pytest -q                         # tests (VERICLAIM_DOCAI=off pour ne pas attendre NuExtract3)
python -m vericlaim.cli run-all             # 4 cas officiels -> 001 couvert 1550 EUR, 002 revue humaine, 003 revue fraude, 004 non couvert
python eval/run_test_kit.py                 # dossier 1 -> VERIFIE + couvert, dossier 2 -> RISQUE ELEVE + revue fraude (contradictions audio)
python eval/run_eval.py                     # metriques dev + holdout -> results/eval/REPORT.md + REPORT.pdf
```

Dans l'interface : onglet **Nouveau sinistre** avec les fichiers de `test_kit/` (valeurs dans `test_kit/LISEZMOI.md`),
onglet **Demo & tests perturbes** pour les 4 cas + 6 perturbations.

## Modeles utilises (tous en local)

| Role | Modele | Fichier |
|---|---|---|
| Dommages (prefere) | YOLO11m fine-tune CarDD, HF `shanexf/car-damage-yolo11m-ft` (mAP50 val 0.924) | `models/damage/yolo11m-cardd-ft.pt` |
| Dommages | YOLO11m CarDD (ReverendBayes) | `models/damage/yolo11m-cardd.pt` |
| Dommages (optionnel) | votre YOLOv8s-seg VehiDE | `models/damage/best.pt` |
| Pieces | YOLO11n carparts-seg | `models/carparts/yolo11n-carparts-seg.pt` |
| Plausibilite + gravite | regles portees d'AutoScan AI (`Tarpit59/car-damage-and-parts-segmentation`) | `vericlaim/damage_rules.py` |
| Segmentation RF-DETR (optionnel) | AutoScan AI, checkpoints Google Drive + `pip install rfdetr` | `models/rfdetr/checkpoint_damage.pth`, `checkpoint_parts.pth` |
| Fraude (2e avis) | TabPFN v2 (Prior Labs), table d'entrainement synthetique | `models/tabpfn/tabpfn-v2-classifier.ckpt` |
| Constat | RapidOCR + lecture de la mise en page (sans LLM) ; NuExtract3 / Qwen3-VL si lances | `vericlaim/constat_ocr.py` |
| Devis | XLM-RoBERTa (classification) + OCR/regex ou NuExtract3 | `models/XLM-RoBERTa-CompanyDocs-v2/` |

Si un modele manque, le systeme le dit et continue avec les autres (TabPFN absent -> gradient boosting).

## Nouveau en v6

* **Rapport final du projet** pour le jury : `docs/rapport/VeriClaim_Rapport_Final_OBORO.pdf` (regenerer : `python docs/rapport/make_final_report.py`).
* **Photos reutilisees** : une photo deja deposee dans un autre dossier web (copie exacte ou redimensionnee) devient un
  signal de fraude cite (`photo_reused`). Meme police + meme date de sinistre = redepot du meme dossier : simple information.
  Pour la demo : deposez le dossier 1 du kit, puis le meme dossier avec une autre date de sinistre -> revue fraude.
  Desactiver : `VERICLAIM_DUPLICATE_CHECK=off`.
* **Tableau de bord** en haut de l'onglet « Dossiers enregistres » (routes, decisions, scores, montants, photos reutilisees).

## Nouveau en v5 : base des dossiers

* Chaque dossier soumis (interface, CLI ou demo) est enregistre dans **`var/vericlaim.sqlite3`** : valeurs du formulaire,
  **toutes les pieces deposees** (photos, devis, constat, contrat, carte grise, identite, audio) avec leur empreinte sha256,
  l'EvidenceStore, la decision, la lettre, **le PDF** et l'historique des revues humaines.
* Onglet **« Dossiers enregistres »** : saisir le jeton reviewer : celui de `VERICLAIM_REVIEWER_TOKEN` dans `.env` (copiez `.env.example` en `.env` et choisissez un mot de passe), sinon le jeton temporaire affiche dans le terminal au demarrage (`temporary reviewer token: ...`), rechercher,
  **Ouvrir** un ancien dossier (resultat complet, pieces telechargeables, bouton PDF). L'onglet « Revue humaine » lit aussi la base.
* La base et les pieces restent en local : `var/` est dans `.gitignore`, rien n'est pousse sur GitHub.
  `VERICLAIM_DB_STORE_FILES=off` pour ne garder que les chemins + empreintes (base plus legere).
* Voir la base : `python -c "import sqlite3;print(sqlite3.connect('var/vericlaim.sqlite3').execute('select claim_id,route,decision from cases').fetchall())"` ou DB Browser for SQLite.

## Nouveau en v4

* **PDF du dossier** : apres chaque analyse, bouton « Telecharger le dossier de decision (PDF) ». En CLI : `results/<id>.pdf`. Desactiver : `VERICLAIM_PDF=off`.
* **Audio** : champ « Declaration audio » du formulaire (wav, mp3, m4a, ogg, flac). Sans faster-whisper, joignez la transcription `.txt` (exemples : `test_kit/*/declaration_audio.txt`).
* **Evaluation** : carte en bas de l'onglet « Demo & tests perturbes » + PDF (apres `python eval/run_eval.py`).
* Un dossier hors auto (degat des eaux, sante...) est envoye en revue humaine ; une sortie a citation inventee est rejetee puis regeneree.
