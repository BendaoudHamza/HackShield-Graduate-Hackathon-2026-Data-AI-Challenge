"""Fine-tune a pretrained YOLOv8n damage detector on VehiDE, then measure it like the classic one.

Runs in a separate environment with PyTorch and ultralytics (not needed by VeriClaim itself):

    python tools/train_vehide_yolo.py prepare vehide.zip data/raw/vehide-subset/val.json data/raw/vehide-yolo
    python tools/train_vehide_yolo.py train data/raw/vehide-yolo --hours 1.7
    python tools/train_vehide_yolo.py evaluate data/raw/vehide-subset/val.json runs/detect/train/weights/best.pt

The 40 test photos of vehide-subset/val.json are excluded from training and tuning, and are
scored with the same matching as tools/evaluate_vehide.py. Photos stay outside the repository.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import random
import sys
from time import perf_counter
from zipfile import ZipFile

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.evaluate_vehide import match  # noqa: E402

MAX_SIDE = 640


def prepare(archive, test_manifest, output, train_count, tune_count):
    test_digests = {Path(row["path"]).stem for row in json.loads(Path(test_manifest).read_text())}
    with ZipFile(archive) as source:
        photos = {Path(name).name: name for name in source.namelist() if name.lower().endswith((".jpg", ".jpeg", ".png"))}
        for split, folder, count in (("Train", "train", train_count), ("Val", "tune", tune_count)):
            labels = json.loads(source.read(f"0{split}_via_annos.json"))
            names = sorted(photos.keys() & labels.keys())
            random.Random(7).shuffle(names)
            (output / "images" / folder).mkdir(parents=True, exist_ok=True)
            (output / "labels" / folder).mkdir(parents=True, exist_ok=True)
            kept = 0
            for name in names:
                data = source.read(photos[name])
                digest = hashlib.sha256(data).hexdigest()
                if digest in test_digests:
                    continue
                boxes = [(min(r["all_x"]), min(r["all_y"]), max(r["all_x"]), max(r["all_y"]))
                         for r in labels[name]["regions"]
                         if r["all_x"] and len(r["all_x"]) == len(r["all_y"])
                         and max(r["all_x"]) > min(r["all_x"]) and max(r["all_y"]) > min(r["all_y"])]
                if not boxes:
                    continue
                with Image.open(io.BytesIO(data)) as image:
                    image = image.convert("RGB")
                    width, height = image.size
                    image.thumbnail((MAX_SIDE, MAX_SIDE))
                    image.save(output / "images" / folder / f"{digest}.jpg", quality=90)
                rows = []
                for x0, y0, x1, y1 in boxes:
                    x0, x1 = max(0, x0), min(width, x1)
                    y0, y1 = max(0, y0), min(height, y1)
                    if x1 > x0 and y1 > y0:
                        rows.append(f"0 {(x0 + x1) / 2 / width:.6f} {(y0 + y1) / 2 / height:.6f} "
                                    f"{(x1 - x0) / width:.6f} {(y1 - y0) / height:.6f}")
                (output / "labels" / folder / f"{digest}.txt").write_text("\n".join(rows), encoding="utf-8")
                kept += 1
                if kept == count:
                    break
            print(f"{folder}: {kept} photos")
    (output / "data.yaml").write_text(
        f"path: {output.resolve().as_posix()}\ntrain: images/train\nval: images/tune\nnames:\n  0: damage\n", encoding="utf-8")


def train(dataset, hours, imgsz):
    from ultralytics import YOLO
    YOLO("yolov8n.pt").train(data=str(dataset / "data.yaml"), time=hours, epochs=100, imgsz=imgsz, batch=16,
                             device="cpu", workers=4, single_cls=True, seed=2026, patience=100, plots=False)


def evaluate(test_manifest, weights, conf):
    from ultralytics import YOLO
    model = YOLO(str(weights))
    rows = json.loads(Path(test_manifest).read_text())
    started = perf_counter()
    output = []
    for row in rows:
        result = model.predict(row["path"], conf=conf, device="cpu", verbose=False)[0]
        predictions = [{"bbox": [float(v) for v in box.xyxy[0]], "score": float(box.conf[0])} for box in result.boxes]
        output.append((row["boxes"], sorted(predictions, key=lambda p: p["score"], reverse=True)))
    summary = match(output)
    summary["seconds"] = round(perf_counter() - started, 3)
    summary["confidence_threshold"] = conf
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("prepare")
    p.add_argument("archive", type=Path)
    p.add_argument("test_manifest", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--train", type=int, default=1200)
    p.add_argument("--tune", type=int, default=100)
    t = commands.add_parser("train")
    t.add_argument("dataset", type=Path)
    t.add_argument("--hours", type=float, default=1.5)
    t.add_argument("--imgsz", type=int, default=512)
    e = commands.add_parser("evaluate")
    e.add_argument("test_manifest", type=Path)
    e.add_argument("weights", type=Path)
    e.add_argument("--conf", type=float, default=0.25)
    e.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args.archive, args.test_manifest, args.output, args.train, args.tune)
    elif args.command == "train":
        train(args.dataset, args.hours, args.imgsz)
    else:
        summary = evaluate(args.test_manifest, args.weights, args.conf)
        print(json.dumps(summary, indent=2))
        if args.output:
            args.output.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
