"""Claims built on REAL VehiDE validation photos (owner: Data/Bilal; written by AI as a starter).

python eval/vehide_claims.py --n-each 20 --seed 33
Writes data/generated/vehide/ (text files only, no images). Photos come from the VehiDE VALIDATION split, never
from the images the vision model was trained on. Labels come from the ground-truth ANNOTATIONS (damage area ->
severity -> plausible cost cap). They test the end-to-end behaviour and how vision errors propagate; they are
NOT ground truth about real fraud (see report limitations).
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from eval.generate_claims import COLL, POLICIES, SYN, _estimate_text  # noqa: E402
from vericlaim.consistency import SEVERITY_CAPS_EUR  # noqa: E402
from vericlaim.vision.via import attach_sizes, build_image_index, fit_bins, load_via  # noqa: E402

LABELS = {  # decision, route, fraud, citations
    "clean_covered": ("covered", "automatic", "low", ["C-01", "C-05"]),
    "inflated_vs_photo": ("undetermined", "fraud_review", "medium", ["C-04"]),
    "amount_mismatch": ("undetermined", "fraud_review", "medium", ["C-04"]),
    "photo_reuse": ("undetermined", "fraud_review", "medium", ["C-04"]),
    "missing_estimate": ("undetermined", "human_review", "unknown", ["C-03"]),
}


def generate(vehide: Path, out: Path, n_each: int = 20, seed: int = 33, train_json="0Train_via_annos.json",
             val_json="0Val_via_annos.json", image_dir: Path | None = None) -> Path:
    img_dir = image_dir or vehide / "image"
    index = build_image_index(img_dir)
    train = [a for a in load_via(vehide / train_json) if a.regions and a.filename in index]
    val = attach_sizes([a for a in load_via(vehide / val_json) if a.regions and a.filename in index], index)
    train = attach_sizes(train, index) if len(train) <= 4000 else attach_sizes(random.Random(0).sample(train, 4000), index)
    bins = fit_bins([a.damage_fraction for a in train])
    rng = random.Random(seed)
    rng.shuffle(val)
    need = n_each * 4  # clean + inflated + mismatch + missing = 4 singles, plus n_each reuse pairs (shared photo)
    if len(val) < need:
        raise SystemExit(f"Need {need} validation images, found {len(val)}. Lower --n-each.")
    if out.exists():
        shutil.rmtree(out)
    (out / "contracts").mkdir(parents=True)
    (out / "attachments").mkdir()
    shutil.copy(SYN / "contracts" / "auto-policy-synthetic.md", out / "contracts" / "auto-policy-synthetic.md")
    pool = iter(val)
    units, labels, gt, idx = [], {}, {}, [0]

    def rel(a):
        return Path(os.path.relpath(index[a.filename], out)).as_posix()

    def new_claim(name, a, amount, est_amount=None, write_est=True):
        idx[0] += 1
        cid = f"CLM-VEH-{idx[0]:03d}"
        sev = bins.label(a.damage_fraction)
        gt[a.filename] = {"severity": sev, "damage_pct": round(a.damage_fraction * 100, 2), "classes": sorted(a.classes)}
        inc = date(2026, 7, 1) + timedelta(days=rng.randint(0, 150))
        atts = [rel(a)]
        if write_est:
            f = out / "attachments" / f"estimate-{idx[0]:03d}.txt"
            f.write_text(_estimate_text(est_amount if est_amount is not None else amount, inc + timedelta(days=rng.randint(1, 4)),
                                        f"VEH-{idx[0]:03d}"), encoding="utf-8")
            atts.append(f"attachments/{f.name}")
        d, r, fr, c = LABELS[name]
        labels[cid] = {"claim_id": cid, "scenario": name, "difficulty": "vehide", "coverage_decision": d, "route": r,
                       "fraud_risk": fr, "required_citations": c, "gt_severity": sev}
        return {"claim_id": cid, "policy_id": rng.choice(COLL),
                "incident": {"date": inc.isoformat(), "type": "collision", "description": "Synthetic incident, real VehiDE photo."},
                "estimated_amount_eur": float(amount), "attachments": atts, "reported_by": "policyholder"}

    cap = lambda a: SEVERITY_CAPS_EUR[bins.label(a.damage_fraction)]
    for _ in range(n_each):
        a = next(pool)
        units.append([new_claim("clean_covered", a, round(cap(a) * rng.uniform(0.3, 0.9), -1))])
    for _ in range(n_each):
        a = next(pool)
        units.append([new_claim("inflated_vs_photo", a, round(cap(a) * rng.uniform(1.6, 3.0), -1))])
    for _ in range(n_each):
        a = next(pool)
        amt = round(cap(a) * rng.uniform(0.4, 0.9), -1)
        units.append([new_claim("amount_mismatch", a, amt, est_amount=round(amt * rng.uniform(0.25, 0.6), -1))])
    for _ in range(n_each):
        a = next(pool)
        units.append([new_claim("missing_estimate", a, round(cap(a) * rng.uniform(0.3, 0.9), -1), write_est=False)])
    for _ in range(n_each):  # the SAME photo attached to two different claims: first is fine, second is reuse
        a = next(pool)
        amt = round(cap(a) * rng.uniform(0.3, 0.9), -1)
        first = new_claim("clean_covered", a, amt)
        second = new_claim("photo_reuse", a, amt)
        units.append([first, second])
    rng.shuffle(units)  # units stay intact so the original always precedes its copy
    claims = [c for u in units for c in u]
    (out / "claims.json").write_text(json.dumps(claims, indent=2), encoding="utf-8")
    (out / "expected-results.json").write_text(json.dumps([labels[c["claim_id"]] for c in claims], indent=2), encoding="utf-8")
    (out / "policies.json").write_text(json.dumps(POLICIES, indent=2), encoding="utf-8")
    (out / "vehide-gt.json").write_text(json.dumps({"bins": {"q1": bins.q1, "q2": bins.q2}, "images": gt}, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--vehide", default=str(ROOT / "data" / "vehide"))
    ap.add_argument("--n-each", type=int, default=20)
    ap.add_argument("--seed", type=int, default=33)
    ap.add_argument("--out", default=str(ROOT / "data" / "generated" / "vehide"))
    a = ap.parse_args()
    p = generate(Path(a.vehide), Path(a.out), a.n_each, a.seed)
    print(f"{len(json.loads((p / 'claims.json').read_text(encoding='utf-8')))} claims -> {p}")
