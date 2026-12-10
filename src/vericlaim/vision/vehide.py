"""VehiDE dataset integration, image quality gate, and CPU-friendly damage classification."""

from __future__ import annotations

import json
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from PIL import Image, ImageOps
from scipy import ndimage
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
)

VEHIDE_LABELS_EN: dict[str, str] = {
    "tray_son": "paint_scratch",
    "mop_lom": "dent",
    "rach": "tear_crack",
    "be_den": "broken_lamp",
    "thung": "puncture",
    "vo_kinh": "shattered_glass",
    "mat_bo_phan": "missing_part",
}

CLASS_SEVERITY: dict[str, str] = {
    "paint_scratch": "minor",
    "dent": "moderate",
    "tear_crack": "moderate",
    "broken_lamp": "moderate",
    "puncture": "severe",
    "shattered_glass": "severe",
    "missing_part": "severe",
}


@dataclass
class ImageQualityReport:
    ok: bool
    width: int
    height: int
    laplacian_var: float
    brightness_mean: float
    contrast_std: float
    quality_score: float
    issues: list[str]


@dataclass
class VehiDEPrediction:
    damage_type: str
    vehide_raw_class: str
    severity: str
    confidence: float
    top_probabilities: dict[str, float]
    model_backed: bool


def resolve_vehide_paths(vehide_dir: Path) -> dict[str, Path | None]:
    """Locate VehiDE train/val annotation JSONs and image directories without altering original files."""
    train_annos = vehide_dir / "0Train_via_annos.json"
    val_annos = vehide_dir / "0Val_via_annos.json"

    train_img_dir: Path | None = None
    for candidate in (vehide_dir / "image" / "image", vehide_dir / "image"):
        if candidate.is_dir() and any(candidate.glob("*.jpg")):
            train_img_dir = candidate
            break

    val_img_dir: Path | None = None
    for candidate in (vehide_dir / "validation" / "validation", vehide_dir / "validation"):
        if candidate.is_dir() and any(candidate.glob("*.jpg")):
            val_img_dir = candidate
            break

    return {
        "train_annos": train_annos if train_annos.is_file() else None,
        "val_annos": val_annos if val_annos.is_file() else None,
        "train_img_dir": train_img_dir,
        "val_img_dir": val_img_dir,
    }


def assess_image_quality(image: Image.Image) -> ImageQualityReport:
    """Check resolution, sharpness (Laplacian variance), brightness, and contrast."""
    rgb = ImageOps.exif_transpose(image).convert("RGB")
    width, height = rgb.size
    issues: list[str] = []

    if width < 64 or height < 64:
        issues.append(f"Image resolution too low ({width}x{height}; minimum 64x64).")

    resized = rgb.resize((256, 256), Image.Resampling.BILINEAR)
    gray = np.asarray(resized.convert("L"), dtype=np.float32)

    brightness_mean = float(gray.mean())
    contrast_std = float(gray.std())
    lap = ndimage.laplace(gray)
    laplacian_var = float(lap.var())

    if contrast_std < 8.0:
        issues.append(f"Image appears nearly uniform/blank (contrast std={contrast_std:.2f}).")
    if brightness_mean < 12.0:
        issues.append(f"Image severely underexposed (mean brightness={brightness_mean:.1f}).")
    elif brightness_mean > 246.0:
        issues.append(f"Image severely overexposed (mean brightness={brightness_mean:.1f}).")
    if laplacian_var < 12.0:
        issues.append(f"Image severely blurred or low detail (laplacian var={laplacian_var:.2f}).")

    sharpness_norm = min(1.0, laplacian_var / 180.0)
    contrast_norm = min(1.0, contrast_std / 45.0)
    res_norm = 1.0 if (width >= 200 and height >= 200) else 0.5
    quality_score = round(float(0.5 * sharpness_norm + 0.3 * contrast_norm + 0.2 * res_norm), 4)

    return ImageQualityReport(
        ok=len(issues) == 0,
        width=width,
        height=height,
        laplacian_var=round(laplacian_var, 3),
        brightness_mean=round(brightness_mean, 3),
        contrast_std=round(contrast_std, 3),
        quality_score=quality_score,
        issues=issues,
    )


def _rgb_to_hsv_stats(arr: np.ndarray) -> np.ndarray:
    """Compute vectorized RGB + HSV histograms and summary moments on normalized float [0,1] image."""
    feats: list[np.ndarray] = []
    # RGB histograms (8 bins per channel = 24)
    for ch in range(3):
        hist, _ = np.histogram(arr[:, :, ch], bins=8, range=(0.0, 1.0), density=True)
        feats.append(hist.astype(np.float32) / 8.0)

    # HSV conversion
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    cmax = np.max(arr, axis=2)
    cmin = np.min(arr, axis=2)
    delta = cmax - cmin

    hue = np.zeros_like(cmax)
    mask = delta > 1e-5
    r_m = mask & (cmax == r)
    g_m = mask & (cmax == g)
    b_m = mask & (cmax == b)
    hue[r_m] = ((g[r_m] - b[r_m]) / delta[r_m]) % 6.0
    hue[g_m] = ((b[g_m] - r[g_m]) / delta[g_m]) + 2.0
    hue[b_m] = ((r[b_m] - g[b_m]) / delta[b_m]) + 4.0
    hue = hue / 6.0

    sat = np.where(cmax > 1e-5, delta / (cmax + 1e-5), 0.0)
    val = cmax

    for plane in (hue, sat, val):
        hist, _ = np.histogram(plane, bins=8, range=(0.0, 1.0), density=True)
        feats.append(hist.astype(np.float32) / 8.0)

    # Global RGB + HSV mean/std (12)
    for plane in (r, g, b, hue, sat, val):
        feats.append(np.array([plane.mean(), plane.std()], dtype=np.float32))

    return np.concatenate(feats)


def extract_image_features(image: Image.Image, target_size: int = 96) -> np.ndarray:
    """Extract a 108-dim deterministic visual descriptor (color, texture, Sobel HOG, 3x3 spatial grid)."""
    rgb = ImageOps.exif_transpose(image).convert("RGB")
    w, h = rgb.size
    aspect_ratio = float(w / max(1, h))
    resized = rgb.resize((target_size, target_size), Image.Resampling.BILINEAR)
    arr = np.asarray(resized, dtype=np.float32) / 255.0

    color_feats = _rgb_to_hsv_stats(arr)  # 24 + 24 + 12 = 60 dims

    gray = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    gx = ndimage.sobel(gray, axis=1)
    gy = ndimage.sobel(gray, axis=0)
    mag = np.hypot(gx, gy)
    ori = (np.arctan2(gy, gx) + np.pi) / (2.0 * np.pi)  # [0, 1]
    lap = ndimage.laplace(gray)

    # 8-bin gradient orientation histogram weighted by magnitude (8 dims)
    hog_hist, _ = np.histogram(ori, bins=8, range=(0.0, 1.0), weights=mag)
    hog_sum = float(hog_hist.sum()) + 1e-6
    hog_hist = (hog_hist / hog_sum).astype(np.float32)

    # Edge & texture summary (8 dims)
    dark_ratio = float((gray < 0.18).mean())
    bright_ratio = float((gray > 0.85).mean())
    edge_density = float((mag > np.percentile(mag, 75)).mean())
    texture_stats = np.array(
        [
            float(mag.mean()),
            float(mag.std()),
            float(np.percentile(mag, 90)),
            float(lap.var()),
            dark_ratio,
            bright_ratio,
            edge_density,
            min(aspect_ratio, 4.0) / 4.0,
        ],
        dtype=np.float32,
    )

    # 3x3 spatial grid statistics (mean gray, mean edge mag, std gray => 9 * 3 = 27 dims)
    grid_feats: list[float] = []
    step = target_size // 3
    for gy_i in range(3):
        for gx_i in range(3):
            patch_g = gray[gy_i * step : (gy_i + 1) * step, gx_i * step : (gx_i + 1) * step]
            patch_m = mag[gy_i * step : (gy_i + 1) * step, gx_i * step : (gx_i + 1) * step]
            grid_feats.extend([float(patch_g.mean()), float(patch_g.std()), float(patch_m.mean())])

    # Center vs border edge ratio + area proxy (5 dims)
    c0, c1 = target_size // 4, (3 * target_size) // 4
    center_mag = float(mag[c0:c1, c0:c1].mean())
    border_mag = float(mag.mean()) + 1e-6
    extra = np.array(
        [
            center_mag / border_mag,
            float(gray[c0:c1, c0:c1].std()),
            float(np.log1p(w * h) / 16.0),
            float(arr[:, :, 0].mean() - arr[:, :, 2].mean()),
            float(arr[:, :, 1].mean() - 0.5 * (arr[:, :, 0].mean() + arr[:, :, 2].mean())),
        ],
        dtype=np.float32,
    )

    return np.concatenate([color_feats, hog_hist, texture_stats, np.array(grid_feats, dtype=np.float32), extra])


def _region_crop(img: Image.Image, region: dict[str, Any]) -> tuple[Image.Image, float]:
    xs = region.get("all_x") or []
    ys = region.get("all_y") or []
    w, h = img.size
    if not xs or not ys:
        return img, 1.0
    x0 = max(0, int(min(xs)) - 8)
    y0 = max(0, int(min(ys)) - 8)
    x1 = min(w, int(max(xs)) + 8)
    y1 = min(h, int(max(ys)) + 8)
    if x1 - x0 < 12 or y1 - y0 < 12:
        return img, 0.01
    area_ratio = ((x1 - x0) * (y1 - y0)) / float(max(1, w * h))
    return img.crop((x0, y0, x1, y1)), area_ratio


def _derive_image_severity(regions: list[dict[str, Any]], w: int, h: int) -> str:
    total_area_ratio = 0.0
    has_severe_class = False
    has_moderate_class = False
    for r in regions:
        raw_cls = r.get("class", "")
        en_cls = VEHIDE_LABELS_EN.get(raw_cls, "dent")
        sev = CLASS_SEVERITY.get(en_cls, "moderate")
        if sev == "severe":
            has_severe_class = True
        elif sev == "moderate":
            has_moderate_class = True
        xs = r.get("all_x") or []
        ys = r.get("all_y") or []
        if xs and ys:
            bbox_area = max(1, (max(xs) - min(xs)) * (max(ys) - min(ys)))
            total_area_ratio += bbox_area / float(max(1, w * h))

    if has_severe_class or total_area_ratio >= 0.18 or len(regions) >= 4:
        return "severe"
    if has_moderate_class or total_area_ratio >= 0.04 or len(regions) >= 2:
        return "moderate"
    return "minor"


def _sample_records(
    annos_path: Path, img_dir: Path, max_images: int, seed: int
) -> list[tuple[Path, dict[str, Any]]]:
    data = json.loads(annos_path.read_text(encoding="utf-8"))
    candidates: list[tuple[Path, dict[str, Any]]] = []
    for key, entry in data.items():
        name = entry.get("name") or key
        img_path = img_dir / name
        if img_path.is_file() and entry.get("regions"):
            candidates.append((img_path, entry))
    rng = np.random.default_rng(seed)
    if len(candidates) > max_images:
        idx = rng.choice(len(candidates), size=max_images, replace=False)
        candidates = [candidates[int(i)] for i in sorted(idx)]
    return candidates


def train_and_evaluate_vehide(
    vehide_dir: Path,
    model_out: Path,
    results_out: Path,
    max_train_images: int = 1600,
    max_val_images: int = 600,
    seed: int = 42,
) -> dict[str, Any]:
    """Train 7-class region classifier & 3-class severity classifier on VehiDE train, evaluate on val."""
    t0 = time.perf_counter()
    paths = resolve_vehide_paths(vehide_dir)
    if not all(paths.values()):
        raise FileNotFoundError(f"Incomplete VehiDE dataset in {vehide_dir}: {paths}")

    train_records = _sample_records(
        paths["train_annos"], paths["train_img_dir"], max_train_images, seed=seed  # type: ignore[arg-type]
    )
    val_records = _sample_records(
        paths["val_annos"], paths["val_img_dir"], max_val_images, seed=seed + 1  # type: ignore[arg-type]
    )

    def _build_xy(records: list[tuple[Path, dict[str, Any]]]):
        x_reg, y_reg = [], []
        x_img, y_sev = [], []
        class_counts: Counter[str] = Counter()
        for img_path, entry in records:
            try:
                with Image.open(img_path) as im:
                    rgb = im.convert("RGB")
                    w, h = rgb.size
                    whole_feat = extract_image_features(rgb)
                    regions = entry.get("regions", [])
                    sev = _derive_image_severity(regions, w, h)
                    x_img.append(whole_feat)
                    y_sev.append(sev)
                    for reg in regions:
                        raw_cls = reg.get("class")
                        if raw_cls not in VEHIDE_LABELS_EN:
                            continue
                        crop, area_ratio = _region_crop(rgb, reg)
                        crop_feat = extract_image_features(crop)
                        reg_feat = np.concatenate([crop_feat, np.array([area_ratio], dtype=np.float32)])
                        x_reg.append(reg_feat)
                        y_reg.append(raw_cls)
                        class_counts[raw_cls] += 1
            except OSError:
                continue
        return (
            np.vstack(x_reg),
            np.array(y_reg),
            np.vstack(x_img),
            np.array(y_sev),
            dict(class_counts),
        )

    x_tr_reg, y_tr_reg, x_tr_img, y_tr_sev, tr_counts = _build_xy(train_records)
    x_va_reg, y_va_reg, x_va_img, y_va_sev, va_counts = _build_xy(val_records)

    region_clf = HistGradientBoostingClassifier(
        max_iter=120,
        max_depth=6,
        learning_rate=0.08,
        l2_regularization=1.0,
        random_state=seed,
    )
    region_clf.fit(x_tr_reg, y_tr_reg)

    severity_clf = HistGradientBoostingClassifier(
        max_iter=100,
        max_depth=5,
        learning_rate=0.08,
        l2_regularization=1.0,
        random_state=seed,
    )
    severity_clf.fit(x_tr_img, y_tr_sev)

    # Evaluate on VehiDE validation split
    y_pred_reg = region_clf.predict(x_va_reg)
    y_proba_reg = region_clf.predict_proba(x_va_reg)
    classes_reg = list(region_clf.classes_)

    top1_acc = float(accuracy_score(y_va_reg, y_pred_reg))
    top2_hits = 0
    for idx, true_label in enumerate(y_va_reg):
        top2_indices = np.argsort(y_proba_reg[idx])[-2:]
        if true_label in [classes_reg[j] for j in top2_indices]:
            top2_hits += 1
    top2_acc = float(top2_hits / max(1, len(y_va_reg)))

    y_pred_sev = severity_clf.predict(x_va_img)
    sev_acc = float(accuracy_score(y_va_sev, y_pred_sev))
    sev_macro_f1 = float(f1_score(y_va_sev, y_pred_sev, average="macro"))

    report_dict = classification_report(y_va_reg, y_pred_reg, output_dict=True, zero_division=0)
    cm_reg = confusion_matrix(y_va_reg, y_pred_reg, labels=classes_reg).tolist()

    model_out.parent.mkdir(parents=True, exist_ok=True)
    bundle = {
        "region_clf": region_clf,
        "severity_clf": severity_clf,
        "classes": classes_reg,
        "labels_en": VEHIDE_LABELS_EN,
        "trained_at_images": len(train_records),
        "trained_at_regions": int(len(y_tr_reg)),
    }
    joblib.dump(bundle, model_out, compress=3)

    elapsed_s = round(time.perf_counter() - t0, 2)
    metrics = {
        "dataset": "VehiDE (Apache 2.0)",
        "train_images_sampled": len(train_records),
        "train_regions": int(len(y_tr_reg)),
        "val_images_sampled": len(val_records),
        "val_regions": int(len(y_va_reg)),
        "train_class_counts": tr_counts,
        "val_class_counts": va_counts,
        "region_top1_accuracy": round(top1_acc, 4),
        "region_top2_accuracy": round(top2_acc, 4),
        "region_macro_f1": round(float(f1_score(y_va_reg, y_pred_reg, average="macro")), 4),
        "region_weighted_f1": round(float(f1_score(y_va_reg, y_pred_reg, average="weighted")), 4),
        "region_classes": classes_reg,
        "region_classes_en": [VEHIDE_LABELS_EN[c] for c in classes_reg],
        "region_confusion_matrix": cm_reg,
        "region_classification_report": report_dict,
        "severity_accuracy": round(sev_acc, 4),
        "severity_macro_f1": round(sev_macro_f1, 4),
        "severity_classes": list(severity_clf.classes_),
        "model_size_bytes": model_out.stat().st_size,
        "training_wall_seconds": elapsed_s,
    }
    results_out.parent.mkdir(parents=True, exist_ok=True)
    results_out.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


_MODEL_CACHE: dict[Path, dict[str, Any]] = {}


def predict_raster_damage(image: Image.Image, model_path: Path | None = None) -> VehiDEPrediction:
    """Predict damage type and severity on a raster image using the trained VehiDE bundle (or heuristic fallback)."""
    if model_path is not None and model_path.is_file():
        bundle = _MODEL_CACHE.get(model_path)
        if bundle is None:
            bundle = joblib.load(model_path)
            _MODEL_CACHE[model_path] = bundle

        whole_feat = extract_image_features(image)
        reg_feat = np.concatenate([whole_feat, np.array([0.25], dtype=np.float32)]).reshape(1, -1)

        region_clf = bundle["region_clf"]
        severity_clf = bundle["severity_clf"]
        proba = region_clf.predict_proba(reg_feat)[0]
        classes = list(region_clf.classes_)
        best_idx = int(np.argmax(proba))
        raw_cls = classes[best_idx]
        en_cls = VEHIDE_LABELS_EN.get(raw_cls, raw_cls)
        conf = float(proba[best_idx])

        sev_proba = severity_clf.predict_proba(whole_feat.reshape(1, -1))[0]
        sev_classes = list(severity_clf.classes_)
        sev = str(sev_classes[int(np.argmax(sev_proba))])
        sev_conf = float(np.max(sev_proba))

        top_probs = {
            VEHIDE_LABELS_EN.get(c, c): round(float(p), 4)
            for c, p in sorted(zip(classes, proba), key=lambda x: x[1], reverse=True)[:3]
        }
        combined_conf = round(float(0.6 * max(conf, 0.55) + 0.4 * sev_conf), 4)
        return VehiDEPrediction(
            damage_type=en_cls,
            vehide_raw_class=raw_cls,
            severity=sev,
            confidence=min(0.95, combined_conf),
            top_probabilities=top_probs,
            model_backed=True,
        )

    # Deterministic visual fallback if model file is absent
    feat = extract_image_features(image)
    edge_mean = float(feat[68])
    sev = "severe" if edge_mean > 0.22 else ("moderate" if edge_mean > 0.12 else "minor")
    return VehiDEPrediction(
        damage_type="dent",
        vehide_raw_class="mop_lom",
        severity=sev,
        confidence=0.68,
        top_probabilities={"dent": 0.68},
        model_backed=False,
    )
