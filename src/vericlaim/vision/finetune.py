"""Fine-tune ResNet-18 end-to-end on VehiDE (multi-task) and export the backbone for the VeriClaim pipeline (owner: AI).

python -m vericlaim.vision.finetune --n-train 200 --epochs 1        # speed test
python -m vericlaim.vision.finetune --epochs 3 --seed 42            # real run (all train images)
Then:
python -m vericlaim.vision.train --embedder resnet18-ft --n-train 11621 --n-val 2324 --seed 42 --out models\\vision_resnet18_ft_seed42.json --metrics-out results\\vision\\metrics_resnet18_ft_seed42.json

Tasks (one shared backbone): severity (3 classes), log damage-fraction (regression), 7 damage types (multi-label).
The validation split is NOT used for selection: the last epoch is saved, so validation metrics stay clean.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageFile

from .features import ResNetEmbedder
from .train import load_split
from .via import build_image_index, fit_bins

ImageFile.LOAD_TRUNCATED_IMAGES = True

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_WEIGHTS = ROOT / "models" / "resnet18_finetuned.pt"
CLASSES = ["tray_son", "mop_lom", "rach", "mat_bo_phan", "be_den", "vo_kinh", "thung"]  # original VehiDE names
SEV = ["minor", "moderate", "severe"]
MEAN, STD = [0.485, 0.456, 0.406], [0.229, 0.224, 0.225]


class ResNetFTEmbedder(ResNetEmbedder):
    """Fine-tuned ResNet-18 backbone (512-d). Weights: models/resnet18_finetuned.pt or $VERICLAIM_FT_WEIGHTS."""
    name = "resnet18-ft"

    def __init__(self, weights_path=None) -> None:
        import torch
        from torchvision.models import ResNet18_Weights, resnet18
        path = Path(weights_path or os.environ.get("VERICLAIM_FT_WEIGHTS", DEFAULT_WEIGHTS))
        if not path.exists():
            raise FileNotFoundError(f"fine-tuned weights not found: {path} (run vericlaim.vision.finetune first)")
        m = resnet18(weights=None)
        m.fc = torch.nn.Identity()
        m.load_state_dict(torch.load(path, map_location="cpu", weights_only=False)["backbone"])
        self.model, self.tf, self.torch = m.eval(), ResNet18_Weights.DEFAULT.transforms(), torch


class DamageDS:
    def __init__(self, annos, index, bins, tf):
        self.annos, self.index, self.bins, self.tf = annos, index, bins, tf

    def __len__(self):
        return len(self.annos)

    def __getitem__(self, i):
        a = self.annos[i]
        with Image.open(self.index[a.filename]) as im:
            im.draft("RGB", (640, 640))
            x = self.tf(im.convert("RGB"))
        sev = SEV.index(self.bins.label(a.damage_fraction))
        logf = float(np.log(np.clip(a.damage_fraction, 1e-5, 1)))
        types = np.array([1.0 if c in a.classes else 0.0 for c in CLASSES], dtype=np.float32)
        return x, sev, logf, types


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--vehide", default=str(ROOT / "data" / "vehide"))
    ap.add_argument("--n-train", type=int, default=11621)
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--img", type=int, default=224, help="train crop size (160 = faster on CPU)")
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--lr", type=float, default=1e-4, help="backbone lr (heads use 10x)")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default=str(DEFAULT_WEIGHTS))
    ap.add_argument("--init", default=None, help="resume: start from this fine-tuned checkpoint instead of ImageNet weights")
    a = ap.parse_args()

    import torch
    import torch.nn as nn
    from torch.utils.data import DataLoader
    from torchvision import transforms as T
    from torchvision.models import ResNet18_Weights, resnet18

    random.seed(a.seed); np.random.seed(a.seed); torch.manual_seed(a.seed)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    root = Path(a.vehide)
    index = build_image_index(root / "image")
    tr = load_split(root / "0Train_via_annos.json", index, a.n_train, a.seed)
    bins = fit_bins([x.damage_fraction for x in tr])
    print(f"device={device} | {len(tr)} train images | bins q1={bins.q1:.4f} q2={bins.q2:.4f}")

    tf = T.Compose([T.RandomResizedCrop(a.img, scale=(0.6, 1.0)), T.RandomHorizontalFlip(),
                    T.ColorJitter(0.2, 0.2, 0.2), T.ToTensor(), T.Normalize(MEAN, STD)])
    ds = DamageDS(tr, index, bins, tf)
    dl = DataLoader(ds, batch_size=a.batch, shuffle=True, num_workers=a.workers, drop_last=True,
                    persistent_workers=a.workers > 0)

    # loss weights from the training set only
    sev_y = np.array([SEV.index(bins.label(x.damage_fraction)) for x in tr])
    sev_w = torch.tensor(len(sev_y) / (3 * np.maximum(np.bincount(sev_y, minlength=3), 1)), dtype=torch.float32)
    Y = np.array([[c in x.classes for c in CLASSES] for x in tr], dtype=np.float32)
    pos_w = torch.tensor(np.clip((len(Y) - Y.sum(0)) / np.maximum(Y.sum(0), 1), 1, 5), dtype=torch.float32)
    logf_all = np.log(np.clip([x.damage_fraction for x in tr], 1e-5, 1))
    mu, sd = float(logf_all.mean()), float(logf_all.std() + 1e-6)

    backbone = resnet18(weights=ResNet18_Weights.DEFAULT)
    backbone.fc = nn.Identity()
    drop = nn.Dropout(0.2)
    heads = nn.ModuleDict({"sev": nn.Linear(512, 3), "frac": nn.Linear(512, 1), "types": nn.Linear(512, len(CLASSES))})
    if a.init:
        ck = torch.load(a.init, map_location="cpu", weights_only=False)
        backbone.load_state_dict(ck["backbone"])
        if "heads" in ck:
            heads.load_state_dict(ck["heads"])
        print("resuming from", a.init)
    backbone.to(device); heads.to(device); drop.to(device)
    opt = torch.optim.AdamW([{"params": backbone.parameters(), "lr": a.lr},
                             {"params": heads.parameters(), "lr": a.lr * 10}], weight_decay=1e-4)
    total = a.epochs * len(dl)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=total)
    ce = nn.CrossEntropyLoss(weight=sev_w.to(device))
    bce = nn.BCEWithLogitsLoss(pos_weight=pos_w.to(device))
    huber = nn.SmoothL1Loss()

    history, step, t0 = [], 0, time.time()
    for ep in range(a.epochs):
        backbone.train(); heads.train(); drop.train()
        run_loss = run_acc = n = 0
        for x, sev, logf, types in dl:
            x, sev, types = x.to(device), sev.to(device), types.to(device)
            logf = ((logf.float() - mu) / sd).to(device)
            f = drop(backbone(x))
            ls, lf, lt = heads["sev"](f), heads["frac"](f)[:, 0], heads["types"](f)
            loss = ce(ls, sev) + 0.5 * huber(lf, logf) + bce(lt, types)
            opt.zero_grad(); loss.backward(); opt.step(); sched.step()
            step += 1
            run_loss += loss.item() * len(x); run_acc += float((ls.argmax(1) == sev).sum()); n += len(x)
            if step % 10 == 0 or step == 1:
                el = time.time() - t0
                print(f"epoch {ep + 1}/{a.epochs} step {step}/{total} loss {run_loss / n:.3f} "
                      f"train-sev-acc {run_acc / n:.3f} | {el / 60:.1f} min elapsed, ~{el / step * (total - step) / 60:.1f} min left", flush=True)
        history.append({"epoch": ep + 1, "loss": round(run_loss / n, 4), "train_severity_acc": round(run_acc / n, 4)})

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    torch.save({"backbone": backbone.state_dict(), "heads": heads.state_dict(),
                "meta": {"seed": a.seed, "epochs": a.epochs, "img": a.img, "n_train": len(tr), "classes": CLASSES,
                         "torch": str(torch.__version__), "bins": [bins.q1, bins.q2]}}, out)
    out.with_suffix(".history.json").write_text(json.dumps(history, indent=2), encoding="utf-8")
    print("saved", out, "| total", round((time.time() - t0) / 60, 1), "min")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
