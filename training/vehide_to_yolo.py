"""Conversion des annotations VehiDE (format VIA JSON) au format YOLO.

Usage :
    python training/vehide_to_yolo.py --src data/vehide --out data/vehide_yolo
    python training/vehide_to_yolo.py --src data/vehide --out data/vehide_yolo --segment

Deux structures de regions sont prises en charge :
- VehiDE : {"all_x": [...], "all_y": [...], "class": "rach"} ;
- VIA classique : {"shape_attributes": {"all_points_x": [...], "all_points_y": [...]},
                   "region_attributes": {"class": "rach"}}
  (les rectangles x, y, width, height sont aussi acceptes).

Par defaut, chaque region devient une boite englobante ; avec --segment, le polygone
est conserve (format segmentation YOLO). Sans fichier de validation, les images
d'entrainement sont separees 85 % / 15 % avec la graine 42.
"""

import argparse
import json
import random
import shutil
from pathlib import Path
from typing import Optional

from PIL import Image

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
VAL_RATIO = 0.15
SEED = 42

# Libelles lisibles des classes VehiDE, ecrits en commentaire dans vehide.yaml
VEHIDE_LABELS = {
    "mat_bo_phan": "piece manquante",
    "rach": "dechirure",
    "mop_lom": "bosse",
    "tray_son": "rayure",
    "thung": "perforation",
    "vo_kinh": "vitre brisee",
    "be_den": "phare casse",
}


# ---------------------------------------------------------------------------
# Lecture des annotations
# ---------------------------------------------------------------------------

def _entries(annotations) -> list[tuple[str, list]]:
    """Retourne la liste (nom de l'image, regions) d'un fichier VIA."""
    # Export complet du logiciel VIA : les images sont sous _via_img_metadata
    if isinstance(annotations, dict) and "_via_img_metadata" in annotations:
        annotations = annotations["_via_img_metadata"]

    valeurs = annotations.items() if isinstance(annotations, dict) else enumerate(annotations)
    resultat = []
    for cle, entree in valeurs:
        if not isinstance(entree, dict):
            continue
        nom = entree.get("filename") or entree.get("name") or str(cle)
        regions = entree.get("regions") or []
        # Certaines versions de VIA stockent les regions dans un dict {"0": {...}}
        if isinstance(regions, dict):
            regions = list(regions.values())
        resultat.append((Path(str(nom)).name, regions))
    return resultat


def _region(region: dict) -> Optional[tuple[str, list[float], list[float]]]:
    """Retourne (classe, xs, ys) d'une region, ou None si elle est inexploitable."""
    if "all_x" in region and "all_y" in region:
        xs, ys, classe = region["all_x"], region["all_y"], region.get("class")
    else:
        forme = region.get("shape_attributes") or {}
        attributs = region.get("region_attributes") or {}
        classe = attributs.get("class") or region.get("class")
        if "all_points_x" in forme:
            xs, ys = forme["all_points_x"], forme.get("all_points_y", [])
        elif forme.get("name") == "rect":
            x, y, w, h = (forme.get(k, 0) for k in ("x", "y", "width", "height"))
            xs, ys = [x, x + w, x + w, x], [y, y, y + h, y + h]
        else:
            return None

    # Une classe peut etre un dict de cases cochees : {"rach": true}
    if isinstance(classe, dict):
        classe = next((k for k, v in classe.items() if v), None)
    if not classe or not xs or len(xs) != len(ys):
        return None
    return str(classe).strip(), [float(v) for v in xs], [float(v) for v in ys]


# ---------------------------------------------------------------------------
# Recherche des fichiers
# ---------------------------------------------------------------------------

def _find_annotation(src: Path, motif: str) -> Optional[Path]:
    """Premier fichier JSON dont le nom contient le motif (ex. 'train')."""
    for chemin in sorted(src.rglob("*.json")):
        if motif in chemin.name.lower():
            return chemin
    return None


def _index_images(src: Path) -> dict[str, Path]:
    """Index nom de fichier -> chemin, en privilegiant les dossiers image/ ou images/."""
    racines = [d for d in src.rglob("*") if d.is_dir() and d.name.lower() in ("image", "images")]
    index: dict[str, Path] = {}
    for racine in racines + [src]:
        for chemin in racine.rglob("*"):
            if chemin.suffix.lower() in IMAGE_EXTENSIONS and chemin.name not in index:
                index[chemin.name] = chemin
    return index


# ---------------------------------------------------------------------------
# Ecriture au format YOLO
# ---------------------------------------------------------------------------

def _clip(valeur: float) -> float:
    return min(1.0, max(0.0, valeur))


def _label_line(classe_id: int, xs: list[float], ys: list[float],
                largeur: int, hauteur: int, segment: bool) -> Optional[str]:
    """Ligne de label YOLO normalisee (boite ou polygone)."""
    if segment:
        if len(xs) < 3:
            return None
        points = []
        for x, y in zip(xs, ys):
            points += [f"{_clip(x / largeur):.6f}", f"{_clip(y / hauteur):.6f}"]
        return f"{classe_id} " + " ".join(points)

    x1, x2 = _clip(min(xs) / largeur), _clip(max(xs) / largeur)
    y1, y2 = _clip(min(ys) / hauteur), _clip(max(ys) / hauteur)
    if x2 - x1 <= 0 or y2 - y1 <= 0:
        return None
    return f"{classe_id} {(x1 + x2) / 2:.6f} {(y1 + y2) / 2:.6f} {x2 - x1:.6f} {y2 - y1:.6f}"


def _write_split(split: str, entrees: list[tuple[str, list]], images: dict[str, Path],
                 classes: list[str], out: Path, segment: bool) -> tuple[int, int]:
    """Copie les images et ecrit les labels d'un split ; retourne (images, regions)."""
    dossier_images = out / "images" / split
    dossier_labels = out / "labels" / split
    dossier_images.mkdir(parents=True, exist_ok=True)
    dossier_labels.mkdir(parents=True, exist_ok=True)

    nb_images, nb_regions, introuvables = 0, 0, 0
    for nom, regions in entrees:
        source = images.get(nom)
        if source is None:
            introuvables += 1
            continue
        try:
            with Image.open(source) as image:
                largeur, hauteur = image.size
        except Exception:
            introuvables += 1
            continue

        lignes = []
        for region in regions:
            lue = _region(region) if isinstance(region, dict) else None
            if lue is None:
                continue
            classe, xs, ys = lue
            ligne = _label_line(classes.index(classe), xs, ys, largeur, hauteur, segment)
            if ligne:
                lignes.append(ligne)

        shutil.copy2(source, dossier_images / nom)
        (dossier_labels / f"{Path(nom).stem}.txt").write_text("\n".join(lignes), encoding="utf-8")
        nb_images += 1
        nb_regions += len(lignes)

    if introuvables:
        print(f"  [{split}] {introuvables} image(s) introuvable(s) ou illisible(s) ignoree(s)")
    return nb_images, nb_regions


def _write_yaml(out: Path, classes: list[str]) -> Path:
    """Genere le fichier de configuration du dataset pour ultralytics."""
    lignes = [
        f"path: {out.resolve().as_posix()}",
        "train: images/train",
        "val: images/val",
        "names:",
    ]
    for i, classe in enumerate(classes):
        libelle = VEHIDE_LABELS.get(classe)
        lignes.append(f"  {i}: {classe}" + (f"  # {libelle}" if libelle else ""))
    chemin = out / "vehide.yaml"
    chemin.write_text("\n".join(lignes) + "\n", encoding="utf-8")
    return chemin


def main() -> None:
    parser = argparse.ArgumentParser(description="Convertit VehiDE (VIA JSON) au format YOLO.")
    parser.add_argument("--src", default="data/vehide", help="dossier VehiDE extrait")
    parser.add_argument("--out", default="data/vehide_yolo", help="dossier de sortie YOLO")
    parser.add_argument("--train-json", help="annotations d'entrainement (par defaut : *train*.json)")
    parser.add_argument("--val-json", help="annotations de validation (par defaut : *val*.json)")
    parser.add_argument("--segment", action="store_true", help="labels de segmentation (polygones)")
    args = parser.parse_args()

    src, out = Path(args.src), Path(args.out)
    train_json = Path(args.train_json) if args.train_json else _find_annotation(src, "train")
    val_json = Path(args.val_json) if args.val_json else _find_annotation(src, "val")
    if train_json is None or not train_json.is_file():
        raise SystemExit(f"Annotations d'entrainement introuvables dans {src}")

    train = _entries(json.loads(train_json.read_text(encoding="utf-8")))
    if val_json is not None and val_json.is_file():
        val = _entries(json.loads(val_json.read_text(encoding="utf-8")))
        print(f"Annotations : {train_json.name} (train), {val_json.name} (val)")
    else:
        # Pas de fichier de validation : separation 85/15 reproductible
        random.Random(SEED).shuffle(train)
        coupure = int(len(train) * (1 - VAL_RATIO))
        train, val = train[:coupure], train[coupure:]
        print(f"Annotations : {train_json.name}, separation {1 - VAL_RATIO:.0%}/{VAL_RATIO:.0%} (graine {SEED})")

    # Liste des classes, triee pour un ordre stable
    classes = sorted({
        lue[0]
        for _, regions in train + val
        for region in regions
        if isinstance(region, dict) and (lue := _region(region))
    })
    if not classes:
        raise SystemExit("Aucune classe trouvee dans les annotations")

    images = _index_images(src)
    print(f"{len(images)} image(s) trouvee(s) dans {src}")

    mode = "segmentation" if args.segment else "boites"
    for split, entrees in (("train", train), ("val", val)):
        nb_images, nb_regions = _write_split(split, entrees, images, classes, out, args.segment)
        print(f"  [{split}] {nb_images} image(s), {nb_regions} region(s) ({mode})")

    print(f"Classes ({len(classes)}) :")
    for i, classe in enumerate(classes):
        print(f"  {i}: {classe} ({VEHIDE_LABELS.get(classe, '?')})")
    print(f"Configuration : {_write_yaml(out, classes)}")


if __name__ == "__main__":
    main()
