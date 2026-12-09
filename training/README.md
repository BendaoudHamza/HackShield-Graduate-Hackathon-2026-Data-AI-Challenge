# Entrainement du detecteur de dommages (YOLO sur VehiDE)

Ce dossier contient les scripts pour entrainer le modele utilise par l'agent image
(`vericlaim/agents/image_agent.py`). Le modele entraine est attendu dans
`models/damage_yolo.pt`, ou a l'emplacement indique par la variable d'environnement
`VERICLAIM_DAMAGE_MODEL`. Sans ce fichier, l'agent image traite seulement les
illustrations SVG du kit et signale les photos en `low_quality`.

| Fichier | Role |
|---|---|
| `vehide_to_yolo.py` | Convertit les annotations VehiDE (VIA JSON) au format YOLO et genere `vehide.yaml` |
| `train_yolo.py` | Fine-tuning ultralytics, puis validation (mAP50, mAP50-95, precision, recall) |

## Etapes sur Google Colab

1. **Activer le GPU** : `Execution > Modifier le type d'execution > GPU (T4)`.

2. **Recuperer le depot et installer les dependances**

   ```bash
   !git clone -b BRANCH_DATA_GIRLS https://github.com/NAWAL-EL-AARAJ/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge.git
   %cd HackShield-Graduate-Hackathon-2026-Data-AI-Challenge
   !pip install -q ultralytics pillow kaggle
   ```

3. **Telecharger VehiDE depuis Kaggle**. Televerser son propre `kaggle.json`
   (Kaggle > Settings > Create New Token) dans la session Colab, sans jamais l'ajouter au depot.

   ```bash
   !mkdir -p ~/.kaggle && cp kaggle.json ~/.kaggle/ && chmod 600 ~/.kaggle/kaggle.json
   !kaggle datasets download -d hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection -p data/vehide --unzip
   ```

4. **Convertir au format YOLO** (boites par defaut, `--segment` pour les polygones)

   ```bash
   !python training/vehide_to_yolo.py --src data/vehide --out data/vehide_yolo
   ```

   Le script affiche les classes trouvees et le nombre d'images par split.

5. **Entrainer**

   ```bash
   !python training/train_yolo.py --data data/vehide_yolo/vehide.yaml --model yolov8n.pt --epochs 30
   ```

6. **Recuperer le modele** : copier le meilleur poids vers `models/damage_yolo.pt`,
   puis le telecharger ou le deposer sur un espace de stockage partage.

   ```bash
   !mkdir -p models && cp runs/detect/vehide/weights/best.pt models/damage_yolo.pt
   ```

   ```python
   from google.colab import files
   files.download("models/damage_yolo.pt")
   ```

## Protocole

| Element | Choix |
|---|---|
| Donnees | VehiDE (Kaggle, licence Apache 2.0 indiquee sur la page) |
| Classes | `mat_bo_phan` (piece manquante), `rach` (dechirure), `mop_lom` (bosse), `tray_son` (rayure), `thung` (perforation), `vo_kinh` (vitre brisee), `be_den` (phare casse) |
| Split | Fichiers fournis `0Train_via_annos.json` / `0Val_via_annos.json` ; sans fichier de validation, separation 85 % / 15 % avec la graine 42 |
| Modele de depart | `yolov8n.pt` pre-entraine sur COCO (fine-tuning complet) |
| Hyperparametres | 30 epochs, `imgsz` 640, `batch` 16, `patience` 10 (arret anticipe), `seed` 42, mode deterministe |
| Selection | Meilleur poids sur le split de validation (`best.pt`) |
| Metriques | mAP50, mAP50-95, precision, recall sur le split de validation ; temps d'inference par image |

## Resultats

A remplir apres l'entrainement (valeurs affichees a la fin de `train_yolo.py`).

| Modele | Epochs | mAP50 | mAP50-95 | Precision | Recall | ms/image | GPU |
|---|---|---|---|---|---|---|---|
| yolov8n | 30 | | | | | | |

Graphiques de l'entrainement (dossier [results/](results/)) :

- [Courbes d'apprentissage et metriques par epoch](results/results.png) (valeurs brutes : [results.csv](results/results.csv))
- [Courbe precision-rappel par classe](results/BoxPR_curve.png)
- [Matrice de confusion normalisee](results/confusion_matrix_normalized.png)

Lien de telechargement des poids (`models/damage_yolo.pt`) : _a completer_

## Rappel

- Ne jamais committer les images VehiDE, le dossier converti `data/vehide_yolo/`,
  le dossier `runs/` ni les poids (`*.pt`, `*.pth`, `*.onnx`) : ils sont exclus par le `.gitignore`.
- Partager le modele entraine par un lien de telechargement (Google Drive, release GitHub...)
  indique dans le tableau ci-dessus.
- Ne jamais ajouter `kaggle.json` ni aucun jeton au depot.
