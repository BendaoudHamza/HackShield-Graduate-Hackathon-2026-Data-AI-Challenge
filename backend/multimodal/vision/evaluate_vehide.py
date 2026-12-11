"""Evaluate the vision agent on the frozen VehiDE splits (real photographs).

Each image goes through the REAL agent route (analyze_image): quality gate,
OpenAI vision with self-consistency votes, fusion. Ground truth comes from the
VehiDE polygons (their bounding boxes); it is read only to SCORE, never given
to the model. Raw model answers are stored so metrics can be recomputed
without new API calls (and the VLM cache makes re-runs free).

Metrics
  * image level : damage recall (every VehiDE image is damaged: no negatives,
                  so image-level false alarms cannot be measured here)
  * box level   : class-agnostic greedy matching, IoU >= 0.5 and >= 0.3 ->
                  precision, recall, F1, mean IoU of matches; AP@0.5 (VOC all-point)
  * type        : on IoU>=0.3 matches, VehiDE class vs predicted damage_type,
                  strict (scratch/dent/crack only) and tolerant (documented map)
  * cost        : calls, tokens, latency (cost in $ only if MM_PRICE_* is set)

Usage:
  python -m backend.multimodal.vision.evaluate_vehide --split test [--limit 20] [--votes 3] [--workers 4]
"""

from __future__ import annotations

from backend.multimodal.common.env import getenv
import argparse
import json
import os
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from PIL import Image

from backend.multimodal.contracts import REPO_ROOT, ClaimFile, Usage
from backend.multimodal.vision import vehide

RESULTS = REPO_ROOT / "results" / "multimodal"

# Which predicted damage_type counts as consistent with a VehiDE class.
# strict: one-to-one where the vocabularies coincide; tolerant: our reading of
# the classes onto the contract vocabulary (documented, fixed before scoring).
STRICT = {"scratch": {"scratch"}, "dent": {"dent"}, "crack": {"crack"}}
TOLERANT = {
    "scratch": {"scratch"},
    "dent": {"dent", "deformation"},
    "crack": {"crack", "broken"},
    "missing_part": {"broken", "other"},
    "broken_lamp": {"broken", "crack"},
    "puncture": {"broken", "other", "crack"},
    "broken_glass": {"broken", "crack"},
}


def iou(a: list[float], b: list[float]) -> float:
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def gt_boxes(name: str, entry: dict[str, Any], split: str) -> list[dict[str, Any]]:
    with Image.open(vehide.image_path(split, name)) as im:
        w, h = im.size
    out = []
    for r in vehide.regions(entry):
        xs = [p[0] for p in r["points"]]
        ys = [p[1] for p in r["points"]]
        box = [max(0.0, min(xs) / w), max(0.0, min(ys) / h), min(1.0, max(xs) / w), min(1.0, max(ys) / h)]
        out.append({"class": vehide.CLASS_MAP[r["class"]]["en"], "bbox": [round(v, 4) for v in box]})
    return out


def match(preds: list[dict[str, Any]], gts: list[dict[str, Any]], thr: float) -> list[tuple[int, int, float]]:
    """Greedy one-to-one matching by descending IoU. Returns (pred_idx, gt_idx, iou)."""
    pairs = sorted(((iou(p["bbox"], g["bbox"]), i, j) for i, p in enumerate(preds) for j, g in enumerate(gts)), reverse=True)
    used_p: set[int] = set()
    used_g: set[int] = set()
    out = []
    for score, i, j in pairs:
        if score < thr:
            break
        if i in used_p or j in used_g:
            continue
        used_p.add(i)
        used_g.add(j)
        out.append((i, j, score))
    return out


def average_precision(rows: list[dict[str, Any]], thr: float = 0.5) -> float:
    """VOC all-point AP, class-agnostic, predictions ranked by confidence across the split."""
    dets = []
    n_gt = sum(len(r["gt"]) for r in rows)
    for r_idx, r in enumerate(rows):
        for p_idx, p in enumerate(r["pred"]):
            dets.append((p["confidence"], r_idx, p_idx))
    dets.sort(reverse=True)
    taken: dict[int, set[int]] = {}
    tp, fp = [], []
    for _, r_idx, p_idx in dets:
        r = rows[r_idx]
        best, best_j = 0.0, -1
        for j, g in enumerate(r["gt"]):
            if j in taken.get(r_idx, set()):
                continue
            s = iou(r["pred"][p_idx]["bbox"], g["bbox"])
            if s > best:
                best, best_j = s, j
        if best >= thr:
            taken.setdefault(r_idx, set()).add(best_j)
            tp.append(1)
            fp.append(0)
        else:
            tp.append(0)
            fp.append(1)
    if not n_gt or not dets:
        return 0.0
    ctp = cfp = 0
    prec, rec = [], []
    for t, f in zip(tp, fp):
        ctp += t
        cfp += f
        prec.append(ctp / (ctp + cfp))
        rec.append(ctp / n_gt)
    # all-point interpolation
    mprec = [0.0] + prec + [0.0]
    mrec = [0.0] + rec + [1.0]
    for i in range(len(mprec) - 2, -1, -1):
        mprec[i] = max(mprec[i], mprec[i + 1])
    return sum((mrec[i + 1] - mrec[i]) * mprec[i + 1] for i in range(len(mrec) - 1))


def evaluate_one(name: str, entry: dict[str, Any], split: str) -> dict[str, Any]:
    from backend.multimodal.vision.agent import analyze_image

    path = vehide.image_path(split, name)
    f = ClaimFile(file_id=name, path=path, declared_type="image", original_name=name)
    usage = Usage()
    t0 = time.perf_counter()
    evidences, errors, art = analyze_image(f, usage)
    latency = (time.perf_counter() - t0) * 1000
    vlm = art.get("vlm") or {}
    preds = [{"bbox": [min(max(float(v), 0.0), 1.0) for v in d["bbox"]], "damage_type": d["damage_type"],
              "severity": d["severity"], "zone": d["zone"], "confidence": float(d["confidence"])}
             for d in vlm.get("damages", []) if len(d.get("bbox", [])) == 4]
    ev = evidences[0] if evidences else None
    return {
        "image": name,
        "gt": gt_boxes(name, entry, split),
        "pred": preds,
        "agent_damage": bool(ev and ev.evidence_id.endswith("-damage")),
        "agent_evidence": ev.evidence_id if ev else None,
        "agent_confidence": ev.confidence if ev else None,
        "vlm_vote": (art.get("vlm_votes") or {}),
        "errors": [e.code for e in errors],
        "image_quality": (art.get("quality") or {}).get("usable"),
        "latency_ms": round(latency, 1),
        "llm_calls": usage.llm_calls,
        "prompt_tokens": usage.prompt_tokens,
        "completion_tokens": usage.completion_tokens,
        "cost_usd": usage.cost_usd if usage.llm_calls else 0.0,
        "cached": bool((art.get("vlm_votes") or {}).get("cached")),
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {"images": len(rows), "gt_instances": sum(len(r["gt"]) for r in rows),
                           "pred_boxes": sum(len(r["pred"]) for r in rows)}
    out["image_damage_recall"] = round(sum(r["agent_damage"] for r in rows) / max(1, len(rows)), 4)
    for thr in (0.5, 0.3):
        tp = 0
        ious = []
        for r in rows:
            m = match(r["pred"], r["gt"], thr)
            tp += len(m)
            ious += [s for _, _, s in m]
        p = tp / max(1, out["pred_boxes"])
        rc = tp / max(1, out["gt_instances"])
        out[f"iou{int(thr * 100)}"] = {"tp": tp, "precision": round(p, 4), "recall": round(rc, 4),
                                       "f1": round(2 * p * rc / (p + rc), 4) if p + rc else 0.0,
                                       "mean_iou_matched": round(statistics.mean(ious), 4) if ious else None}
    out["ap50"] = round(average_precision(rows, 0.5), 4)
    # type agreement on IoU>=0.3 matches
    strict_n = strict_ok = tol_n = tol_ok = 0
    confusion: dict[str, dict[str, int]] = {}
    for r in rows:
        for i, j, _ in match(r["pred"], r["gt"], 0.3):
            g, p = r["gt"][j]["class"], r["pred"][i]["damage_type"]
            confusion.setdefault(g, {}).setdefault(p, 0)
            confusion[g][p] += 1
            tol_n += 1
            tol_ok += p in TOLERANT[g]
            if g in STRICT:
                strict_n += 1
                strict_ok += p in STRICT[g]
    out["type_accuracy_strict"] = round(strict_ok / strict_n, 4) if strict_n else None
    out["type_accuracy_tolerant"] = round(tol_ok / tol_n, 4) if tol_n else None
    out["type_confusion"] = confusion
    live = [r for r in rows if not r["cached"]]
    lat = [r["latency_ms"] for r in live] or [r["latency_ms"] for r in rows]
    out["latency_ms_mean"] = round(statistics.mean(lat), 1) if lat else None
    out["latency_ms_p95"] = round(sorted(lat)[int(0.95 * (len(lat) - 1))], 1) if lat else None
    out["llm_calls"] = sum(r["llm_calls"] for r in rows)
    out["prompt_tokens"] = sum(r["prompt_tokens"] for r in rows)
    out["completion_tokens"] = sum(r["completion_tokens"] for r in rows)
    costs = [r["cost_usd"] for r in rows]
    out["cost_usd_total"] = None if any(c is None for c in costs) else round(sum(costs), 4)
    out["errors"] = {c: sum(c in r["errors"] for r in rows) for c in sorted({c for r in rows for c in r["errors"]})}
    return out


def run(split: str, limit: int | None, workers: int, tag: str) -> dict[str, Any]:
    splits = json.loads(vehide.SPLITS_FILE.read_text(encoding="utf-8"))
    names = splits[split][: limit or None]
    ann = vehide.load_annotations("train" if split == "dev" else "val")
    src = "train" if split == "dev" else "val"
    rows: list[dict[str, Any]] = []
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for i, row in enumerate(ex.map(lambda n: evaluate_one(n, ann[n], src), names), 1):
            rows.append(row)
            print(f"[{i}/{len(names)}] {row['image']} gt={len(row['gt'])} pred={len(row['pred'])} "
                  f"damage={row['agent_damage']} {row['latency_ms']:.0f} ms {row['errors'] or ''}", flush=True)
    report = {
        "benchmark": "vehide-vision", "split": split, "images": len(rows),
        "protocol": splits["protocol"], "seed": splits["seed"],
        "model": getenv("OPENAI_MODEL_VISION") or None, "votes": int(getenv("MM_VLM_VOTES", "3")),
        "wall_time_s": round(time.perf_counter() - t0, 1), "workers": workers,
        "notes": ["Every VehiDE image is damaged: image-level false alarms are not measurable on this set.",
                  "Ground-truth boxes are the bounding boxes of VehiDE polygons; severity has no ground truth."],
        "summary": summarize(rows), "rows": rows,
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"vehide_eval_{split}{('_' + tag) if tag else ''}.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=1))
    print(f"-> {out.relative_to(REPO_ROOT)}")
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", choices=["dev", "test"], default="test")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--votes", type=int)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--tag", default="")
    args = ap.parse_args()
    if args.votes:
        os.environ["MM_VLM_VOTES"] = str(args.votes)
    run(args.split, args.limit, args.workers, args.tag)


if __name__ == "__main__":
    main()
