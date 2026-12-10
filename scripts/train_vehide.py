#!/usr/bin/env python
"""Train a Faster R-CNN damage detector on VehiDE (BUILD_GUIDE S4c, backend 2).

Typical use (Colab GPU, see notebooks/train_vehide_colab.ipynb)::

    python scripts/train_vehide.py --root /content/vehide --inspect
    python scripts/train_vehide.py --root /content/vehide --label-key <key> --epochs 1 --limit 200 --out /content/smoke
    python scripts/train_vehide.py --root /content/vehide --label-key <key> --epochs 12 --bs 4 --out /content/drive/MyDrive/vehide_run

What it does
------------
* Reads the VIA annotation files (``0Train_via_annos.json`` / ``0Val_via_annos.json``), turns each
  polygon into an axis-aligned box (the pipeline needs "whether / what / how much", not masks).
* Model: torchvision Faster R-CNN ResNet-50-FPN v2, COCO-pretrained, new box head for the VehiDE
  classes. SGD + warmup + cosine schedule, AMP on GPU, horizontal-flip augmentation.
* Honest evaluation protocol:
    - the TRAIN json is split by image (fixed seed) into ``train`` and ``dev``;
    - ``dev`` picks the best epoch AND the score threshold;
    - the official VAL json is the held-out ``test`` set, used ONCE at the end.
* Writes to ``--out``: ``best.pt``, ``last.pt`` (resume), ``classes.json`` (classes + chosen score
  threshold), ``metrics.json`` (per-epoch history), ``eval-vision.json`` (final held-out numbers).

The label key is NEVER guessed: run ``--inspect`` first and pass ``--label-key``. (If the annotations
contain exactly one ``region_attributes`` key it is used automatically and announced.)

The annotation / metric helpers below are pure Python so they can be unit-tested without torch
(tests/test_train_vehide_utils.py). Only the training / inference code needs torch.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

try:  # torch is only needed for training; the helpers must import without it
    import torch
    from torch.utils.data import DataLoader, Dataset
except ImportError:  # pragma: no cover - exercised on machines without torch
    torch = None  # type: ignore[assignment]
    DataLoader = None  # type: ignore[assignment]
    Dataset = object  # type: ignore[assignment,misc]

IMG_EXT = {".jpg", ".jpeg", ".png"}
DEFAULT_TRAIN_JSON = "0Train_via_annos.json"
DEFAULT_VAL_JSON = "0Val_via_annos.json"
THRESHOLD_GRID = [round(0.10 + 0.05 * i, 2) for i in range(17)]  # 0.10 .. 0.90


# ============================================================================ annotations (pure Python)


_NAME_KEYS = ("filename", "name", "file_name", "file", "image", "img", "image_name")
_SIZE_SUFFIX = re.compile(r"^(.+\.(?:jpe?g|png))\d+$", re.IGNORECASE)


def _entry_filename(key: Any, entry: dict) -> str | None:
    """Image file name of one annotation entry: a name field, else the dict key (with VIA's size suffix removed)."""
    for k in _NAME_KEYS:
        v = entry.get(k)
        if isinstance(v, str) and Path(v).suffix.lower() in IMG_EXT:
            return v
    if isinstance(key, str):
        if Path(key).suffix.lower() in IMG_EXT:
            return key
        m = _SIZE_SUFFIX.match(key)
        if m:
            return m.group(1)
    return None


def _find_entries(data: Any, depth: int = 3) -> list[dict]:
    """Locate the image entries wherever they sit (top level, ``_via_img_metadata``, any wrapper key)."""
    own: list[dict] = []
    pairs = list(data.items()) if isinstance(data, dict) else [(None, x) for x in data] if isinstance(data, list) else []
    for key, value in pairs:
        if isinstance(value, dict):
            name = _entry_filename(key, value)
            if name:
                own.append({**value, "filename": name})
    best = own
    if depth > 0:
        for _key, value in pairs:
            if isinstance(value, (dict, list)):
                found = _find_entries(value, depth - 1)
                if len(found) > len(best):
                    best = found
    return best


def load_via_entries(path: Path) -> list[dict]:
    """VIA-style export -> list of image entries, each with a ``filename`` (see ``describe_structure``)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return _find_entries(data)


def describe_structure(path: Path) -> list[str]:
    """Raw shape of an annotation file, to diagnose an unexpected layout."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    lines = [f"  top level: {type(data).__name__}"
             + (f" with {len(data)} keys" if isinstance(data, dict) else f" with {len(data)} items"
                if isinstance(data, list) else "")]
    if isinstance(data, dict):
        lines.append(f"  first keys: {[str(k)[:60] for k in list(data)[:5]]}")
        first = next(iter(data.values()), None)
    else:
        first = data[0] if isinstance(data, list) and data else None
    if isinstance(first, dict):
        lines.append(f"  first value keys: {list(first)[:15]}")
    if first is not None:
        lines.append(f"  first value (truncated): {json.dumps(first, ensure_ascii=False)[:500]}")
    return lines


def iter_regions(entry: dict) -> list[dict]:
    regions = entry.get("regions") or {}
    items = list(regions.values()) if isinstance(regions, dict) else list(regions)
    return [r for r in items if isinstance(r, dict)]


def shape_to_box(shape: dict | None) -> list[float] | None:
    """polygon / polyline / rect / circle / ellipse -> [x0, y0, x1, y1], else None."""
    if not isinstance(shape, dict):
        return None
    kind = shape.get("name")
    try:
        if kind in ("polygon", "polyline"):
            xs, ys = shape["all_points_x"], shape["all_points_y"]
            if not xs or len(xs) != len(ys):
                return None
            return [float(min(xs)), float(min(ys)), float(max(xs)), float(max(ys))]
        if kind == "rect":
            x, y, w, h = (float(shape[k]) for k in ("x", "y", "width", "height"))
            return [x, y, x + w, y + h]
        if kind == "circle":
            cx, cy, r = (float(shape[k]) for k in ("cx", "cy", "r"))
            return [cx - r, cy - r, cx + r, cy + r]
        if kind == "ellipse":
            cx, cy, rx, ry = (float(shape[k]) for k in ("cx", "cy", "rx", "ry"))
            return [cx - rx, cy - ry, cx + rx, cy + ry]
    except (KeyError, TypeError, ValueError):
        return None
    return None


_STRUCTURAL_KEYS = {"shape_attributes", "region_attributes", "all_x", "all_y"}


def region_to_box(region: dict) -> list[float] | None:
    """Box of one region. Two layouts: VIA (``shape_attributes``) and the flat VehiDE one (``all_x``/``all_y``)."""
    shape = region.get("shape_attributes")
    if isinstance(shape, dict):
        return shape_to_box(shape)
    if "all_x" in region and "all_y" in region:
        return shape_to_box({"name": "polygon", "all_points_x": region["all_x"], "all_points_y": region["all_y"]})
    return None


def region_shape_name(region: dict) -> str | None:
    shape = region.get("shape_attributes")
    if isinstance(shape, dict):
        return shape.get("name")
    return "flat-polygon(all_x/all_y)" if "all_x" in region else None


def region_attribute_names(region: dict) -> list[str]:
    """Candidate label keys: ``region_attributes`` keys (VIA) and plain scalar fields on the region (VehiDE ``class``)."""
    names = list((region.get("region_attributes") or {}).keys())
    names += [k for k, v in region.items() if k not in _STRUCTURAL_KEYS and not isinstance(v, (list, dict))]
    return names


def region_label(region: dict, key: str) -> str | None:
    """Label of a region as a string: ``region_attributes[key]`` (VIA, checkboxes give ``{"dent": true}``)
    or, for the flat layout, the region's own field ``key`` (e.g. ``class``)."""
    value = (region.get("region_attributes") or {}).get(key)
    if value is None and key not in _STRUCTURAL_KEYS:
        value = region.get(key)
    if isinstance(value, dict):  # checkbox / multi-choice
        on = sorted(k for k, v in value.items() if v)
        value = on[0] if on else None
    elif isinstance(value, list):
        value = value[0] if value else None
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def index_images(root: Path) -> dict[str, str]:
    """filename -> full path for every image under ``root`` (first one wins on duplicates)."""
    index: dict[str, str] = {}
    for dirpath, _dirs, files in os.walk(root):
        for fn in sorted(files):
            if Path(fn).suffix.lower() in IMG_EXT:
                index.setdefault(fn, os.path.join(dirpath, fn))
    return index


def attribute_keys(entries: list[dict]) -> Counter:
    keys: Counter = Counter()
    for entry in entries:
        for region in iter_regions(entry):
            keys.update(region_attribute_names(region))
    return keys


def inspect_annotations(entries: list[dict], image_index: dict[str, str]) -> dict[str, Any]:
    """Everything a human needs to choose ``--label-key`` and spot surprises."""
    shapes: Counter = Counter()
    keys = attribute_keys(entries)
    values: dict[str, Counter] = {k: Counter() for k in keys}
    per_image: list[int] = []
    missing_files = 0
    for entry in entries:
        regions = iter_regions(entry)
        per_image.append(len(regions))
        if Path(entry["filename"]).name not in image_index:
            missing_files += 1
        for region in regions:
            shapes[region_shape_name(region)] += 1
            for k in keys:
                v = region_label(region, k)
                if v is not None:
                    values[k][v] += 1
    return {
        "images_in_json": len(entries),
        "images_with_regions": sum(1 for n in per_image if n),
        "images_without_regions": sum(1 for n in per_image if not n),
        "images_missing_on_disk": missing_files,
        "regions_total": sum(per_image),
        "regions_per_image_mean": round(sum(per_image) / len(per_image), 2) if per_image else 0.0,
        "regions_per_image_max": max(per_image, default=0),
        "shape_types": dict(shapes),
        "region_attribute_keys": dict(keys),
        "values_by_key": {k: dict(c.most_common(30)) for k, c in values.items()},
        "values_count_by_key": {k: len(c) for k, c in values.items()},
    }


def pick_label_key(entries: list[dict], requested: str | None) -> str:
    keys = attribute_keys(entries)
    if requested:
        if requested not in keys:
            raise SystemExit(f"--label-key {requested!r} not found. Keys present: {dict(keys)}. Run --inspect.")
        return requested
    if len(keys) == 1:
        only = next(iter(keys))
        print(f"[info] --label-key not given; the only region_attributes key is {only!r}, using it.")
        return only
    raise SystemExit(f"--label-key is required: region_attributes keys are {dict(keys)}. Run --inspect first.")


def build_raw_items(entries: list[dict], image_index: dict[str, str], label_key: str,
                    ignore: set[str]) -> tuple[list[dict], dict[str, int]]:
    """-> items ``{"path", "filename", "boxes", "labels"(str)}`` and counters of what was dropped."""
    drop: Counter = Counter()
    items: list[dict] = []
    for entry in entries:
        name = Path(entry["filename"]).name
        path = image_index.get(name)
        if path is None:
            drop["image_missing_on_disk"] += 1
            continue
        boxes: list[list[float]] = []
        labels: list[str] = []
        for region in iter_regions(entry):
            box = region_to_box(region)
            label = region_label(region, label_key)
            if box is None:
                drop["region_bad_shape"] += 1
            elif label is None:
                drop["region_no_label"] += 1
            elif label in ignore:
                drop["region_ignored_label"] += 1
            elif box[2] - box[0] < 2 or box[3] - box[1] < 2:
                drop["region_degenerate_box"] += 1
            else:
                boxes.append(box)
                labels.append(label)
        items.append({"path": path, "filename": name, "boxes": boxes, "labels": labels})
    return items, dict(drop)


def build_classes(items: list[dict], min_count: int = 1) -> list[str]:
    counts = Counter(lb for it in items for lb in it["labels"])
    kept = [(c, n) for c, n in counts.items() if n >= min_count]
    return [c for c, _ in sorted(kept, key=lambda t: (-t[1], t[0]))]


def encode_items(items: list[dict], classes: list[str]) -> tuple[list[dict], int]:
    """string labels -> ids 1..N (0 = background). Unknown labels are dropped and counted."""
    ids = {c: i + 1 for i, c in enumerate(classes)}
    dropped = 0
    out = []
    for it in items:
        boxes, labels = [], []
        for box, lb in zip(it["boxes"], it["labels"]):
            if lb in ids:
                boxes.append(box)
                labels.append(ids[lb])
            else:
                dropped += 1
        out.append({**it, "boxes": boxes, "labels": labels})
    return out, dropped


def split_by_image(items: list[dict], dev_frac: float, seed: int) -> tuple[list[dict], list[dict]]:
    """Deterministic split by image (never by region), independent of the order of ``items``."""
    ordered = sorted(items, key=lambda it: it["filename"])
    positions = list(range(len(ordered)))
    random.Random(seed).shuffle(positions)
    n_dev = max(1, int(round(len(ordered) * dev_frac))) if len(ordered) > 1 else 0
    dev_pos = set(positions[:n_dev])
    train = [it for i, it in enumerate(ordered) if i not in dev_pos]
    dev = [it for i, it in enumerate(ordered) if i in dev_pos]
    return train, dev


# ============================================================================ metrics (pure Python)


def box_iou(a: list[float], b: list[float]) -> float:
    ix0, iy0, ix1, iy1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def _prf(tp: int, fp: int, fn: int) -> dict[str, float]:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4), "tp": tp, "fp": fp, "fn": fn}


def box_prf(preds: list[dict], gts: list[dict], threshold: float, iou: float = 0.5) -> dict[str, float]:
    """Class-aware box precision/recall/F1: greedy matching by score, IoU >= ``iou``."""
    tp = fp = fn = 0
    for p, g in zip(preds, gts):
        order = sorted((i for i, s in enumerate(p["scores"]) if s >= threshold), key=lambda i: -p["scores"][i])
        taken: set[int] = set()
        for i in order:
            best, best_iou = -1, 0.0
            for j, gbox in enumerate(g["boxes"]):
                if j in taken or g["labels"][j] != p["labels"][i]:
                    continue
                v = box_iou(p["boxes"][i], gbox)
                if v >= iou and v > best_iou:
                    best, best_iou = j, v
            if best >= 0:
                taken.add(best)
                tp += 1
            else:
                fp += 1
        fn += len(g["boxes"]) - len(taken)
    return _prf(tp, fp, fn)


def choose_threshold(preds: list[dict], gts: list[dict], grid: list[float] | None = None) -> tuple[float, list[dict]]:
    """Threshold with the best box F1 on the DEV split (ties -> the higher threshold)."""
    table = [{"threshold": t, **box_prf(preds, gts, t)} for t in (grid or THRESHOLD_GRID)]
    best = max(table, key=lambda row: (row["f1"], row["threshold"]))
    return best["threshold"], table


def image_level(preds: list[dict], gts: list[dict], threshold: float) -> dict[str, Any]:
    """Image is 'damaged' if any detection >= threshold. Ground truth: at least one labelled region."""
    tp = fp = fn = tn = 0
    for p, g in zip(preds, gts):
        pred = any(s >= threshold for s in p["scores"])
        truth = bool(g["boxes"])
        tp += pred and truth
        fp += pred and not truth
        fn += (not pred) and truth
        tn += (not pred) and not truth
    out = _prf(tp, fp, fn)
    out.update({"tn": tn, "positives": tp + fn, "negatives": fp + tn})
    out["note"] = ("no negative images in this split: precision is trivially 1.0, read recall"
                   if fp + tn == 0 else "")
    return out


# ============================================================================ torch parts


class ViaDataset(Dataset):  # type: ignore[misc,valid-type]
    def __init__(self, items: list[dict], train: bool, jitter: float = 0.0) -> None:
        self.items, self.train, self.jitter = items, train, jitter

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, idx: int):
        from PIL import Image, ImageFile
        from torchvision.transforms import ColorJitter
        from torchvision.transforms.functional import pil_to_tensor

        ImageFile.LOAD_TRUNCATED_IMAGES = True
        it = self.items[idx]
        try:
            with Image.open(it["path"]) as img:
                img = img.convert("RGB")
        except (OSError, ValueError):
            img = Image.new("RGB", (640, 480), color=(0, 0, 0))
            it = {**it, "boxes": [], "labels": []}

        w, h = img.size
        boxes, labels = [], []
        for (x0, y0, x1, y1), lb in zip(it["boxes"], it["labels"]):
            x0, x1 = max(0.0, min(x0, w)), max(0.0, min(x1, w))
            y0, y1 = max(0.0, min(y0, h)), max(0.0, min(y1, h))
            if x1 - x0 >= 2 and y1 - y0 >= 2:
                boxes.append([x0, y0, x1, y1])
                labels.append(lb)
        if self.train and self.jitter > 0:
            img = ColorJitter(self.jitter, self.jitter, self.jitter)(img)
        image = pil_to_tensor(img).float() / 255.0
        target_boxes = torch.tensor(boxes, dtype=torch.float32).reshape(-1, 4)
        if self.train and random.random() < 0.5:  # horizontal flip
            image = image.flip(-1)
            if len(boxes):
                target_boxes = torch.stack(
                    [w - target_boxes[:, 2], target_boxes[:, 1], w - target_boxes[:, 0], target_boxes[:, 3]], dim=1)
        return image, {"boxes": target_boxes, "labels": torch.tensor(labels, dtype=torch.int64)}



def collate(batch):
    return tuple(zip(*batch))


def build_model(num_classes: int, pretrained: bool, min_size: int, max_size: int):
    """Faster R-CNN R50-FPN v2. ``num_classes`` excludes the background (added here)."""
    from torchvision.models.detection import FasterRCNN_ResNet50_FPN_V2_Weights, fasterrcnn_resnet50_fpn_v2
    from torchvision.models.detection.faster_rcnn import FastRCNNPredictor

    if pretrained:
        model = fasterrcnn_resnet50_fpn_v2(
            weights=FasterRCNN_ResNet50_FPN_V2_Weights.COCO_V1, min_size=min_size, max_size=max_size)
        model.roi_heads.box_predictor = FastRCNNPredictor(model.roi_heads.box_predictor.cls_score.in_features,
                                                          num_classes + 1)
    else:  # smoke tests without internet
        model = fasterrcnn_resnet50_fpn_v2(weights=None, weights_backbone=None, num_classes=num_classes + 1,
                                           min_size=min_size, max_size=max_size)
    return model


def load_state_lenient(model, state: dict) -> None:
    """Pretrained backbones use FrozenBatchNorm (no ``num_batches_tracked``); only those keys may differ."""
    res = model.load_state_dict(state, strict=False)
    bad = [k for k in res.missing_keys if not k.endswith("num_batches_tracked")]
    if bad or res.unexpected_keys:
        raise RuntimeError(f"state dict mismatch: missing={bad[:3]} unexpected={res.unexpected_keys[:3]}")


@torch.no_grad() if torch is not None else (lambda f: f)
def predict_all(model, items: list[dict], device, bs: int, workers: int, min_score: float = 0.05):
    loader = DataLoader(ViaDataset(items, train=False), batch_size=bs, shuffle=False, num_workers=workers,
                        collate_fn=collate)
    model.eval()
    preds: list[dict] = []
    gts: list[dict] = []
    for images, targets in loader:
        outs = model([im.to(device) for im in images])
        for out, tgt in zip(outs, targets):
            keep = out["scores"] >= min_score
            preds.append({"boxes": out["boxes"][keep].cpu().tolist(), "scores": out["scores"][keep].cpu().tolist(),
                          "labels": out["labels"][keep].cpu().tolist()})
            gts.append({"boxes": tgt["boxes"].tolist(), "labels": tgt["labels"].tolist()})
    return preds, gts


def map50(preds: list[dict], gts: list[dict], classes: list[str]) -> dict[str, Any]:
    """Box mAP@0.5 and per-class AP@0.5 with torchmetrics (needs pycocotools)."""
    from torchmetrics.detection.mean_ap import MeanAveragePrecision

    metric = MeanAveragePrecision(box_format="xyxy", iou_type="bbox", iou_thresholds=[0.5], class_metrics=True)
    for i in range(0, len(preds), 64):
        metric.update(
            [{"boxes": torch.tensor(p["boxes"], dtype=torch.float32).reshape(-1, 4),
              "scores": torch.tensor(p["scores"], dtype=torch.float32),
              "labels": torch.tensor(p["labels"], dtype=torch.int64)} for p in preds[i:i + 64]],
            [{"boxes": torch.tensor(g["boxes"], dtype=torch.float32).reshape(-1, 4),
              "labels": torch.tensor(g["labels"], dtype=torch.int64)} for g in gts[i:i + 64]])
    res = metric.compute()

    def num(t) -> float | None:
        v = float(t)
        return None if math.isnan(v) or v < 0 else round(v, 4)

    per_class: dict[str, float | None] = {}
    ids = res["classes"].reshape(-1).tolist()
    aps = res["map_per_class"].reshape(-1).tolist()
    for cid, ap in zip(ids, aps):
        if 1 <= int(cid) <= len(classes):
            per_class[classes[int(cid) - 1]] = None if (math.isnan(ap) or ap < 0) else round(ap, 4)
    return {"map50": num(res["map_50"] if "map_50" in res else res["map"]), "ap50_per_class": per_class}


def _save(obj: Any, path: Path) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    torch.save(obj, tmp)
    tmp.replace(path)


def _dump(obj: Any, path: Path) -> None:
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")


# ============================================================================ main


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, required=True, help="folder with the annotation json files and image/")
    ap.add_argument("--train-json", type=Path, default=None)
    ap.add_argument("--val-json", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=Path("runs/vehide"))
    ap.add_argument("--inspect", action="store_true", help="print annotation structure and exit")
    ap.add_argument("--label-key", default=None, help="region_attributes key holding the damage class")
    ap.add_argument("--ignore-labels", default="", help="comma list of labels to drop (e.g. a 'non-damaged' class)")
    ap.add_argument("--min-class-count", type=int, default=1, help="drop classes rarer than this in TRAIN")
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--bs", type=int, default=4)
    ap.add_argument("--lr", type=float, default=0.005, help="SGD lr for bs=4 (torchvision reference: 0.02 for bs=16)")
    ap.add_argument("--weight-decay", type=float, default=1e-4)
    ap.add_argument("--min-size", type=int, default=640, help="model input short side (800 = a later improvement)")
    ap.add_argument("--max-size", type=int, default=1066)
    ap.add_argument("--color-jitter", type=float, default=0.0, help="0 = off; e.g. 0.2")
    ap.add_argument("--dev-frac", type=float, default=0.1, help="share of TRAIN images kept as dev")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--limit", type=int, default=0, help="smoke test: use only N train images (and a few dev/test)")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--no-pretrained", action="store_true", help="skip COCO weights (offline smoke tests only)")
    ap.add_argument("--no-amp", action="store_true")
    ap.add_argument("--resume", type=Path, default=None, help="path to last.pt")
    return ap.parse_args(argv)


def print_inspection(name: str, summary: dict[str, Any]) -> None:
    print(f"\n== {name} ==")
    for k in ("images_in_json", "images_with_regions", "images_without_regions", "images_missing_on_disk",
              "regions_total", "regions_per_image_mean", "regions_per_image_max", "shape_types"):
        print(f"  {k}: {summary[k]}")
    print(f"  region_attributes keys: {summary['region_attribute_keys']}")
    for key, vals in summary["values_by_key"].items():
        print(f"  values of {key!r} ({summary['values_count_by_key'][key]} distinct, top 30): {vals}")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root: Path = args.root
    train_json = args.train_json or root / DEFAULT_TRAIN_JSON
    val_json = args.val_json or root / DEFAULT_VAL_JSON
    for f in (train_json, val_json):
        if not Path(f).is_file():
            raise SystemExit(f"annotation file not found: {f}")

    image_index = index_images(root)
    train_entries = load_via_entries(train_json)
    val_entries = load_via_entries(val_json)
    print(f"[info] {len(image_index)} image files indexed under {root}")

    if args.inspect:
        for label, f in (("TRAIN", train_json), ("VAL", val_json)):
            print(f"\n== {label} file structure: {f} ==")
            print("\n".join(describe_structure(f)))
        if not train_entries or not val_entries:
            print("\n!! No image entries could be parsed. Copy the 'file structure' lines above and send them: "
                  "the annotation layout is different from what this script expects.")
        print_inspection("TRAIN annotations", inspect_annotations(train_entries, image_index))
        print_inspection("VAL annotations", inspect_annotations(val_entries, image_index))
        try:
            from PIL import Image
            sizes, unreadable, boxes_seen, boxes_outside = [], 0, 0, 0
            for entry in train_entries[:200]:
                p = image_index.get(Path(entry["filename"]).name)
                if not p:
                    continue
                try:
                    with Image.open(p) as im:
                        w, h = im.size
                except Exception:  # a broken image must not stop the inspection
                    unreadable += 1
                    continue
                sizes.append((w, h))
                for region in iter_regions(entry):
                    box = region_to_box(region)
                    if box is not None:
                        boxes_seen += 1
                        boxes_outside += box[2] > w + 1 or box[3] > h + 1 or box[0] < -1 or box[1] < -1
            if sizes:
                print(f"\n  image sizes (first {len(sizes)}): min={min(sizes)} max={max(sizes)}")
                print(f"  coordinate check: {boxes_outside} of {boxes_seen} boxes fall outside their image"
                      + ("  <-- annotations may be scaled to another resolution: do NOT train yet" if boxes_outside else "  (ok)"))
            if unreadable:
                print(f"  WARNING: {unreadable} of the first 200 images could not be opened")
        except ImportError:
            pass
        print("\nNext: pick the key that holds the damage class and run a smoke test with"
              " --label-key <key> --epochs 1 --limit 200.\nIf one of the values means 'no damage',"
              " pass it in --ignore-labels so it is not trained as a damage class.")
        return 0

    if torch is None:
        raise SystemExit("torch is not installed. On Colab it is preinstalled; locally: pip install torch torchvision")
    for mod in ("torchvision", "torchmetrics", "pycocotools"):
        try:
            __import__(mod)
        except ImportError:
            raise SystemExit(f"missing package {mod}: pip install torchmetrics pycocotools") from None

    if not train_entries or not val_entries:
        raise SystemExit("no image entries parsed from the annotation files: run --inspect and check the structure")
    random.seed(args.seed)
    torch.manual_seed(args.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_amp = device.type == "cuda" and not args.no_amp
    print(f"[info] device={device} amp={use_amp}")

    label_key = pick_label_key(train_entries, args.label_key)
    ignore = {s.strip() for s in args.ignore_labels.split(",") if s.strip()}
    raw_train, drop_train = build_raw_items(train_entries, image_index, label_key, ignore)
    raw_val, drop_val = build_raw_items(val_entries, image_index, label_key, ignore)
    print(f"[info] dropped while reading TRAIN: {drop_train}\n[info] dropped while reading VAL: {drop_val}")
    if not raw_train or len(raw_train) < 0.5 * len(train_entries):
        raise SystemExit("more than half of the TRAIN images are missing on disk: check --root")

    classes = build_classes(raw_train, args.min_class_count)
    if not classes:
        raise SystemExit("no classes found: check --label-key")
    print(f"[info] {len(classes)} classes: {classes}")
    enc_train, _ = encode_items(raw_train, classes)
    enc_test, dropped_val = encode_items(raw_val, classes)
    train_items, dev_items = split_by_image(enc_train, args.dev_frac, args.seed)
    test_items = enc_test
    if args.limit:
        train_items = train_items[: args.limit]
        dev_items = dev_items[: max(4, args.limit // 5)]
        test_items = test_items[: max(4, args.limit // 5)]
    print(f"[info] images: train={len(train_items)} dev={len(dev_items)} test(official val)={len(test_items)}"
          f" | val regions of unknown class dropped: {dropped_val}")

    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    _dump({"classes": classes, "score_threshold": 0.5, "label_key": label_key}, out / "classes.json")

    model = build_model(len(classes), not args.no_pretrained, args.min_size, args.max_size).to(device)
    params = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.SGD(params, lr=args.lr, momentum=0.9, weight_decay=args.weight_decay)
    loader = DataLoader(ViaDataset(train_items, train=True, jitter=args.color_jitter), batch_size=args.bs,
                        shuffle=True, num_workers=args.workers, collate_fn=collate, drop_last=len(train_items) > args.bs,
                        pin_memory=device.type == "cuda", persistent_workers=args.workers > 0)
    total_iters = max(1, args.epochs * len(loader))
    warmup = min(500, len(loader))

    def lr_factor(it: int) -> float:
        if it < warmup:
            return 0.001 + (1 - 0.001) * it / warmup
        return 0.5 * (1 + math.cos(math.pi * (it - warmup) / max(1, total_iters - warmup)))

    scheduler = torch.optim.lr_scheduler.LambdaLR(optimizer, lr_factor)
    scaler = torch.amp.GradScaler(device.type, enabled=use_amp)

    start_epoch, best_map, history = 0, -1.0, []
    if args.resume and args.resume.is_file():
        ck = torch.load(args.resume, map_location="cpu", weights_only=False)  # our own file
        load_state_lenient(model, ck["model"])
        optimizer.load_state_dict(ck["optimizer"])
        scheduler.load_state_dict(ck["scheduler"])
        start_epoch, best_map, history = ck["epoch"] + 1, ck["best_map"], ck["history"]
        print(f"[info] resumed from {args.resume} at epoch {start_epoch}")

    def checkpoint(epoch_done: int) -> dict[str, Any]:
        return {"model": model.state_dict(), "num_classes": len(classes), "classes": classes,
                "min_size": args.min_size, "max_size": args.max_size, "epoch": epoch_done,
                "best_map": best_map, "history": history}

    t_start = time.time()
    for epoch in range(start_epoch, args.epochs):
        model.train()
        t0, running, n_ok, n_skip = time.time(), 0.0, 0, 0
        for it, (images, targets) in enumerate(loader):
            images = [im.to(device, non_blocking=True) for im in images]
            targets = [{k: v.to(device) for k, v in t.items()} for t in targets]
            with torch.autocast(device_type=device.type, enabled=use_amp):
                loss = sum(model(images, targets).values())
            if not torch.isfinite(loss):
                n_skip += 1
                optimizer.zero_grad(set_to_none=True)
                scheduler.step()
                continue
            optimizer.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(params, 10.0)
            scaler.step(optimizer)
            scaler.update()
            scheduler.step()
            running += float(loss)
            n_ok += 1
            if it % 50 == 0:
                print(f"  epoch {epoch + 1}/{args.epochs} it {it}/{len(loader)} loss {float(loss):.3f}"
                      f" lr {optimizer.param_groups[0]['lr']:.5f} {(time.time() - t0) / (it + 1):.2f}s/it", flush=True)

        preds, gts = predict_all(model, dev_items, device, args.bs, args.workers)
        dev_metrics = map50(preds, gts, classes)
        row = {"epoch": epoch + 1, "train_loss": round(running / max(1, n_ok), 4), "skipped_nonfinite": n_skip,
               "dev_map50": dev_metrics["map50"], "seconds": round(time.time() - t0, 1)}
        history.append(row)
        score = dev_metrics["map50"] if dev_metrics["map50"] is not None else -1.0
        if score > best_map or not (out / "best.pt").is_file():
            best_map = max(score, best_map)
            _save(checkpoint(epoch), out / "best.pt")
        _save(checkpoint(epoch) | {"optimizer": optimizer.state_dict(), "scheduler": scheduler.state_dict()},
              out / "last.pt")
        _dump(history, out / "metrics.json")
        done = epoch + 1 - start_epoch
        eta = (time.time() - t_start) / done * (args.epochs - epoch - 1) / 60
        print(f"[epoch {epoch + 1}/{args.epochs}] {row} best_dev_map50={best_map:.4f} eta~{eta:.0f} min", flush=True)

    # ---- final: dev picks the threshold, the official val file is the held-out test (used once)
    if not (out / "best.pt").is_file():
        raise SystemExit("no best.pt was written (dev mAP never defined): check the data")
    best = torch.load(out / "best.pt", map_location="cpu", weights_only=False)
    load_state_lenient(model, best["model"])
    dev_preds, dev_gts = predict_all(model, dev_items, device, args.bs, args.workers)
    threshold, grid_table = choose_threshold(dev_preds, dev_gts)
    test_preds, test_gts = predict_all(model, test_items, device, args.bs, args.workers)
    test_map = map50(test_preds, test_gts, classes)
    pos = sum(1 for g in test_gts if g["boxes"])
    report = {
        "protocol": "train on TRAIN-json minus dev; best epoch and score threshold chosen on dev; "
                    "official VAL json used once as held-out test",
        "model": "torchvision fasterrcnn_resnet50_fpn_v2 (COCO-pretrained)" if not args.no_pretrained
        else "torchvision fasterrcnn_resnet50_fpn_v2 (RANDOM INIT - smoke test only)",
        "label_key": label_key, "classes": classes, "ignored_labels": sorted(ignore),
        "images": {"train": len(train_items), "dev": len(dev_items), "test": len(test_items)},
        "hyperparameters": {k: getattr(args, k) for k in ("epochs", "bs", "lr", "weight_decay", "min_size",
                                                           "max_size", "color_jitter", "seed", "dev_frac", "limit")},
        "epochs_trained": len(history), "best_dev_map50": round(best_map, 4),
        "score_threshold_chosen_on_dev": threshold,
        "test": {"box_map50": test_map["map50"], "ap50_per_class": test_map["ap50_per_class"],
                 "box_at_threshold": box_prf(test_preds, test_gts, threshold),
                 "image_level_at_threshold": image_level(test_preds, test_gts, threshold),
                 "baseline_always_predict_damage": {
                     "precision": round(pos / len(test_gts), 4) if test_gts else None, "recall": 1.0}},
        "dev_threshold_table": grid_table,
        "limits": ["single public dataset", "boxes only (no masks, no part names, no severity, no cost)",
                   "cannot say WHICH vehicle part is damaged", "no check for a photo reused across claims",
                   "dev-chosen epoch and threshold, but test images come from the same dataset distribution"],
    }
    _dump(report, out / "eval-vision.json")
    _dump({"classes": classes, "score_threshold": threshold, "label_key": label_key}, out / "classes.json")
    print(json.dumps({k: report[k] for k in ("best_dev_map50", "score_threshold_chosen_on_dev")}, indent=2))
    print(json.dumps(report["test"]["image_level_at_threshold"], indent=2))
    print(f"[done] wrote {out}/best.pt, classes.json, metrics.json, eval-vision.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())