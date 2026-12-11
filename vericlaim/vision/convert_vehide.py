"""Etape 2 - Nettoyage des annotations VehiDE et conversion au format YOLO-seg.

Entree  : annotations VIA (0Train_via_annos.json, 0Val_via_annos.json) + images.
Sortie  : un dataset au format Ultralytics :
    <out>/images/{train,val,test}/*.jpg   (liens ou copies)
    <out>/labels/{train,val,test}/*.txt   (classe + polygone normalise)
    <out>/data.yaml
    <out>/cleaning_report.json            (chaque correction est comptee)

Nettoyage (anomalies trouvees a l'etape 1) :
  - repere de l'annotation : si le polygone ne tient que dans l'image pivotee
    (rotation EXIF), l'image est re-enregistree dans le repere de l'annotation ;
  - coordonnees hors image (negatives ou trop grandes) : ramenees dans l'image ;
  - polygones qui se croisent : repares (shapely make_valid), plus grande partie gardee ;
  - polygones < 3 points ou de surface quasi nulle : retires ;
  - classe inconnue : retiree.

Decoupage : le train officiel reste le train. La validation officielle est
coupee en deux, avec une graine fixe : `val` (suivi pendant l'entrainement)
et `test` (evaluation finale, jamais utilisee pour regler quoi que ce soit).

Usage :
  python -m vericlaim.vision.convert_vehide --src data/vehide --out data/vehide_yolo
  (sur Kaggle : --src /kaggle/input/<dataset> --out /kaggle/working/vehide_yolo)
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageOps
from shapely.geometry import MultiPolygon, Polygon
from shapely.validation import make_valid

# Ordre fixe des classes = indices YOLO (ne jamais le changer apres l'entrainement)
CLASSES = ["tray_son", "mop_lom", "rach", "mat_bo_phan", "be_den", "thung", "vo_kinh"]
CLASS_NAMES_FR = ["rayure", "bosse", "dechirure", "piece_manquante", "phare_casse", "perforation", "vitre_brisee"]
CLASS_INDEX = {c: i for i, c in enumerate(CLASSES)}

MIN_REL_AREA = 1e-6     # surface minimale (fraction de l'image) pour garder une zone
FIT_TOLERANCE = 1.02    # tolerance pour decider dans quel repere tient un polygone
ROTATING_EXIF = {5, 6, 7, 8}  # orientations EXIF qui echangent largeur et hauteur


def find_split_dirs(src: Path) -> dict[str, tuple[Path, Path]]:
    """Retrouve fichiers d'annotations et dossiers d'images, quelle que soit l'imbrication."""
    def find_images_dir(*names):
        for n in names:
            for cand in (src / n / n, src / n):
                if cand.is_dir() and any(f.lower().endswith((".jpg", ".jpeg", ".png")) for f in os.listdir(cand)[:50]):
                    return cand
        raise FileNotFoundError(f"Dossier d'images introuvable dans {src} ({names})")

    def find_annos(name):
        if (src / name).exists():
            return src / name
        hits = list(src.rglob(name))
        if not hits:
            raise FileNotFoundError(f"{name} introuvable dans {src}")
        return hits[0]

    return {
        "train": (find_annos("0Train_via_annos.json"), find_images_dir("image", "images")),
        "val": (find_annos("0Val_via_annos.json"), find_images_dir("validation", "val")),
    }


def image_frame(path: Path) -> tuple[int, int, int]:
    """Taille brute (w, h) et orientation EXIF de l'image."""
    with Image.open(path) as im:
        w, h = im.size
        try:
            orientation = im.getexif().get(0x0112, 1)
        except Exception:
            orientation = 1
    return w, h, orientation


def choose_frame(regions: list[dict], w: int, h: int, orientation: int) -> tuple[int, int, bool]:
    """Decide si les annotations ont ete faites sur l'image brute ou pivotee.

    Retourne (largeur, hauteur, besoin_de_reecrire_l_image).
    """
    if orientation not in ROTATING_EXIF:
        return w, h, False
    xs = [x for r in regions for x in r.get("all_x") or []] or [0]
    ys = [y for r in regions for y in r.get("all_y") or []] or [0]
    fits_raw = max(xs) <= w * FIT_TOLERANCE and max(ys) <= h * FIT_TOLERANCE
    fits_rot = max(xs) <= h * FIT_TOLERANCE and max(ys) <= w * FIT_TOLERANCE
    if fits_rot and not fits_raw:
        # annotee sur l'image pivotee : les lecteurs qui appliquent l'EXIF verront le bon repere,
        # mais on re-enregistre quand meme sans EXIF pour que tous les lecteurs soient d'accord
        return h, w, True
    # annotee sur l'image brute alors que l'EXIF demande une rotation : il faut supprimer l'EXIF
    return w, h, True


def clean_polygon(xs, ys, w: int, h: int, report: Counter) -> list[tuple[float, float]] | None:
    """Renvoie un polygone propre dans l'image, ou None s'il faut retirer la zone."""
    if xs is None or ys is None or len(xs) != len(ys) or len(xs) < 3:
        report["retire_moins_de_3_points"] += 1
        return None
    pts = []
    clipped = False
    for x, y in zip(xs, ys):
        cx, cy = min(max(float(x), 0.0), w - 1.0), min(max(float(y), 0.0), h - 1.0)
        clipped |= (cx, cy) != (float(x), float(y))
        pts.append((cx, cy))
    if clipped:
        report["corrige_coordonnees_hors_image"] += 1
    poly = Polygon(pts)
    if not poly.is_valid:
        fixed = make_valid(poly)
        parts = [g for g in getattr(fixed, "geoms", [fixed]) if isinstance(g, (Polygon, MultiPolygon))]
        polys = [p for g in parts for p in getattr(g, "geoms", [g])]
        if not polys:
            report["retire_surface_nulle"] += 1  # degenere (points alignes)
            return None
        poly = max(polys, key=lambda p: p.area)
        report["corrige_polygone_invalide"] += 1
    if poly.area < MIN_REL_AREA * w * h:
        report["retire_surface_nulle"] += 1
        return None
    coords = list(poly.exterior.coords)[:-1]
    return coords if len(coords) >= 3 else None


def place_image(src: Path, dst: Path, rewrite: bool, mode: str) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        dst.unlink()
    if rewrite:
        # re-enregistrement sans EXIF, dans le repere des annotations
        with Image.open(src) as im:
            im = im.convert("RGB")
            im.save(dst, quality=95)
        return
    if mode == "symlink":
        os.symlink(src.resolve(), dst)
    elif mode == "copy":
        shutil.copy2(src, dst)
    # mode "none" : seulement les labels (utile pour verifier en local)


def convert(src: Path, out: Path, test_fraction: float = 0.5, seed: int = 42,
            mode: str = "symlink", limit: int | None = None, workers: int = 32) -> dict:
    report = Counter()
    per_split = {}
    dirs = find_split_dirs(src)

    # Decoupage val officiel -> val + test (graine fixe, reproductible)
    jobs = []
    for split, (annos_path, img_dir) in dirs.items():
        annos = json.loads(annos_path.read_text(encoding="utf-8"))
        names = sorted(annos)
        if split == "val":
            rnd = random.Random(seed)
            rnd.shuffle(names)
            n_test = int(len(names) * test_fraction)
            assign = {n: ("test" if i < n_test else "val") for i, n in enumerate(names)}
        else:
            assign = {n: "train" for n in names}
        if limit:
            names = names[:limit]
        for key in names:
            jobs.append((assign[key], annos[key], img_dir))

    # Lecture des en-tetes d'images en parallele : sur Kaggle, /kaggle/input est un disque
    # reseau, la lecture une par une de 14 000 fichiers est tres lente (limitee par l'I/O).
    def safe_frame(path: Path):
        try:
            return image_frame(path)
        except FileNotFoundError:
            return "absente"
        except Exception:
            return "illisible"

    paths = [img_dir / item.get("name") for _, item, img_dir in jobs]
    with ThreadPoolExecutor(max_workers=workers) as ex:
        frames = list(ex.map(safe_frame, paths))

    for (target, item, img_dir), img_path, frame in zip(jobs, paths, frames):
        name = item.get("name")
        if frame == "absente":
            report["image_absente"] += 1
            continue
        if frame == "illisible":
            report["image_illisible"] += 1
            continue
        w, h, orientation = frame
        regions = item.get("regions") or []
        fw, fh, rewrite = choose_frame(regions, w, h, orientation)
        if rewrite:
            report["image_reecrite_rotation_exif"] += 1

        lines = []
        for r in regions:
            cls = r.get("class")
            if cls not in CLASS_INDEX:
                report["retire_classe_inconnue"] += 1
                continue
            coords = clean_polygon(r.get("all_x"), r.get("all_y"), fw, fh, report)
            if coords is None:
                continue
            flat = " ".join(f"{x / fw:.6f} {y / fh:.6f}" for x, y in coords)
            lines.append(f"{CLASS_INDEX[cls]} {flat}")
            report[f"zones_{target}"] += 1

        stem = Path(name).stem
        label = out / "labels" / target / f"{stem}.txt"
        label.parent.mkdir(parents=True, exist_ok=True)
        label.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        place_image(img_path, out / "images" / target / name, rewrite, mode)
        per_split[target] = per_split.get(target, 0) + 1

    yaml = [f"path: {out.resolve().as_posix()}", "train: images/train", "val: images/val", "test: images/test",
            f"nc: {len(CLASSES)}", "names:"] + [f"  {i}: {n}" for i, n in enumerate(CLASS_NAMES_FR)]
    (out / "data.yaml").write_text("\n".join(yaml) + "\n", encoding="utf-8")

    summary = {"images": per_split, "corrections": dict(sorted(report.items())),
               "classes": dict(enumerate(CLASS_NAMES_FR)), "seed": seed, "test_fraction": test_fraction}
    (out / "cleaning_report.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--src", type=Path, default=Path("data/vehide"))
    p.add_argument("--out", type=Path, default=Path("data/vehide_yolo"))
    p.add_argument("--test-fraction", type=float, default=0.5)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--mode", choices=["symlink", "copy", "none"], default="symlink",
                   help="symlink sur Kaggle/Linux ; none en local Windows (labels seulement)")
    p.add_argument("--limit", type=int, default=None, help="n images par split (test rapide)")
    p.add_argument("--workers", type=int, default=32, help="lectures d'images en parallele")
    a = p.parse_args()
    summary = convert(a.src, a.out, a.test_fraction, a.seed, a.mode, a.limit, a.workers)
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
