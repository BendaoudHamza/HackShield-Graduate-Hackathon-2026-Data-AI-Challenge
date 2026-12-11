"""Ablation : la vision change-t-elle la decision ?

Pour chaque vraie photo du split test VehiDE (jamais vue a l'entrainement), on reprend le dossier
CLM-SYN-001 (collision, devis 1850 EUR) en remplacant le dessin SVG par la photo, et on execute toute
la chaine dans trois conditions :

  A. vision reelle   : controle qualite + YOLOv8n-seg ;
  B. vision aveugle  : meme photo, detecteur qui ne voit rien (NoDamageDetector) ;
  C. sans photo      : la piece image est retiree du dossier.

Ce qu'on mesure : distribution decision / route par condition, nombre de dossiers dont la decision
ou la route change entre A et B, et, dans A, le lien entre la confiance du detecteur et la route
(acceptation automatique seulement si la detection est assez sure). Aucune photo n'est copiee
dans le depot : le rapport ne contient que les noms de fichiers.

Prerequis : le meme que evaluation/eval_vision.py (data/vehide + data/vehide_yolo).
Usage :
    python -m evaluation.ablation_vision [--limit 30] [--no-dense]
    python -m evaluation.ablation_vision --images dossier/de/photos   (sans etiquettes)
Sortie : results/vision/ablation.json
"""
from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from pathlib import Path

from evaluation.perturbations import NoDamageDetector
from vericlaim.agents.image_agent import YoloDamageDetector
from vericlaim.config import DATA_DIR, RESULTS_DIR, SYNTHETIC_DIR
from vericlaim.orchestrator import process_claim

IMG_EXT = (".jpg", ".jpeg", ".png")


def pick_photos(args) -> list[tuple[Path, list[str] | None]]:
    """Renvoie [(photo, classes reelles ou None)]."""
    if args.images:
        photos = sorted(p for p in args.images.iterdir() if p.suffix.lower() in IMG_EXT)
        rng = random.Random(args.seed)
        if args.limit and args.limit < len(photos):
            photos = rng.sample(photos, args.limit)
        return [(p, None) for p in photos]

    from evaluation.eval_vision import gt_classes
    from vericlaim.vision.convert_vehide import find_split_dirs
    _, val_dir = find_split_dirs(args.src)["val"]
    label_files = sorted((args.labels / "labels" / "test").glob("*.txt"))
    if not label_files:
        raise SystemExit(f"Aucune etiquette dans {args.labels / 'labels' / 'test'} : lancer convert_vehide d'abord.")
    index = {p.stem: p for p in val_dir.iterdir() if p.suffix.lower() in IMG_EXT}
    label_files = [lf for lf in label_files if lf.stem in index]
    if args.limit and args.limit < len(label_files):
        label_files = random.Random(args.seed).sample(label_files, args.limit)
    return [(index[lf.stem], sorted(gt_classes(lf))) for lf in label_files]


def run(base: dict, policies, attachments: list[str], detector, use_dense: bool) -> dict:
    claim = json.loads(json.dumps(base))
    claim["attachments"] = attachments
    r = process_claim(claim, policies, SYNTHETIC_DIR, use_dense=use_dense, image_detector=detector)
    d = r.decision
    img = [e for e in r.store.evidences if e.source_type == "image"]
    dets = [e for e in img if e.attributes.get("damage_detected")]
    return {
        "decision": d.decision, "route": d.route, "confidence": d.confidence,
        "fraud_risk": d.fraud_risk, "erreurs": list(d.errors),
        "dommages_detectes": [e.attributes.get("damage_type") for e in dets],
        "confiance_max_detection": max((e.confidence for e in dets), default=None),
        "photo_exploitable": next((e.attributes.get("usable") for e in img if e.evidence_id.endswith("-quality")), None),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, default=DATA_DIR / "vehide")
    ap.add_argument("--labels", type=Path, default=DATA_DIR / "vehide_yolo")
    ap.add_argument("--images", type=Path, default=None, help="dossier de photos (sans etiquettes)")
    ap.add_argument("--limit", type=int, default=30)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--no-dense", action="store_true")
    args = ap.parse_args(argv)

    claims = json.loads((SYNTHETIC_DIR / "claims.json").read_text(encoding="utf-8"))
    policies = json.loads((SYNTHETIC_DIR / "policies.json").read_text(encoding="utf-8"))
    base = claims[0]
    others = [a for a in base["attachments"] if not a.endswith(".svg")]
    yolo, blind = YoloDamageDetector(), NoDamageDetector()
    use_dense = not args.no_dense

    rows = []
    no_photo = run(base, policies, others, yolo, use_dense)            # condition C : identique pour toutes
    for photo, gt in pick_photos(args):
        att = [str(photo.resolve())] + others
        a = run(base, policies, att, yolo, use_dense)
        b = run(base, policies, att, blind, use_dense)
        rows.append({"photo": photo.name, "classes_reelles": gt, "A_vision_reelle": a, "B_vision_aveugle": b,
                     "change_decision": a["decision"] != b["decision"], "change_route": a["route"] != b["route"]})
        print(f"{photo.name:<28} A {a['decision']}/{a['route']:<13} B {b['decision']}/{b['route']:<13} "
              f"det={a['dommages_detectes']} conf={a['confiance_max_detection']}")

    n = len(rows)

    def dist(key):
        return dict(Counter(f"{r[key]['decision']} / {r[key]['route']}" for r in rows))

    auto = [r for r in rows if r["A_vision_reelle"]["route"] == "automatic"]
    review = [r for r in rows if r["A_vision_reelle"]["route"] != "automatic"]
    with_gt = [r for r in rows if r["classes_reelles"]]

    def mean_conf(rs):
        v = [r["A_vision_reelle"]["confiance_max_detection"] for r in rs
             if r["A_vision_reelle"]["confiance_max_detection"] is not None]
        return round(sum(v) / len(v), 3) if v else None

    rep = {
        "protocole": "dossier CLM-SYN-001 + 1 vraie photo VehiDE (split test), 3 conditions ; meme devis, meme police",
        "photos": n,
        "graine": args.seed,
        "distribution": {
            "A_vision_reelle": dist("A_vision_reelle"),
            "B_vision_aveugle": dist("B_vision_aveugle"),
            "C_sans_photo": f"{no_photo['decision']} / {no_photo['route']}",
        },
        "dossiers_dont_la_decision_change_A_vs_B": sum(r["change_decision"] for r in rows),
        "dossiers_dont_la_route_change_A_vs_B": sum(r["change_route"] for r in rows),
        "taux_route_change": round(sum(r["change_route"] for r in rows) / n, 3) if n else None,
        "A_acceptations_automatiques": len(auto),
        "A_confiance_moyenne_detection": {"routes_automatiques": mean_conf(auto), "revues": mean_conf(review)},
        "A_photos_avec_dommage_reel_et_detecte": (sum(bool(r["A_vision_reelle"]["dommages_detectes"]) for r in with_gt)
                                                  if with_gt else None),
        "A_photos_avec_dommage_reel": len(with_gt) if with_gt else None,
        "A_paiements_automatiques_sans_dommage_detecte": sum(
            1 for r in auto if not r["A_vision_reelle"]["dommages_detectes"]),
        "condition_C_sans_photo": no_photo,
        "dossiers": rows,
    }
    out = RESULTS_DIR / "vision" / "ablation.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in rep.items() if k not in ("dossiers", "condition_C_sans_photo")},
                     indent=2, ensure_ascii=False))
    print(f"Ecrit : {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
