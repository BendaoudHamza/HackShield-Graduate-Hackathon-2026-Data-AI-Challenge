"""Fine-tune the local damage classifier on VehiDE (GPU recommended).

Usage: python -m training.train_damage [--epochs 15] [--batch 48] [--workers 8]
- trains on data/vehide/image/ (VehiDE train), keeping 10% of it to pick the best epoch;
- measures once on data/vehide/validation/ (VehiDE val), which training never sees;
- writes models/damage-effnet-b0.pt and models/damage-effnet-b0.json (metrics and settings).
"""
from __future__ import annotations

import argparse
import json
import random
import time
from datetime import datetime, timezone
from multiprocessing import Pool
from pathlib import Path

import torch
from PIL import Image
from torch import nn
from torch.utils.data import DataLoader, Dataset
from torchvision import transforms as T

from vericlaim.agents.damage_model import IMG_SIZE, NAMES, WEIGHTS, build, eval_transform

VEHIDE = Path(__file__).resolve().parent.parent / "data" / "vehide"
CACHE = VEHIDE / "cache"  # images shrunk once to a 512 px short side: much faster loading
FOLDERS = {"train": ("0Train_via_annos.json", "image/image"), "val": ("0Val_via_annos.json", "validation/validation")}


def _shrink(args: tuple[Path, Path]) -> bool:
    """Cache a shrunk copy; False if the original is unreadable (VehiDE has a few truncated files)."""
    src, dst = args
    if dst.exists():
        return True
    try:
        with Image.open(src) as img:
            img = img.convert("RGB")
            scale = 512 / min(img.size)
            if scale < 1:
                img = img.resize((round(img.width * scale), round(img.height * scale)))
            img.save(dst, "JPEG", quality=90)
        return True
    except OSError:
        return False


def load_items(split: str) -> list[tuple[Path, list[int]]]:
    """[(cached image path, multi-hot labels)], building the cache on first use."""
    annos, folder = FOLDERS[split]
    data = json.loads((VEHIDE / annos).read_text())
    (CACHE / folder).mkdir(parents=True, exist_ok=True)
    items, jobs = [], []
    for name, a in sorted(data.items()):
        src = VEHIDE / folder / name
        if not src.is_file():
            continue
        found = {r["class"] for r in a["regions"]}
        items.append((CACHE / folder / name, [int(c in found) for c in NAMES]))
        jobs.append((src, CACHE / folder / name))
    with Pool() as pool:
        ok = pool.map(_shrink, jobs, chunksize=32)
    if not all(ok):
        print(f"{split}: skipped {ok.count(False)} unreadable image(s)")
    return [item for item, good in zip(items, ok) if good]


class Images(Dataset):
    def __init__(self, items: list[tuple[Path, list[int]]], transform):
        self.items, self.transform = items, transform

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, i: int):
        path, labels = self.items[i]
        with Image.open(path) as img:
            return self.transform(img.convert("RGB")), torch.tensor(labels, dtype=torch.float32)


def average_precision(scores: list[float], labels: list[int]) -> float | None:
    """Mean of the precision at each positive, ranking by score."""
    ranked = sorted(zip(scores, labels), key=lambda x: -x[0])
    hits, total = 0, 0.0
    for i, (_, y) in enumerate(ranked, start=1):
        if y:
            hits += 1
            total += hits / i
    return round(total / hits, 4) if hits else None


@torch.no_grad()
def evaluate(model, loader, device) -> dict:
    model.eval()
    probs, labels = [], []
    for x, y in loader:
        with torch.autocast(device, dtype=torch.float16):
            probs.append(torch.sigmoid(model(x.to(device))).float().cpu())
        labels.append(y)
    p, y = torch.cat(probs), torch.cat(labels)
    ap = {n: average_precision(p[:, i].tolist(), y[:, i].int().tolist()) for i, n in enumerate(NAMES)}
    single = y.sum(1) == 1  # top-1 accuracy on images with exactly one damage class
    top1 = (p[single].argmax(1) == y[single].argmax(1)).float().mean().item()
    f1 = []
    for i in range(len(NAMES)):
        pred, true = p[:, i] >= 0.5, y[:, i] == 1
        tp = (pred & true).sum().item()
        f1.append(2 * tp / max(pred.sum().item() + true.sum().item(), 1))
    return {"mean_ap": round(sum(v for v in ap.values() if v) / len(ap), 4), "ap": ap,
            "macro_f1_at_0_5": round(sum(f1) / len(f1), 4), "top1_single_class": round(top1, 4),
            "n_images": len(y), "n_single_class": int(single.sum())}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--epochs", type=int, default=15)
    ap.add_argument("--batch", type=int, default=48)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--lr", type=float, default=3e-4)
    args = ap.parse_args()
    torch.manual_seed(42)
    device = "cuda" if torch.cuda.is_available() else "cpu"

    items = load_items("train")
    random.Random(42).shuffle(items)
    n_hold = len(items) // 10
    hold, train = items[:n_hold], items[n_hold:]
    vehide_val = load_items("val")
    print(f"train {len(train)}, held-out (epoch choice) {len(hold)}, VehiDE val (final) {len(vehide_val)}")

    aug = T.Compose([T.RandomResizedCrop(IMG_SIZE, scale=(0.5, 1.0)), T.RandomHorizontalFlip(),
                     T.ColorJitter(0.2, 0.2, 0.2), T.ToTensor(),
                     T.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])])
    loader = lambda its, tf, shuffle: DataLoader(Images(its, tf), batch_size=args.batch, shuffle=shuffle,  # noqa: E731
                                                 num_workers=args.workers, pin_memory=True,
                                                 persistent_workers=True)
    train_dl, hold_dl, val_dl = loader(train, aug, True), loader(hold, eval_transform(), False), \
        loader(vehide_val, eval_transform(), False)

    model = build(pretrained=True).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=args.lr, total_steps=args.epochs * len(train_dl))
    scaler, loss_fn = torch.amp.GradScaler(), nn.BCEWithLogitsLoss()
    best, history, start = -1.0, [], time.time()
    WEIGHTS.parent.mkdir(exist_ok=True)

    for epoch in range(1, args.epochs + 1):
        model.train()
        total = 0.0
        for x, y in train_dl:
            opt.zero_grad(set_to_none=True)
            with torch.autocast(device, dtype=torch.float16):
                loss = loss_fn(model(x.to(device, non_blocking=True)), y.to(device, non_blocking=True))
            scaler.scale(loss).backward()
            scaler.step(opt)
            scaler.update()
            sched.step()
            total += loss.item() * len(x)
        m = evaluate(model, hold_dl, device)
        history.append({"epoch": epoch, "train_loss": round(total / len(train), 4), **m})
        print(f"epoch {epoch}: loss {total / len(train):.4f}, held-out mAP {m['mean_ap']}, "
              f"top-1 {m['top1_single_class']} ({time.time() - start:.0f}s)")
        if m["mean_ap"] > best:  # keep the best epoch on the held-out part of train
            best = m["mean_ap"]
            torch.save(model.state_dict(), WEIGHTS)

    model.load_state_dict(torch.load(WEIGHTS, map_location=device))
    final = evaluate(model, val_dl, device)
    print(f"VehiDE val (never used in training): {final}")
    report = {"model": "efficientnet_b0 (ImageNet) fine-tuned on VehiDE", "classes": NAMES, "img_size": IMG_SIZE,
              "settings": vars(args), "n_train": len(train), "n_holdout": len(hold),
              "best_epoch": max(history, key=lambda h: h["mean_ap"])["epoch"], "history": history,
              "vehide_val": final, "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "minutes": round((time.time() - start) / 60, 1)}
    WEIGHTS.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
