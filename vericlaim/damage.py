"""Small sliding-window damage-region detector learned on VehiDE.

Only the standard library and Pillow are used, so the model deploys anywhere.

Training::

    python -m vericlaim.damage MANIFEST.json MODEL.json

``MANIFEST.json`` is a JSON list of ``{"path": "/abs/photo.jpg",
"boxes": [[x1, y1, x2, y2], ...]}`` with boxes in pixels of the image as
stored (Pillow's orientation, no EXIF rotation applied). Relative paths are
resolved against the manifest's folder. An image may have no box.

Inference::

    detect_damage(image, model_path) -> [{"bbox": [x1, y1, x2, y2], "score": 0.87}, ...]

``bbox`` is xyxy in pixels of the given ``PIL.Image`` and ``score`` is the
logistic probability that the window contains damage. Inference only reads
pixels: it never looks at file names, annotations or metadata.

How it works
------------
* The image is downscaled so that its long side is at most ``max_side``.
* Windows of a few learned shapes (medians of the training boxes, grouped
  by size) slide over the image with a stride proportional to their size;
  the stride grows until there are at most ``max_windows`` windows.
* Each window gives 62 explainable features: colour means and spreads, HSV
  histograms, gradient magnitude, a 2x2-cell orientation histogram, fine
  texture and contrast with its surroundings.
* A class-balanced L2 logistic regression is trained on positive windows
  (boxes, jittered boxes, window shapes centred on boxes) and negative
  windows (random windows away from boxes), then retrained once with hard
  negatives mined on training images.
* The score threshold maximises detection F1 (greedy matching at
  ``match_iou``) on held-out images, after greedy NMS.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import functools
import json
import math
import os
from pathlib import Path
import random
import statistics
import sys
import time

from PIL import Image, ImageChops, ImageFilter, ImageStat


MODEL_TYPE = "vericlaim-damage-window-logreg"
MODEL_VERSION = 1

PATCH = 32
CONTEXT_PATCH = 16
MIN_WINDOW = 16
STRONG_EDGE = 20
RESAMPLE = getattr(Image, "Resampling", Image).BILINEAR
SOBEL_X = ImageFilter.Kernel((3, 3), [-1, 0, 1, -2, 0, 2, -1, 0, 1], scale=8, offset=128)
SOBEL_Y = ImageFilter.Kernel((3, 3), [-1, -2, -1, 0, 0, 0, 1, 2, 1], scale=8, offset=128)
BLUR = ImageFilter.GaussianBlur(1)

FEATURE_NAMES = (
    ["mean_r", "mean_g", "mean_b", "std_r", "std_g", "std_b", "gray_mean", "gray_std"]
    + [f"hue_{i}" for i in range(8)]
    + [f"sat_{i}" for i in range(4)]
    + [f"val_{i}" for i in range(4)]
    + ["grad_mean", "grad_std", "strong_edge_ratio"]
    + [f"orient_c{c}_b{b}" for c in range(4) for b in range(8)]
    + ["texture", "context_gray_mean_diff", "context_gray_std_diff"]
)

DEFAULTS = {
    "max_side": 640,
    "stride_fraction": 0.5,
    "max_windows": 600,
    "nms_iou": 0.3,
    "match_iou": 0.3,
    "max_detections": 20,
    "n_shapes": 3,
    "epochs": 20,
    "learning_rate": 0.05,
    "l2": 1e-4,
    "val_fraction": 0.2,
    "jitter": 2,
    "neg_ratio": 3,
    "hard_per_image": 10,
    "max_mining_images": 200,
    "max_val_images": 100,
    "max_samples": 40000,
    "max_images": None,
    "seed": 0,
}

# Hard limits accepted when loading a model, so a JSON file cannot make
# inference arbitrarily expensive.
LIMITS = {
    "max_side": (32, 2048),
    "max_windows": (16, 5000),
    "max_detections": (1, 500),
}


# --- Inference ---------------------------------------------------------------

def detect_damage(image: Image.Image, model_path: Path) -> list[dict]:
    """Return damage regions found in ``image``, best score first."""
    model = _load_model(Path(model_path))
    width, height = image.size
    rgb, sx, sy = _prepare(image, model["max_side"])
    candidates = [(s, box) for s, box in _scan(rgb, model) if s >= model["threshold"]]
    kept = _nms(candidates, model["nms_iou"], model["max_detections"])

    results = []
    for score, (x1, y1, x2, y2) in kept:
        bbox = [
            _clamp(round(x1 / sx), 0, width),
            _clamp(round(y1 / sy), 0, height),
            _clamp(round(x2 / sx), 0, width),
            _clamp(round(y2 / sy), 0, height),
        ]
        if bbox[2] > bbox[0] and bbox[3] > bbox[1]:
            results.append({"bbox": bbox, "score": round(score, 4)})
    return results


def _load_model(path):
    path = path.resolve()
    stat = path.stat()
    return _load_cached(str(path), stat.st_mtime_ns, stat.st_size)


@functools.lru_cache(maxsize=4)
def _load_cached(path, _mtime_ns, _size):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("type") != MODEL_TYPE:
        raise ValueError(f"{path}: not a {MODEL_TYPE} model.")
    if data.get("version") != MODEL_VERSION:
        raise ValueError(f"{path}: unsupported model version {data.get('version')!r}.")
    if data.get("feature_names") != FEATURE_NAMES:
        raise ValueError(f"{path}: feature set differs from this code.")

    d = len(FEATURE_NAMES)
    for key in ("weights", "feature_mean", "feature_std"):
        values = data.get(key)
        if not isinstance(values, list) or len(values) != d or not all(_finite(v) for v in values):
            raise ValueError(f"{path}: invalid {key}.")
    if any(v <= 0 for v in data["feature_std"]):
        raise ValueError(f"{path}: feature_std must be positive.")
    for key in ("bias", "threshold", "nms_iou", "stride_fraction"):
        if not _finite(data.get(key)):
            raise ValueError(f"{path}: invalid {key}.")
    if not 0 <= data["threshold"] <= 1 or not 0 < data["nms_iou"] <= 1:
        raise ValueError(f"{path}: threshold and nms_iou must lie in [0, 1].")
    if not 0 < data["stride_fraction"] <= 1:
        raise ValueError(f"{path}: stride_fraction must lie in ]0, 1].")
    for key, (low, high) in LIMITS.items():
        value = data.get(key)
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{path}: {key} must be an integer in [{low}, {high}].")
    shapes = data.get("window_shapes")
    if (
        not isinstance(shapes, list) or not 1 <= len(shapes) <= 8
        or not all(
            isinstance(s, list) and len(s) == 2 and all(_finite(v) and 0 < v <= 1 for v in s)
            for s in shapes
        )
    ):
        raise ValueError(f"{path}: invalid window_shapes.")
    return _runtime(data)


def _runtime(params):
    """Fold standardisation into the weights for fast scoring."""
    weights = [w / s for w, s in zip(params["weights"], params["feature_std"])]
    bias = params["bias"] - sum(w * m for w, m in zip(weights, params["feature_mean"]))
    return {
        "weights": weights,
        "bias": bias,
        "threshold": params.get("threshold", 0.5),
        "window_shapes": [tuple(s) for s in params["window_shapes"]],
        "max_side": params["max_side"],
        "stride_fraction": params["stride_fraction"],
        "max_windows": params["max_windows"],
        "nms_iou": params["nms_iou"],
        "max_detections": params["max_detections"],
    }


def _scan(rgb, model):
    for box, feats in _window_features(rgb, model):
        yield _score(model, feats), box


def _window_features(rgb, model):
    width, height = rgb.size
    for box in _windows(width, height, model):
        yield box, _features(rgb, box)


def _score(model, feats):
    return _sigmoid(model["bias"] + sum(w * f for w, f in zip(model["weights"], feats)))


# --- Image preparation and windows -------------------------------------------

def _prepare(image, max_side):
    """Downscale to ``max_side`` and return (rgb, x_scale, y_scale)."""
    width, height = image.size
    if width < 1 or height < 1:
        raise ValueError("Empty image.")
    img = image if image.mode in ("RGB", "RGBA", "L", "LA") else image.convert("RGB")
    scale = min(1.0, max_side / max(width, height))
    if scale < 1.0:
        size = (max(1, round(width * scale)), max(1, round(height * scale)))
        img = img.resize(size, RESAMPLE, reducing_gap=2.0)
    rgb = img.convert("RGB")
    return rgb, rgb.size[0] / width, rgb.size[1] / height


def _window_sizes(width, height, shapes):
    long_side = max(width, height)
    return sorted({
        (
            min(width, max(MIN_WINDOW, round(fw * long_side))),
            min(height, max(MIN_WINDOW, round(fh * long_side))),
        )
        for fw, fh in shapes
    })


def _positions(total, size, step):
    if size >= total:
        return [0]
    positions = list(range(0, total - size + 1, step))
    if positions[-1] != total - size:
        positions.append(total - size)
    return positions


def _windows(width, height, model):
    sizes = _window_sizes(width, height, model["window_shapes"])
    stride, limit = model["stride_fraction"], model["max_windows"]
    factor = 1.0
    while True:
        grids, total = [], 0
        for ww, hh in sizes:
            xs = _positions(width, ww, max(2, round(ww * stride * factor)))
            ys = _positions(height, hh, max(2, round(hh * stride * factor)))
            grids.append((ww, hh, xs, ys))
            total += len(xs) * len(ys)
        if total <= limit or factor > 1e4:
            break
        factor *= 1.25
    boxes = [(x, y, x + ww, y + hh) for ww, hh, xs, ys in grids for y in ys for x in xs]
    return boxes[:limit]


# --- Features ----------------------------------------------------------------

def _features(rgb, box):
    x1, y1, x2, y2 = box
    patch = rgb.resize((PATCH, PATCH), RESAMPLE, box=box)
    stat = ImageStat.Stat(patch)
    feats = [m / 255 for m in stat.mean] + [s / 128 for s in stat.stddev]

    gray = patch.convert("L")
    gstat = ImageStat.Stat(gray)
    gray_mean, gray_std = gstat.mean[0], gstat.stddev[0]
    feats += [gray_mean / 255, gray_std / 128]

    hist = patch.convert("HSV").histogram()
    pixels = PATCH * PATCH
    feats += _bins(hist[0:256], 8, pixels) + _bins(hist[256:512], 4, pixels) + _bins(hist[512:768], 4, pixels)

    gx = gray.filter(SOBEL_X).tobytes()
    gy = gray.filter(SOBEL_Y).tobytes()
    cells = [0.0] * 32
    total = total_sq = 0.0
    strong = count = 0
    half = PATCH // 2
    for yy in range(1, PATCH - 1):  # border pixels are not filtered by Pillow
        row = yy * PATCH
        cell_row = 2 if yy >= half else 0
        for xx in range(1, PATCH - 1):
            dx = gx[row + xx] - 128
            dy = gy[row + xx] - 128
            magnitude = math.hypot(dx, dy)
            count += 1
            total += magnitude
            total_sq += magnitude * magnitude
            if magnitude >= STRONG_EDGE:
                strong += 1
            if magnitude:
                angle = math.atan2(dy, dx) % math.pi
                bin_index = min(7, int(angle * 8 / math.pi))
                cells[(cell_row + (xx >= half)) * 8 + bin_index] += magnitude
    grad_mean = total / count
    grad_std = math.sqrt(max(0.0, total_sq / count - grad_mean * grad_mean))
    feats += [grad_mean / 128, grad_std / 128, strong / count]
    for c in range(4):
        cell = cells[c * 8:(c + 1) * 8]
        norm = math.sqrt(sum(v * v for v in cell)) or 1.0
        feats += [v / norm for v in cell]

    texture = ImageStat.Stat(ImageChops.difference(gray, gray.filter(BLUR))).mean[0]
    feats.append(texture / 64)

    width, height = rgb.size
    bw, bh = x2 - x1, y2 - y1
    context = (max(0, x1 - bw / 2), max(0, y1 - bh / 2), min(width, x2 + bw / 2), min(height, y2 + bh / 2))
    cstat = ImageStat.Stat(rgb.resize((CONTEXT_PATCH, CONTEXT_PATCH), RESAMPLE, box=context).convert("L"))
    feats += [(gray_mean - cstat.mean[0]) / 255, (gray_std - cstat.stddev[0]) / 128]
    return feats


def _bins(histogram, k, pixels):
    step = len(histogram) // k
    return [sum(histogram[i * step:(i + 1) * step]) / pixels for i in range(k)]


# --- Geometry ----------------------------------------------------------------

def _iou(a, b):
    ix = min(a[2], b[2]) - max(a[0], b[0])
    iy = min(a[3], b[3]) - max(a[1], b[1])
    if ix <= 0 or iy <= 0:
        return 0.0
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def _nms(detections, iou_threshold, limit=None):
    """Greedy NMS on (score, box) pairs; result is sorted by score."""
    kept = []
    for score, box in sorted(detections, key=lambda d: d[0], reverse=True):
        if all(_iou(box, other) < iou_threshold for _, other in kept):
            kept.append((score, box))
            if limit and len(kept) >= limit:
                break
    return kept


def _clip(box, width, height, min_size=1.0):
    x1, y1, x2, y2 = box
    x1, x2 = max(0.0, min(x1, width)), max(0.0, min(x2, width))
    y1, y2 = max(0.0, min(y1, height)), max(0.0, min(y2, height))
    if x2 - x1 < min_size or y2 - y1 < min_size:
        return None
    return (x1, y1, x2, y2)


def _jitter(box, rng, width, height):
    x1, y1, x2, y2 = box
    w, h = x2 - x1, y2 - y1
    cx = (x1 + x2) / 2 + rng.uniform(-0.15, 0.15) * w
    cy = (y1 + y2) / 2 + rng.uniform(-0.15, 0.15) * h
    w *= rng.uniform(0.85, 1.2)
    h *= rng.uniform(0.85, 1.2)
    return _clip((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2), width, height, 2.0)


def _centered(box, ww, hh, width, height):
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    x1 = min(max(0.0, cx - ww / 2), width - ww)
    y1 = min(max(0.0, cy - hh / 2), height - hh)
    return (x1, y1, x1 + ww, y1 + hh)


# --- Training ----------------------------------------------------------------

def train(manifest_path: Path, model_path: Path, **options) -> dict:
    """Learn a model from the manifest, save it as JSON and return a summary."""
    started = time.monotonic()
    cfg = dict(DEFAULTS)
    cfg.update({k: v for k, v in options.items() if v is not None})
    for key, (low, high) in LIMITS.items():
        if type(cfg[key]) is not int or not low <= cfg[key] <= high:
            raise ValueError(f"{key} must be an integer in [{low}, {high}].")
    for key in ("nms_iou", "match_iou", "stride_fraction"):
        if not 0 < cfg[key] <= 1:
            raise ValueError(f"{key} must lie in ]0, 1].")
    if not 0 <= cfg["val_fraction"] < 1 or cfg["epochs"] < 1 or cfg["max_samples"] < 10:
        raise ValueError("Invalid val_fraction, epochs or max_samples.")
    rng = random.Random(cfg["seed"])

    entries = _read_manifest(Path(manifest_path))
    rng.shuffle(entries)
    if cfg["max_images"]:
        entries = entries[:cfg["max_images"]]
    n_val = round(len(entries) * cfg["val_fraction"]) if len(entries) >= 5 else 0
    val_set, train_set = entries[:n_val], entries[n_val:]

    shapes = _learn_shapes(train_set, cfg)
    params = {key: cfg[key] for key in ("max_side", "stride_fraction", "max_windows", "nms_iou", "max_detections")}
    params["window_shapes"] = shapes

    # 1. Positive and random negative windows.
    X, y, skipped = [], [], 0
    for number, entry in enumerate(train_set, start=1):
        sample = _load(entry, cfg["max_side"])
        if sample is None:
            skipped += 1
            continue
        rgb, boxes = sample
        positives, negatives = _sample_windows(rgb, boxes, shapes, cfg, rng)
        for box in positives:
            X.append(_features(rgb, box))
            y.append(1)
        for box in negatives:
            X.append(_features(rgb, box))
            y.append(0)
        _progress("sampling", number, len(train_set))
    positives_count = sum(y)
    if positives_count == 0 or positives_count == len(y):
        raise ValueError("Training needs both positive and negative windows.")

    mean, std, weights, bias = _fit_all(X, y, cfg, rng)

    # 2. Hard negatives: high-scoring windows far from every box.
    model = _runtime({**params, "weights": weights, "bias": bias, "feature_mean": mean, "feature_std": std})
    hard = 0
    mining_set = train_set[:cfg["max_mining_images"]]
    for number, entry in enumerate(mining_set, start=1):
        sample = _load(entry, cfg["max_side"])
        if sample is None:
            continue
        rgb, boxes = sample
        candidates = [
            (_score(model, feats), feats)
            for box, feats in _window_features(rgb, model)
            if all(_iou(box, gt) < 0.1 for gt in boxes)
        ]
        candidates.sort(key=lambda c: c[0], reverse=True)
        for score, feats in candidates[:cfg["hard_per_image"]]:
            if score >= 0.5:
                X.append(feats)
                y.append(0)
                hard += 1
        _progress("hard negatives", number, len(mining_set))
    if hard:
        mean, std, weights, bias = _fit_all(X, y, cfg, rng)
        model = _runtime({**params, "weights": weights, "bias": bias, "feature_mean": mean, "feature_std": std})

    # 3. Threshold that maximises detection F1 on held-out images.
    eval_set, source = (val_set, "validation") if val_set else (train_set, "training")
    records = []
    for number, entry in enumerate(eval_set[:cfg["max_val_images"]], start=1):
        sample = _load(entry, cfg["max_side"])
        if sample is None:
            continue
        rgb, boxes = sample
        candidates = [(s, box) for s, box in _scan(rgb, model) if s >= 0.01]
        records.append((_nms(candidates, cfg["nms_iou"]), boxes))
        _progress("threshold", number, min(len(eval_set), cfg["max_val_images"]))
    threshold, metrics = _choose_threshold(records, cfg["match_iou"], cfg["max_detections"])

    document = {
        "type": MODEL_TYPE,
        "version": MODEL_VERSION,
        "feature_names": FEATURE_NAMES,
        "feature_mean": _rounded(mean),
        "feature_std": _rounded(std),
        "weights": _rounded(weights),
        "bias": round(bias, 6),
        "threshold": round(threshold, 6),
        **{k: v for k, v in params.items() if k != "window_shapes"},
        "window_shapes": [_rounded(s) for s in shapes],
        "match_iou": cfg["match_iou"],
        "patch_size": PATCH,
        "training": {
            "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "images_train": len(train_set),
            "images_eval": len(records),
            "images_skipped": skipped,
            "positive_windows": positives_count,
            "negative_windows": len(y) - positives_count,
            "hard_negatives": hard,
            "threshold_source": source,
            "threshold_metrics": metrics,
            "seed": cfg["seed"],
            "epochs": cfg["epochs"],
            "seconds": round(time.monotonic() - started, 1),
        },
    }
    model_path = Path(model_path)
    temporary = model_path.with_name(model_path.name + ".tmp")
    temporary.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, model_path)
    return document["training"] | {"threshold": document["threshold"], "window_shapes": document["window_shapes"]}


def _read_manifest(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, list) or not data:
        raise ValueError("The manifest must be a non-empty JSON list.")
    entries = []
    for index, item in enumerate(data):
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            raise ValueError(f"Manifest entry {index}: 'path' must be a string.")
        boxes = item.get("boxes")
        if not isinstance(boxes, list):
            raise ValueError(f"Manifest entry {index}: 'boxes' must be a list.")
        clean = []
        for box in boxes:
            if (
                not isinstance(box, (list, tuple)) or len(box) != 4
                or not all(_finite(v) for v in box)
                or box[2] <= box[0] or box[3] <= box[1]
            ):
                raise ValueError(f"Manifest entry {index}: invalid box {box!r}.")
            clean.append(tuple(float(v) for v in box))
        image_path = Path(item["path"])
        if not image_path.is_absolute():
            image_path = path.parent / image_path
        entries.append((image_path, clean))
    return entries


def _learn_shapes(entries, cfg):
    relative = []
    for image_path, boxes in entries:
        try:
            with Image.open(image_path) as im:
                long_side = max(im.size)
        except (OSError, ValueError, Image.DecompressionBombError):
            continue
        for x1, y1, x2, y2 in boxes:
            relative.append((min(1.0, (x2 - x1) / long_side), min(1.0, (y2 - y1) / long_side)))
    if not relative:
        raise ValueError("No readable training image has a damage box.")
    relative.sort(key=lambda s: s[0] * s[1])
    groups = max(1, min(cfg["n_shapes"], 8, len(relative)))
    floor = MIN_WINDOW / cfg["max_side"]
    shapes = set()
    for g in range(groups):
        chunk = relative[g * len(relative) // groups:(g + 1) * len(relative) // groups]
        shapes.add((
            round(max(floor, statistics.median(w for w, _ in chunk)), 4),
            round(max(floor, statistics.median(h for _, h in chunk)), 4),
        ))
    return sorted(shapes)


def _load(entry, max_side):
    image_path, boxes = entry
    try:
        with Image.open(image_path) as im:
            rgb, sx, sy = _prepare(im, max_side)
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
    width, height = rgb.size
    scaled = [_clip((x1 * sx, y1 * sy, x2 * sx, y2 * sy), width, height) for x1, y1, x2, y2 in boxes]
    return rgb, [box for box in scaled if box]


def _sample_windows(rgb, boxes, shapes, cfg, rng):
    width, height = rgb.size
    sizes = _window_sizes(width, height, shapes)
    positives = []
    for box in boxes:
        if min(box[2] - box[0], box[3] - box[1]) < 4:
            continue
        positives.append(box)
        for _ in range(cfg["jitter"]):
            jittered = _jitter(box, rng, width, height)
            if jittered and _iou(jittered, box) >= 0.5:
                positives.append(jittered)
        for ww, hh in sizes:
            window = _centered(box, ww, hh, width, height)
            if _iou(window, box) >= 0.4:
                positives.append(window)

    wanted = max(4, cfg["neg_ratio"] * len(positives))
    negatives = []
    for _ in range(wanted * 10):
        if len(negatives) >= wanted:
            break
        ww, hh = rng.choice(sizes)
        x = rng.uniform(0, width - ww)
        y = rng.uniform(0, height - hh)
        window = (x, y, x + ww, y + hh)
        if all(_iou(window, gt) < 0.1 for gt in boxes):
            negatives.append(window)
    return positives, negatives


def _fit_all(X, y, cfg, rng):
    X, y = _cap(X, y, cfg["max_samples"], rng)
    d = len(X[0])
    n = len(X)
    mean = [sum(row[j] for row in X) / n for j in range(d)]
    std = []
    for j in range(d):
        variance = sum((row[j] - mean[j]) ** 2 for row in X) / n
        std.append(math.sqrt(variance) if variance > 1e-12 else 1.0)
    Z = [[(v - m) / s for v, m, s in zip(row, mean, std)] for row in X]
    weights, bias = _fit_logistic(Z, y, cfg, rng)
    return mean, std, weights, bias


def _cap(X, y, limit, rng):
    if len(X) <= limit:
        return X, y
    pos = [i for i, t in enumerate(y) if t == 1]
    neg = [i for i, t in enumerate(y) if t == 0]
    rng.shuffle(pos)
    rng.shuffle(neg)
    pos = pos[:limit // 3] if len(pos) > limit // 3 else pos
    keep = pos + neg[:limit - len(pos)]
    return [X[i] for i in keep], [y[i] for i in keep]


def _fit_logistic(Z, y, cfg, rng):
    """Class-balanced logistic regression with L2, plain SGD."""
    n = len(Z)
    positives = sum(y)
    class_weight = {1: n / (2 * positives), 0: n / (2 * (n - positives))}
    weights = [0.0] * len(Z[0])
    bias = 0.0
    order = list(range(n))
    for epoch in range(cfg["epochs"]):
        rng.shuffle(order)
        lr = cfg["learning_rate"] / (1 + 0.5 * epoch)
        decay = 1 - lr * cfg["l2"]
        for i in order:
            row, target = Z[i], y[i]
            z = bias + sum(w * v for w, v in zip(weights, row))
            gradient = (_sigmoid(z) - target) * class_weight[target]
            step = lr * gradient
            weights = [w * decay - step * v for w, v in zip(weights, row)]
            bias -= step
    return weights, bias


def _choose_threshold(records, match_iou, max_detections):
    """Pick the score threshold with the best detection F1.

    Greedy NMS commutes with a score threshold, so NMS runs once per image
    and each threshold only keeps a prefix of the kept detections.
    """
    gt_total = sum(len(boxes) for _, boxes in records)
    scores = sorted({s for kept, _ in records for s, _ in kept})
    empty = {"precision": 0.0, "recall": 0.0, "f1": 0.0, "true_positives": 0,
             "false_positives": 0, "false_negatives": gt_total, "match_iou": match_iou}
    if not scores or gt_total == 0:
        return 0.5, empty | {"note": "no detection or no ground-truth box to calibrate on"}
    if len(scores) > 200:
        scores = [scores[round(i * (len(scores) - 1) / 199)] for i in range(200)]

    best = None
    for threshold in scores:
        tp = fp = 0
        for kept, gts in records:
            used = set()
            for score, box in kept[:max_detections]:
                if score < threshold:
                    break
                match = max(
                    ((i, _iou(box, gt)) for i, gt in enumerate(gts) if i not in used),
                    key=lambda m: m[1], default=(None, 0.0),
                )
                if match[1] >= match_iou:
                    used.add(match[0])
                    tp += 1
                else:
                    fp += 1
        fn = gt_total - tp
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / gt_total
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        key = (f1, threshold)
        if best is None or key > best[0]:
            best = (key, threshold, {
                "precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4),
                "true_positives": tp, "false_positives": fp, "false_negatives": fn,
                "match_iou": match_iou,
            })
    return best[1], best[2]


# --- Small helpers -----------------------------------------------------------

def _sigmoid(z):
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _clamp(value, low, high):
    return max(low, min(high, value))


def _rounded(values):
    return [round(v, 6) for v in values]


def _progress(stage, done, total):
    if done == total or done % 50 == 0:
        print(f"[{stage}] {done}/{total}", file=sys.stderr, flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m vericlaim.damage",
        description="Learn the VehiDE window damage detector and save it as JSON.",
    )
    parser.add_argument("manifest", type=Path, help="JSON list of {path, boxes:[[x1,y1,x2,y2],...]}")
    parser.add_argument("model", type=Path, help="output model JSON")
    for key in ("max_side", "max_windows", "epochs", "max_images", "max_samples", "seed"):
        parser.add_argument(f"--{key.replace('_', '-')}", type=int, dest=key)
    for key in ("val_fraction", "learning_rate", "l2", "nms_iou", "match_iou"):
        parser.add_argument(f"--{key.replace('_', '-')}", type=float, dest=key)
    args = vars(parser.parse_args(argv))
    manifest, model = args.pop("manifest"), args.pop("model")
    try:
        summary = train(manifest, model, **args)
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
