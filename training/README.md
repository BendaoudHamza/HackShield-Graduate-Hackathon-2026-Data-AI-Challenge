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
   !python training/train_yolo.py --data data/vehide_yolo/vehide.yaml --model yolov8n.pt --epochs 20 --batch 32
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

## Commandes reellement executees pour les resultats ci-dessous

1. **Authentification Kaggle par jeton** (nouvelle interface Kaggle ; l'ancienne methode
   avec `kaggle.json` reste possible) :

   ```python
   import os
   from getpass import getpass
   os.environ["KAGGLE_API_TOKEN"] = getpass("Jeton Kaggle : ")
   ```

   Telechargement de VehiDE dans `/content/vehide` et montage de Google Drive
   (necessaire pour le dossier `project=/content/drive/...` de l'etape 3) :

   ```bash
   !kaggle datasets download -d hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection -p /content/vehide --unzip
   ```

   ```python
   from google.colab import drive
   drive.mount("/content/drive")
   ```

2. **Conversion** (les images sont dans `image/image/` et `validation/validation/`,
   trouvees automatiquement par le script) :

   ```bash
   !python training/vehide_to_yolo.py --src /content/vehide --out /content/vehide_yolo --train-json /content/vehide/0Train_via_annos.json --val-json /content/vehide/0Val_via_annos.json
   ```

3. **Entrainement** (equivalent a `train_yolo.py`, avec sauvegarde directe sur Google Drive
   pour resister aux deconnexions de Colab) :

   ```bash
   !yolo detect train data=/content/vehide_yolo/vehide.yaml model=yolov8n.pt epochs=20 imgsz=640 batch=32 patience=8 seed=42 project=/content/drive/MyDrive/vericlaim_runs name=vehide_n
   ```

4. **Validation** :

   ```bash
   !yolo detect val model=/content/drive/MyDrive/vericlaim_runs/vehide_n/weights/best.pt data=/content/vehide_yolo/vehide.yaml
   ```

5. **Recuperation des poids** : le fichier
   `/content/drive/MyDrive/vericlaim_runs/vehide_n/weights/best.pt` de l'etape 4 est renomme
   `damage_yolo.pt`, place dans `models/` en local et partage par le lien indique dans la
   section Resultats.

## Protocole

| Element | Choix |
|---|---|
| Donnees | VehiDE (Kaggle, licence Apache 2.0 indiquee sur la page) |
| Classes | `mat_bo_phan` (piece manquante), `rach` (dechirure), `mop_lom` (bosse), `tray_son` (rayure), `thung` (perforation), `vo_kinh` (vitre brisee), `be_den` (phare casse) |
| Split | Fichiers fournis `0Train_via_annos.json` / `0Val_via_annos.json` ; sans fichier de validation, separation 85 % / 15 % avec la graine 42 |
| Volume | 11 607 images d'entrainement et 2 322 de validation, apres exclusion automatique de 16 images corrompues |
| Modele de depart | `yolov8n.pt` pre-entraine sur COCO (fine-tuning complet) |
| Hyperparametres | 20 epochs, `imgsz` 640, `batch` 32, `patience` 8, optimiseur AdamW (choix automatique d'ultralytics), `seed` 42, mode deterministe |
| Materiel | GPU Tesla T4 (Google Colab), duree totale 1 h 19 |
| Selection | Meilleur poids sur le split de validation (`best.pt`) |
| Metriques | mAP50, mAP50-95, precision, recall sur le split de validation ; temps d'inference par image |

## Resultats

Mesures sur le split de validation (2 322 images), avec le meilleur poids `best.pt` copie dans `models/damage_yolo.pt`.

| Modele | Epochs | Precision | Recall | mAP50 | mAP50-95 | ms/image | GPU |
|---|---|---|---|---|---|---|---|
| yolov8n (COCO) | 20 | 0.528 | 0.404 | 0.416 | 0.257 | ~2-3 | Tesla T4 |

Resultats par classe :

| Classe | Dommage | Precision | Recall | mAP50 | mAP50-95 |
|---|---|---|---|---|---|
| `be_den` | phare casse | 0.579 | 0.424 | 0.443 | 0.234 |
| `mat_bo_phan` | piece manquante | 0.602 | 0.583 | 0.602 | 0.418 |
| `mop_lom` | bosse | 0.426 | 0.181 | 0.206 | 0.090 |
| `rach` | dechirure | 0.411 | 0.237 | 0.243 | 0.137 |
| `thung` | perforation | 0.499 | 0.423 | 0.400 | 0.248 |
| `tray_son` | rayure | 0.433 | 0.251 | 0.252 | 0.128 |
| `vo_kinh` | vitre brisee | 0.745 | 0.730 | 0.764 | 0.547 |

Evolution du mAP50 : 0.167 a l'epoch 1, 0.311 a l'epoch 10, 0.416 a l'epoch 20. La courbe progresse
encore a la derniere epoch : le modele n'a pas atteint son plateau.

### Analyse

- **Classes bien detectees :** les dommages aux contours nets (vitre brisee, piece manquante, phare casse)
  obtiennent les meilleurs scores, `vo_kinh` en tete avec un mAP50 de 0.764.
- **Classes difficiles :** les dommages subtils (bosse, rayure, dechirure) ont un rappel faible
  (0.18 a 0.25). Leurs limites sont floues, ils sont souvent petits et se confondent avec les reflets
  de la carrosserie.
- **Limite de la mesure :** VehiDE ne fournit pas de jeu de test separe. Le split de validation sert a la
  fois a choisir `best.pt` et a mesurer les performances : les chiffres ci-dessus sont donc
  probablement un peu optimistes.
- **Pistes d'amelioration :** entrainer plus longtemps (la courbe progresse encore), passer a YOLOv8s,
  augmenter `imgsz` pour les petits dommages, ou utiliser la segmentation (les annotations VehiDE sont
  des polygones).

Graphiques de l'entrainement (dossier [results/](results/)) :

- [Courbes d'apprentissage et metriques par epoch](results/results.png) (valeurs brutes : [results.csv](results/results.csv))
- [Courbe precision-rappel par classe](results/BoxPR_curve.png)
- [Matrice de confusion normalisee](results/confusion_matrix_normalized.png)

Lien de telechargement des poids (`models/damage_yolo.pt`) : https://drive.google.com/file/d/1mc_ARt8f7dgppIhFQmzzZH1Er25nodOG/view?usp=sharing

## Rappel

- Ne jamais committer les images VehiDE, le dossier converti `data/vehide_yolo/`,
  le dossier `runs/` ni les poids (`*.pt`, `*.pth`, `*.onnx`) : ils sont exclus par le `.gitignore`.
- Partager le modele entraine par un lien de telechargement (Google Drive, release GitHub...)
  indique dans la section Resultats.
- Ne jamais ajouter `kaggle.json` ni aucun jeton au depot.
