# Workspace d'Entrainement — Nexora AI / VeriClaim (`v2.0`)

Espace de travail autonome et reproductible pour la preparation, l'entrainement, la calibration, l'evaluation et l'export d'un detecteur d'avaries automobiles sur **VehiDE** (`hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection`, 13 945 images, 36 080 regions annotees apres audit pixel complet).

---

## 1. Architecture Retenue : `YOLO11s @ 640×640` (GPU Colab) -> `ONNX CPU` (VeriClaim)

### Pourquoi remplacer `SSDLite320 MobileNetV3-Large` ?
L'audit empirique complet des **13 945 photos VehiDE** (resolution mediane `1632×1224`) a montre :
- A `320×320` (`SSDLite320`), **`24.84%` des boites d'entrainement (`7 463 / 30 045`) ont un petit cote `< 16 px`** (inferieur au pas le plus fin `19×19` de SSDLite320) et **`2.57%` (`772` boites)** tombent `< 4 px`.
- Le 90e percentile de ratio d'aspect atteint **`4.35`** (jusqu'a `6.00` au p95) pour les rayures fines (`scratch` = `40.8%` des instances).
- **`YOLO11s` (`640×640`, `9.4M` params)** combine FPN+PAN (`P3` stride `8` = grille `80×80`), assignation anchor-free **Task-Aligned Assigner (TAL)**, pertes **DFL + CIoU** et augmentations **Mosaic / Scale / HSV** — adaptes aux rayures fines et aux classes minoritaires (`broken_glass` `6.1%`, `punctured` `6.7%`).
- **Fallback CPU automatique (`YOLO11n @ 416×416`) :** Si aucun GPU CUDA n'est actif (`hardware.allow_cpu_fallback: true`), le pipeline bascule proprement sur `yolo11n` a `416×416` avec un sous-ensemble stratifie (`2 500` images) et checkpoints a chaque epoque.
- **Deploiement VeriClaim 100% CPU :** Le modele entraine est exporte en **`model.onnx` (FP32)** et execute par **`onnxruntime` (`CPUExecutionProvider`) + NumPy pur** sans dependance PyTorch/Ultralytics dans le backend VeriClaim.

---

## 2. Licence Ultralytics AGPL-3.0 (Transparence Juridique)

> [!IMPORTANT]
> **`YOLO11s` et `YOLO11n` (framework `ultralytics`) sont sous licence GNU AGPL-3.0.**
> Conformement aux termes d'Ultralytics, la licence **AGPL-3.0 s'applique au code d'entrainement, a l'architecture, aux poids entraines (`.pt`) ET aux exports derives (y compris `model.onnx`)** :
> - **Hackathon / Open-Source / Academique :** Conforme si le depot et les services exposant le modele (y compris via API reseau) restent publies sous licence compatible AGPL-3.0 avec attribution.
> - **Usage commercial / SaaS proprietaire ferme :** Requiert l'acquisition d'une **licence commerciale Ultralytics Enterprise**, ou bien le re-entrainement via la voie secondaire **TorchVision `BSD-3-Clause`** conservee et corrigee dans `src/model.py` + `src/train.py`.

---

## 3. Audit Dataset, Checkpoints & Controles Negatifs

- **Audit pixel strict (`src/dataset.py`) :** Validation par decodage pixel complet (`im.load()` + `convert("RGB")`) qui ecarte deterministement les **16 JPEG nativement corrompus** de l'archive Kaggle (14 dans `image/image/`, 2 dans `validation/validation/` dont `24032020_094730image64439.jpg`) **avant** creation des splits `train` (`11 607`), `val` (`1 161`), `test` (`1 161`), avec tracabilite dans `outputs/metrics/dataset_audit.json`.
- **Sauvegarde verifiee des checkpoints (`src/utils.py`) :** Tout checkpoint existant (`best_checkpoint.pt`, `yolo11_best.pt`, etc.) est copie dans `outputs/checkpoints/backups/` et **verifie octet par octet + SHA-256** avant toute ecriture. Les smoke tests ecrivent uniquement dans `outputs/checkpoints/_smoke_test/`.
- **Controles negatifs (voitures intactes) :** VehiDE contenant `0` image saine (`TN = 0` structurel), placez vos photos reelles de vehicules sains dans `data/negative_controls/` (voir [`data/negative_controls/README.md`](data/negative_controls/README.md)) pour mesurer separement le taux de faux positifs (`FP`) et la specificite (`TN`).

---

## 4. Demarrage Colab (Recommande : T4 GPU Gratuit -> ONNX CPU)

1. Synchronisez le code mis a jour vers votre dossier Drive `/content/drive/MyDrive/entrainement de model/` (sans re-uploader `data/VehiDE/` qui y est deja).
2. Ouvrez `Nexora_Model_Training.ipynb` dans Google Colab.
3. Activez **`Runtime -> Change runtime type -> T4 GPU`** (fortement recommande : l'entrainement complet `11 607` images a `640×640` prend ~45–75 min sur T4 vs >15h sur Colab CPU). Le fallback CPU reste actif automatiquement si aucun GPU n'est disponible.
4. Executez les cellules **1 a 20** une a une :
   - Etape 5 : `MOUNT_GOOGLE_DRIVE = True`
   - Etape 15 : Smoke test isole dans `_smoke_test/` (ne touche jamais `best_checkpoint.pt`)
   - Etape 16 : Passez `RUN_FULL_TRAINING = True` uniquement lorsque vous lancez l'entrainement complet
   - Etape 17 : Calibration sur `val`, puis evaluation independante **ONNX CPU** sur `test` (et `negative_controls/` si present) : `mAP@0.5`, `AP` par classe, matrice de confusion, latence CPU et triage separe.

---

## 5. Tests Automatises Locaux

Depuis `entrainement de model/` :

```bash
python3 -m pytest -p no:sugar -v
```
