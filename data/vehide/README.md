# VehiDE (real vehicle-damage photos)

Source: Kaggle `hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection` (13,945 photos, VIA polygon
annotations, Apache-2.0, about 2.35 GB). The images are NOT committed (see `.gitignore`).

Expected layout after download and extraction:

    data/vehide/image/                 (all photos)
    data/vehide/0Train_via_annos.json
    data/vehide/0Val_via_annos.json

Commands (from the repository root):

    python -m vericlaim.vision.train --inspect
    python -m vericlaim.vision.train --n-train 3000 --n-val 1000
    python eval/vehide_claims.py --n-each 20
    python eval/run_eval.py --split vehide --compare

`python -m vericlaim.vision.train --synthetic` runs a smoke test on a procedural mini-dataset (not real data).
