"""Build vehide_yolo_kaggle.ipynb from the scripts in this folder (single source of truth).

    python eval/vision/build_notebook.py
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def md(text: str) -> dict:
    return {"cell_type": "markdown", "metadata": {}, "source": text.strip("\n").splitlines(keepends=True)}


def code(text: str) -> dict:
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
            "source": text.strip("\n").splitlines(keepends=True)}


def writefile(name: str) -> dict:
    return code(f"%%writefile {name}\n" + (HERE / name).read_text(encoding="utf-8"))


CELLS = [
    md("""
# VeriClaim - VehiDE damage detector (fine-tuned vs zero-shot)

Team reLU. Generated from `eval/vision/` in the repo; edit the scripts there, not this notebook.

**How to run**
1. Interactive check first: keep `SMOKE = True`, run all cells (about 5 min). Fix anything that fails.
2. Set `SMOKE = False`, then **Save Version -> Save & Run All (Commit)** so training runs in the background
   (closing the browser does not stop it). Accelerator: GPU T4 x2, Internet on.
3. When the version finishes, download `export/` from the Output tab.

**Protocol**: test = VehiDE's official validation annotations, never used for training or model selection;
train/val = VehiDE train annotations split 90/10 by file-name hash. Both models are evaluated on the same test
split with identical settings.
"""),
    code("""
SMOKE = True          # True: 200 images per split, 1 epoch, to check the pipeline. False: full run.
MODEL = "yolo26s.pt"  # Ultralytics' recommended detector family; 's' balances accuracy and CPU inference speed
TIME_HOURS = 4.5      # wall-clock cap for training (Ultralytics `time=` overrides epochs)
EPOCHS = 80
DEVICE = "0,1"        # both T4s (DDP). If DDP fails, set DEVICE = "0".
DATA_DIR = "/kaggle/working/vehide_yolo"
EXPORT = "/kaggle/working/export"
RUN_NAME = "vehide_yolo26s_smoke" if SMOKE else "vehide_yolo26s"
"""),
    code("""
!pip -q install -U ultralytics
!nvidia-smi -L
import torch
import ultralytics

print("ultralytics", ultralytics.__version__, "| torch", torch.__version__, "| GPUs", torch.cuda.device_count())
"""),
    code("""
# What does the dataset look like? (layout is detected by the converter, this is for the log)
!find /kaggle/input -maxdepth 4 -type d | head -40
!find /kaggle/input -name "*.json" -size +1k -exec ls -la {} \\;
"""),
    writefile("vehide_to_yolo.py"),
    writefile("eval_detectors.py"),
    code("""
limit = "--limit 200" if SMOKE else ""
!python vehide_to_yolo.py --src /kaggle/input --out {DATA_DIR} --workers 4 {limit}
"""),
    code("""
# Sanity check: draw ground-truth boxes on a few training images
import os
import random
from pathlib import Path

from PIL import Image, ImageDraw

os.makedirs(EXPORT, exist_ok=True)
names = [ln.split(":", 1)[1].strip() for ln in open(f"{DATA_DIR}/data.yaml") if ln.startswith("  ")]
imgs = sorted(Path(f"{DATA_DIR}/images/train").glob("*.jpg"))
random.Random(0).shuffle(imgs)
tiles = []
for p in imgs[:6]:
    im = Image.open(p).convert("RGB")
    w, h = im.size
    d = ImageDraw.Draw(im)
    for line in open(str(p).replace("/images/", "/labels/").replace(".jpg", ".txt")):
        c, *box = line.split()
        cx, cy, bw, bh = map(float, box)
        d.rectangle([(cx-bw/2)*w, (cy-bh/2)*h, (cx+bw/2)*w, (cy+bh/2)*h], outline="red", width=3)
        d.text(((cx-bw/2)*w + 3, (cy-bh/2)*h + 3), names[int(c)], fill="yellow")
    tiles.append(im.resize((480, 360)))
sheet = Image.new("RGB", (480*3, 360*2))
for i, t in enumerate(tiles):
    sheet.paste(t, ((i % 3) * 480, (i // 3) * 360))
sheet.save(f"{EXPORT}/sanity_gt_boxes.jpg")
sheet
"""),
    code("""
epochs = 1 if SMOKE else EPOCHS
time_arg = "" if SMOKE else f"time={TIME_HOURS}"
args = (f"model={MODEL} data={DATA_DIR}/data.yaml epochs={epochs} {time_arg} patience=15 imgsz=640 batch=32 "
        f"device={DEVICE} workers=4 seed=0 deterministic=True project=/kaggle/working/runs name={RUN_NAME} "
        "exist_ok=True plots=True")
!yolo detect train {args}
"""),
    code("""
import glob

best = sorted(glob.glob(f"/kaggle/working/runs/**/{RUN_NAME}/weights/best.pt", recursive=True))[-1]
print("best weights:", best)
!python eval_detectors.py --data {DATA_DIR}/data.yaml --finetuned {best} --out {EXPORT} --device 0
"""),
    code("""
# Collect everything needed for the repo / report, and drop the converted images from the output
import json
import shutil

run_dir = Path(best).parent.parent
shutil.copy(best, f"{EXPORT}/{RUN_NAME}.pt")
ARTEFACTS = ["results.csv", "args.yaml", "results.png", "confusion_matrix_normalized.png",
             "BoxPR_curve.png", "PR_curve.png"]
for f in ARTEFACTS:
    if (run_dir / f).exists():
        shutil.copy(run_dir / f, f"{EXPORT}/train_{f}")
shutil.copy(f"{DATA_DIR}/dataset_summary.json", EXPORT)
shutil.copy(f"{DATA_DIR}/data.yaml", f"{EXPORT}/data.yaml")
shutil.rmtree(f"{DATA_DIR}/images", ignore_errors=True)
shutil.make_archive("/kaggle/working/vericlaim_vision_export", "zip", EXPORT)
print(json.dumps(json.load(open(f"{EXPORT}/detector_metrics.json")), indent=1)[:3000])
"""),
]


def main() -> None:
    nb = {
        "cells": CELLS,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python"},
            "kaggle": {"accelerator": "nvidiaTeslaT4", "isInternetEnabled": True},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    target = HERE / "vehide_yolo_kaggle.ipynb"
    target.write_text(json.dumps(nb, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("wrote", target)


if __name__ == "__main__":
    main()
