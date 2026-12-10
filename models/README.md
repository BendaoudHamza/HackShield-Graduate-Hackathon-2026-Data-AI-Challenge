# Modèle de détection des dommages

Ce dossier doit contenir le fichier `damage_yolo.pt` : le détecteur YOLOv8n fine-tuné sur VehiDE et utilisé par l'agent image (`vericlaim/agents/image_agent.py`) pour analyser les photos.

Le fichier n'est **pas versionné** (les fichiers `*.pt` sont exclus par le `.gitignore`). Il est optionnel : sans lui, les SVG du kit sont analysés normalement et les photos sont signalées en `low_quality` avec le message `modele image absent`.

## Installation

1. Installer la bibliothèque, dans l'environnement virtuel du projet :

   ```bash
   pip install ultralytics
   ```

2. Télécharger les poids : https://drive.google.com/file/d/1mc_ARt8f7dgppIhFQmzzZH1Er25nodOG/view?usp=sharing

3. Copier le fichier téléchargé dans ce dossier sous le nom exact `damage_yolo.pt` :

   ```text
   models/damage_yolo.pt
   ```

   Le chemin est calculé depuis la racine du projet : il fonctionne quel que soit le dossier de lancement. Pour utiliser un autre emplacement, définir la variable d'environnement `VERICLAIM_DAMAGE_MODEL` avec le chemin complet du fichier.

## Vérifier que le modèle est chargé

Depuis la racine du dépôt, analyser une photo (au moins 224 × 224 pixels) :

```bash
python -c "from pathlib import Path; from vericlaim.agents import image_agent; print(image_agent.run(Path('ma-photo.jpg')))"
```

- Modèle chargé : la commande affiche une preuve `ev-img-...` avec `'method': 'yolo-vehide'` et la liste des `detections`.
- Modèle absent : la commande se termine par `LowQuality: modele image absent`.
- Modèle présent mais bibliothèque absente : `ModuleNotFoundError: No module named 'PIL'` ou `'ultralytics'` ; installer `ultralytics` (étape 1).

Résultats, protocole et commandes d'entraînement : [training/README.md](../training/README.md).
