"""Stratified validation benchmark of VeriClaim's Image Damage Specialist on VehiDE.

Evaluates `_extract_raster_image_with_gemini` on a reproducible, stratified validation sample
from `data/vehide/archive/0Val_via_annos.json` (never touching the training split), plus an
end-to-end `process_claim()` integration check with real VehiDE photos.

Outputs:
- results/vehide-benchmark.json
- results/vehide-benchmark.md
"""

from __future__ import annotations

import argparse
import json
import math
import random
import statistics
import sys
import tempfile
import time
from collections import Counter, defaultdict
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vericlaim.arbiter import validate_citations
from vericlaim.config import Settings, get_settings
from vericlaim.extractors import _extract_raster_image_with_gemini
from vericlaim.orchestrator import process_claim

# Official VehiDE Vietnamese class labels mapped to English + ordinal severity tier
CLASS_META = {
    "tray_son": ("paint_scratch", "minor"),
    "mop_lom": ("dent", "moderate"),
    "be_den": ("broken_lamp", "moderate"),
    "rach": ("tear_or_crack", "severe"),
    "mat_bo_phan": ("missing_part", "severe"),
    "thung": ("puncture_hole", "severe"),
    "vo_kinh": ("shattered_glass", "severe"),
}
SEVERITY_RANK = {"none": 0, "minor": 1, "moderate": 2, "severe": 3}


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, math.ceil(0.95 * len(ordered)) - 1)
    return round(ordered[idx], 1)


def _gt_severity(classes: list[str]) -> str:
    ranks = [SEVERITY_RANK[CLASS_META[c][1]] for c in classes if c in CLASS_META]
    if not ranks:
        return "minor"
    max_r = max(ranks)
    return next(k for k, v in SEVERITY_RANK.items() if v == max_r)


def _locate_val_dir(vehide_root: Path) -> tuple[Path, Path]:
    anno_candidates = list(vehide_root.rglob("0Val_via_annos.json"))
    if not anno_candidates:
        raise FileNotFoundError("0Val_via_annos.json not found under data/vehide/")
    anno_path = anno_candidates[0]
    val_dirs = [p for p in vehide_root.rglob("validation") if p.is_dir() and any(p.glob("*.jpg"))]
    if not val_dirs:
        raise FileNotFoundError("Validation .jpg folder not found under data/vehide/")
    return anno_path, val_dirs[0]


def _stratified_sample(annos: dict, val_dir: Path, per_class: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    by_primary: dict[str, list[dict]] = defaultdict(list)

    for key, entry in annos.items():
        name = entry.get("name") or key
        img_path = val_dir / name
        regions = entry.get("regions") or []
        if not img_path.is_file() or not regions:
            continue
        cls_list = [r.get("class") for r in regions if r.get("class") in CLASS_META]
        if not cls_list:
            continue
        # Primary class = highest-severity class in image (ties broken by frequency)
        counts = Counter(cls_list)
        primary = max(counts.keys(), key=lambda c: (SEVERITY_RANK[CLASS_META[c][1]], counts[c]))
        by_primary[primary].append({
            "filename": name,
            "path": img_path,
            "classes": sorted(set(cls_list)),
            "primary_class": primary,
            "region_count": len(regions),
            "gt_severity": _gt_severity(cls_list),
        })

    selected: list[dict] = []
    seen: set[str] = set()
    for cls_name in CLASS_META:
        pool = by_primary.get(cls_name, [])
        rng.shuffle(pool)
        taken = 0
        for item in pool:
            if item["filename"] not in seen:
                seen.add(item["filename"])
                selected.append(item)
                taken += 1
                if taken >= per_class:
                    break
    return selected


def run_vehide_benchmark(per_class: int = 4, seed: int = 42, model_override: str | None = None) -> dict:
    vehide_root = ROOT / "data" / "vehide"
    anno_path, val_dir = _locate_val_dir(vehide_root)
    annos = json.loads(anno_path.read_text(encoding="utf-8"))
    sample = _stratified_sample(annos, val_dir, per_class=per_class, seed=seed)

    cfg = get_settings()
    if model_override:
        cfg = replace(cfg, gemini_model=model_override)
    if not cfg.has_gemini_key:
        raise RuntimeError("GEMINI_API_KEY is required in .env to run the VehiDE Vision benchmark.")

    rows = []
    latencies: list[float] = []
    errors = 0
    blur_flagged = 0
    damage_detected = 0
    exact_sev = 0
    adjacent_sev = 0
    zone_extracted = 0
    per_class_stats: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "detected": 0, "exact_sev": 0, "adjacent_sev": 0})
    sev_confusion: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    for idx, item in enumerate(sample, 1):
        t0 = time.perf_counter()
        ev = None
        err_msg = None
        for attempt in range(2):
            try:
                ev = _extract_raster_image_with_gemini(item["path"], cfg)
                err_msg = None
                break
            except Exception as exc:
                err_msg = f"{type(exc).__name__}: {str(exc)[:140]}"
                if "429" in err_msg or "503" in err_msg:
                    time.sleep(3)
                else:
                    break
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)

        if ev is None:
            errors += 1
            rows.append({
                "filename": item["filename"],
                "primary_class": item["primary_class"],
                "primary_label": CLASS_META[item["primary_class"]][0],
                "gt_severity": item["gt_severity"],
                "pred_severity": "error",
                "pred_zone": "error",
                "confidence": 0.0,
                "detected": False,
                "exact_severity": False,
                "adjacent_severity": False,
                "latency_ms": elapsed_ms,
                "error": err_msg,
            })
            print(f"[{idx}/{len(sample)}] ERROR {item['filename']}: {err_msg}")
            continue

        latencies.append(elapsed_ms)
        pred_sev = ev.attributes.get("severity") or "unknown"
        pred_zone = ev.attributes.get("zone") or "unknown"
        gt_sev = item["gt_severity"]

        if pred_sev == "unknown":
            blur_flagged += 1
        detected = pred_sev in {"minor", "moderate", "severe"}
        is_exact = pred_sev == gt_sev
        is_adj = pred_sev in SEVERITY_RANK and abs(SEVERITY_RANK[pred_sev] - SEVERITY_RANK[gt_sev]) <= 1

        damage_detected += int(detected)
        exact_sev += int(is_exact)
        adjacent_sev += int(is_adj)
        if pred_zone != "unknown":
            zone_extracted += 1

        bucket = per_class_stats[item["primary_class"]]
        bucket["total"] += 1
        bucket["detected"] += int(detected)
        bucket["exact_sev"] += int(is_exact)
        bucket["adjacent_sev"] += int(is_adj)
        sev_confusion[gt_sev][pred_sev] += 1

        rows.append({
            "filename": item["filename"],
            "primary_class": item["primary_class"],
            "primary_label": CLASS_META[item["primary_class"]][0],
            "all_classes": item["classes"],
            "region_count": item["region_count"],
            "gt_severity": gt_sev,
            "pred_severity": pred_sev,
            "pred_zone": pred_zone,
            "confidence": round(float(ev.confidence), 3),
            "detected": detected,
            "exact_severity": is_exact,
            "adjacent_severity": is_adj,
            "latency_ms": elapsed_ms,
            "error": None,
        })
        print(
            f"[{idx}/{len(sample)}] {item['primary_class']:11s} gt={gt_sev:8s} "
            f"pred={pred_sev:8s} zone={pred_zone:22s} conf={ev.confidence:.2f} ({elapsed_ms} ms)"
        )

    # End-to-end process_claim integration check on 3 real VehiDE photos (using offline arbiter
    # to isolate real Vision extraction + deterministic policy/fraud/citation boundary).
    e2e_checks = []
    syn_dir = ROOT / "data" / "synthetic-dataset"
    contract_path = syn_dir / "contracts" / "auto-policy-synthetic.md"
    base_policy = json.loads((syn_dir / "policies.json").read_text(encoding="utf-8"))[0]
    valid_rows = [r for r in rows if r["detected"] and r["pred_zone"] != "unknown"][:3]
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        for j, r in enumerate(valid_rows, 1):
            src_img = val_dir / r["filename"]
            (tmp / r["filename"]).write_bytes(src_img.read_bytes())
            # Build a matching synthetic quote for the detected zone/severity band
            quote_amt = {"minor": 650, "moderate": 1850, "severe": 4200}.get(r["pred_severity"], 1850)
            quote_name = f"quote-{j}.txt"
            (tmp / quote_name).write_text(
                f"DOCUMENT SYNTHETIQUE - DEVIS DE REPARATION\nZone: {r['pred_zone']}\n"
                f"Montant total TTC: {quote_amt} EUR\nDate du devis: 2026-11-18\n",
                encoding="utf-8",
            )
            claim = {
                "claim_id": f"CLM-VEHIDE-E2E-{j:02d}",
                "policy_id": base_policy["policy_id"],
                "incident": {"date": "2026-11-17", "type": "collision", "description": f"Collision damage on {r['pred_zone']}."},
                "estimated_amount_eur": quote_amt,
                "attachments": [r["filename"], quote_name],
            }
            # Run real Gemini Vision extraction + blind arbitration end-to-end
            import os
            from unittest import mock

            clean_env = {k: v for k, v in os.environ.items()
                         if k not in {"VERICLAIM_NLI_MODEL", "VERICLAIM_DENSE_MODEL", "VERICLAIM_RERANK_MODEL"}}
            with mock.patch.dict(os.environ, clean_env, clear=True):
                dec, store = process_claim(claim, base_policy, tmp, contract_path, cfg, source_name="vehide-e2e")
            cits_ok, _ = validate_citations(dec.citations, store)
            e2e_checks.append({
                "claim_id": claim["claim_id"],
                "image": r["filename"],
                "decision": dec.decision,
                "route": dec.route,
                "eligible_amount_eur": dec.eligible_amount_eur,
                "citations_valid": cits_ok,
                "mode": dec.mode,
                "latency_ms": dec.latency_ms,
            })

    evaluated = len(rows) - errors
    metrics = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset": "VehiDE (Kaggle — validation split 0Val_via_annos.json)",
        "validation_split_size": len(annos),
        "sample_size": len(rows),
        "evaluated_successfully": evaluated,
        "api_errors": errors,
        "blur_or_unknown_flagged": blur_flagged,
        "vision_model": cfg.gemini_model,
        "seed": seed,
        "metrics": {
            "damage_detection_recall": round(damage_detected / evaluated, 4) if evaluated else 0.0,
            "severity_exact_accuracy": round(exact_sev / evaluated, 4) if evaluated else 0.0,
            "severity_within_1_tier_accuracy": round(adjacent_sev / evaluated, 4) if evaluated else 0.0,
            "structured_zone_extraction_rate": round(zone_extracted / evaluated, 4) if evaluated else 0.0,
            "mean_latency_ms": round(statistics.mean(latencies), 1) if latencies else 0.0,
            "p95_latency_ms": _p95(latencies),
        },
        "per_class": {
            cls: {
                "english_label": CLASS_META[cls][0],
                "mapped_gt_severity": CLASS_META[cls][1],
                **st,
                "detection_rate": round(st["detected"] / st["total"], 4) if st["total"] else 0.0,
                "exact_severity_rate": round(st["exact_sev"] / st["total"], 4) if st["total"] else 0.0,
            }
            for cls, st in per_class_stats.items()
        },
        "severity_confusion_matrix": {k: dict(v) for k, v in sev_confusion.items()},
        "end_to_end_pipeline_checks": e2e_checks,
        "samples": rows,
    }
    return metrics


def _render_md(m: dict) -> str:
    s = m["metrics"]
    lines = [
        "# VeriClaim — VehiDE Real-Photo Damage Detection Benchmark",
        "",
        f"- **Date (UTC)** : `{m['generated_at_utc']}`",
        f"- **Dataset** : {m['dataset']} ({m['validation_split_size']} images de validation ; split d'entrainement non utilise)",
        f"- **Echantillon stratifie** : {m['sample_size']} photos reelles (7 classes VehiDE, `seed={m['seed']}`)",
        f"- **Modele Vision** : `{m['vision_model']}`",
        "",
        "## 1. Metriques Globales (Detection de Dommages)",
        "",
        "| Metrique | Score |",
        "| --- | ---: |",
        f"| Taux de detection de dommage (Recall) | **{s['damage_detection_recall'] * 100:.1f} %** |",
        f"| Exactitude gravite (3 classes : minor / moderate / severe) | **{s['severity_exact_accuracy'] * 100:.1f} %** |",
        f"| Precision gravite a +/- 1 niveau (ordinale) | **{s['severity_within_1_tier_accuracy'] * 100:.1f} %** |",
        f"| Extraction de zone structuree (`parts.zone_label`) | **{s['structured_zone_extraction_rate'] * 100:.1f} %** |",
        f"| Photos rejetees floues / inconnues (`DEGRADED_LOW_CONFIDENCE`) | {m['blur_or_unknown_flagged']} / {m['evaluated_successfully']} |",
        f"| Erreurs API | {m['api_errors']} |",
        f"| Latence moyenne / p95 par photo | `{s['mean_latency_ms']} ms` / `{s['p95_latency_ms']} ms` |",
        "",
        "## 2. Detail par Classe VehiDE",
        "",
        "| Classe VehiDE | Libelle | Gravite attendue | N | Detecte | Gravite exacte |",
        "| --- | --- | --- | ---: | ---: | ---: |",
    ]
    for cls, st in m["per_class"].items():
        lines.append(
            f"| `{cls}` | {st['english_label']} | `{st['mapped_gt_severity']}` | {st['total']} | "
            f"{st['detected']}/{st['total']} ({st['detection_rate'] * 100:.0f} %) | "
            f"{st['exact_sev']}/{st['total']} ({st['exact_severity_rate'] * 100:.0f} %) |"
        )

    lines.extend([
        "",
        "## 3. Matrice de Confusion Gravite (Attendu -> Predit)",
        "",
        "| Attendu \\ Predit | none | minor | moderate | severe | unknown |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ])
    for gt in ("minor", "moderate", "severe"):
        row = m["severity_confusion_matrix"].get(gt, {})
        lines.append(
            f"| `{gt}` | {row.get('none', 0)} | {row.get('minor', 0)} | {row.get('moderate', 0)} | "
            f"{row.get('severe', 0)} | {row.get('unknown', 0)} |"
        )

    if m["end_to_end_pipeline_checks"]:
        lines.extend([
            "",
            "## 4. Verification End-to-End (`process_claim` sur photos VehiDE reelles)",
            "",
            "| Claim ID | Image VehiDE | Decision | Route | Montant eligible | Citations valides | Mode |",
            "| --- | --- | --- | --- | ---: | --- | --- |",
        ])
        for c in m["end_to_end_pipeline_checks"]:
            lines.append(
                f"| `{c['claim_id']}` | `{c['image']}` | `{c['decision']}` | `{c['route']}` | "
                f"{c['eligible_amount_eur']} | {'PASS' if c['citations_valid'] else 'FAIL'} | `{c['mode']}` |"
            )

    lines.extend([
        "",
        "## 5. Protocole & Limites",
        "",
        "- Echantillon stratifie sur le split de validation `0Val_via_annos.json` uniquement (aucun fine-tuning sur VehiDE).",
        "- Les 7 classes VehiDE sont des types de dommages (pas des labels de gravite natifs) ; la correspondance `tray_son -> minor`, `mop_lom/be_den -> moderate`, `rach/mat_bo_phan/thung/vo_kinh -> severe` est une convention d'evaluation explicite.",
        "- Les images VehiDE restent locales (`data/vehide/` est exclu de Git) ; seules les metriques agregees sont publiees.",
    ])
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run VeriClaim Vision benchmark on VehiDE validation split.")
    parser.add_argument("--per-class", type=int, default=4, help="Validation images per VehiDE class (7 classes).")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for reproducible sampling.")
    parser.add_argument("--model", type=str, default=None, help="Override Gemini model name (e.g. gemini-3.5-flash-lite).")
    args = parser.parse_args()

    metrics = run_vehide_benchmark(per_class=args.per_class, seed=args.seed, model_override=args.model)
    results_dir = ROOT / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    (results_dir / "vehide-benchmark.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")
    (results_dir / "vehide-benchmark.md").write_text(_render_md(metrics), encoding="utf-8")

    s = metrics["metrics"]
    print("=" * 72)
    print(f"VehiDE Validation Benchmark | Model: {metrics['vision_model']} | N={metrics['evaluated_successfully']}/{metrics['sample_size']}")
    print("=" * 72)
    print(f"Damage detection recall         : {s['damage_detection_recall'] * 100:.1f}%")
    print(f"Severity exact accuracy         : {s['severity_exact_accuracy'] * 100:.1f}%")
    print(f"Severity within +/-1 tier       : {s['severity_within_1_tier_accuracy'] * 100:.1f}%")
    print(f"Structured zone extraction rate : {s['structured_zone_extraction_rate'] * 100:.1f}%")
    print(f"Mean / p95 latency              : {s['mean_latency_ms']} ms / {s['p95_latency_ms']} ms")
    print("Saved results/vehide-benchmark.json and results/vehide-benchmark.md")


if __name__ == "__main__":
    main()
