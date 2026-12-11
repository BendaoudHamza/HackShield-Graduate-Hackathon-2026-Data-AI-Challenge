# Modèles, datasets et licences (partie multimodale)

## Datasets

| Dataset | Source | Licence | Vérifié le | Usage |
| --- | --- | --- | --- | --- |
| VehiDE | https://www.kaggle.com/datasets/hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection (déposant : Hendrichs Cullen, mise à jour indiquée « il y a 3 ans ») | **Apache 2.0**, telle qu'affichée sur la page Kaggle | 2026-12-09, lecture directe de la page | Évaluation de la vision (split de test figé), calibration (split dev), fine-tuning éventuel (P2) |
| Données synthétiques du kit AXA | `data/sample-claim`, `data/synthetic-dataset` | Fournies par les organisateurs | — | Démonstration et tests |

### Contenu de VehiDE mesuré localement

13 945 images JPEG : 11 621 en entraînement et 2 324 en validation. 36 081 polygones, répartis en 7 classes de type de dommage. Il n'y a **aucune annotation de pièce du véhicule**. Les statistiques sont dans `results/multimodal/vehide_stats.json`.

### Précautions

- La licence est celle **déclarée par le déposant sur Kaggle**. La page ne donne aucune référence bibliographique précise à citer. Dans la présentation, nous citons la page Kaggle et le nom du dataset (VehiDE).
- Les images sont des photographies de véhicules et peuvent montrer des plaques d'immatriculation. Elles ne sont **jamais commitées** (`data/vehide/*` est ignoré par Git). En démonstration, nous n'afficherons que des exemples choisis, sans plaque lisible.
- Les noms de classes d'origine sont en vietnamien. La traduction (`tray_son` → rayure, `mop_lom` → bosse, `rach` → fissure, `mat_bo_phan` → pièce manquante, `be_den` → phare cassé, `thung` → perforation, `vo_kinh` → bris de verre) est notre interprétation.

## Bibliothèques

| Outil | Licence | Rôle |
| --- | --- | --- |
| pypdfium2 | Apache-2.0 / BSD-3 | Texte et rendu des PDF |
| pypdf | BSD-3 | Lecture PDF (secours) |
| resvg-py | MPL-2.0 | Rastérisation des SVG |
| defusedxml | PSF | Analyse XML sécurisée |
| OpenCV (headless) | Apache-2.0 | Qualité d'image, heuristique de localisation |
| openai (SDK) | Apache-2.0 | Responses API (optionnel) |
| reportlab | BSD | Génération de PDF de test |
| rapidocr-onnxruntime (P1) | Apache-2.0 | OCR léger CPU |
| Ultralytics YOLO (baseline, P1/P2) | **AGPL-3.0** | Point de comparaison et fine-tuning éventuel. Licence à mentionner. |
