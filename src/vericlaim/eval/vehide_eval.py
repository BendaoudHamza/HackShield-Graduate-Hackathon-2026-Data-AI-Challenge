"""VehiDE VIA-annotation and clean negative-control evaluator for ImageDamageSpecialist."""

from __future__ import annotations

import asyncio
import json
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from sklearn.model_selection import train_test_split

from vericlaim.config import Settings, get_settings
from vericlaim.llm import LiteLLMClient
from vericlaim.schemas import AttachmentRef, ClaimBundle, IncidentInfo, PolicyInfo
from vericlaim.specialists import ImageDamageSpecialist

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def _dir_has_images(directory: Path) -> bool:
    if not directory.is_dir():
        return False
    return any(p.is_file() and p.suffix.lower() in IMAGE_EXTS for p in directory.iterdir())


def _find_vehide_files(vehide_dir: Path) -> tuple[Path | None, Path | None]:
    """Locate VIA annotation JSON and image directory inside a VehiDE directory."""
    anno_candidates = [
        vehide_dir / "0Val_via_annos.json",
        vehide_dir / "0Train_via_annos.json",
    ]
    anno_path = next((p for p in anno_candidates if p.exists()), None)
    if anno_path is None:
        found = sorted(vehide_dir.glob("*via_annos.json"))
        anno_path = found[0] if found else None

    img_candidates = [
        vehide_dir / "validation" / "validation",
        vehide_dir / "image" / "image",
        vehide_dir / "validation",
        vehide_dir / "image",
        vehide_dir / "images",
        vehide_dir,
    ]
    img_dir = next((d for d in img_candidates if _dir_has_images(d)), None)
    return anno_path, img_dir


def _load_aliases(settings: Settings) -> dict[str, str]:
    map_path = settings.vision_model_dir / "class_mapping.json"
    if not map_path.exists():
        return {}
    raw = json.loads(map_path.read_text(encoding="utf-8"))
    return {
        str(k).strip().lower(): str(v).strip().lower()
        for k, v in (raw.get("raw_label_aliases") or {}).items()
    }


def _extract_gt_labels(entry: dict[str, Any], aliases: dict[str, str] | None = None) -> set[str]:
    """Extract normalized class/attribute labels from VehiDE or standard VIA JSON entries."""
    labels: set[str] = set()
    regions = entry.get("regions", [])
    if isinstance(regions, dict):
        regions = list(regions.values())
    alias_map = aliases or {}

    for reg in regions:
        if not isinstance(reg, dict):
            continue
        attrs = reg.get("region_attributes")
        if isinstance(attrs, dict):
            for val in attrs.values():
                if isinstance(val, str) and val.strip():
                    low = val.strip().lower()
                    labels.add(alias_map.get(low, low))
            continue

        # Support VehiDE flat region schema (class / damage / name / label)
        for key in ("class", "damage", "name", "label", "type", "category", "identity"):
            val = reg.get(key)
            if isinstance(val, str) and val.strip():
                low = val.strip().lower()
                if low not in {"polygon", "rect", "ellipse", "circle", "polyline"}:
                    labels.add(alias_map.get(low, low))
                    break
    return labels


def _render_vehide_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# VeriClaim — VehiDE & Clean-Vehicle Vision Benchmark",
        "",
        f"- **Split:** `{report.get('split', 'all')}` (`limit={report.get('limit')}`)",
        f"- **Annotation File:** `{report.get('annotation_file')}`",
        f"- **Images Evaluated:** `{report.get('images_evaluated')}`",
        f"- **Quality Pass Rate:** `{report.get('quality_pass_rate')}`",
        f"- **Image Damage Recall:** `{report.get('damage_detection_recall')}`",
        (
            "- **Confirmed Triage Recall (Auto-eligible):** "
            f"`{report.get('confirmed_damage_rate')}`"
        ),
        (
            f"- **Mean CPU Latency (ms):** `{report.get('mean_latency_ms')}` "
            f"(P95 `{report.get('p95_latency_ms')}`)"
        ),
        f"- **Mean Damage Area (%):** `{report.get('mean_damage_area_pct')}`",
        "",
        "## Triage Tier & Severity Breakdown",
        f"- **Triage tiers:** `{report.get('triage_counts')}`",
        f"- **Severity distribution:** `{report.get('severity_counts')}`",
        "",
        "## Image-Level Per-Class Presence Metrics",
        "",
        "| Class | GT Images | Pred Images | TP | FP | FN | Precision | Recall | F1 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for cname, m in (report.get("class_metrics") or {}).items():
        lines.append(
            f"| `{cname}` | {m['gt_images']} | {m['pred_images']} | {m['tp']} | "
            f"{m['fp']} | {m['fn']} | {m['precision']:.4f} | {m['recall']:.4f} | {m['f1']:.4f} |"
        )

    neg = report.get("negative_controls") or {}
    if neg:
        lines.extend(
            [
                "",
                "## Undamaged Negative Controls (Specificity Audit)",
                "",
                f"- **Status:** `{neg.get('status')}`",
                f"- **Images Evaluated:** `{neg.get('images_evaluated', 0)}`",
                (
                    "- **Any-Detection False Positive Images:** "
                    f"`{neg.get('false_positive_images', 0)}` "
                    f"(FPR `{neg.get('false_positive_rate')}`, "
                    f"Specificity `{neg.get('specificity')}`)"
                ),
                (
                    "- **Weak-Only Escalated (Safe HUMAN_REVIEW):** "
                    f"`{neg.get('weak_escalated_images', 0)}`"
                ),
                (
                    "- **Confirmed False Auto-Pay Risk Images:** "
                    f"`{neg.get('confirmed_false_auto_images', 0)}` "
                    f"(Rate `{neg.get('confirmed_false_auto_rate')}`)"
                ),
            ]
        )
    return "\n".join(lines) + "\n"


class VehideEvaluator:
    """Benchmarks ImageDamageSpecialist on VehiDE VIA annotations and clean negative controls."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def _resolve_target_dir(self, vehide_dir: Path | None) -> Path:
        if vehide_dir is not None:
            return vehide_dir
        primary = self.settings.project_root / "data" / "vehide"
        anno, img_dir = _find_vehide_files(primary)
        if anno is not None and img_dir is not None:
            return primary
        return self.settings.vehide_dataset_dir

    async def evaluate(
        self,
        *,
        vehide_dir: Path | None = None,
        limit: int = 30,
        split: str = "test",
        negative_dir: Path | None = None,
        include_negative_controls: bool = False,
        export_artifacts: bool = False,
    ) -> dict[str, Any]:
        """Run ImageDamageSpecialist on up to `limit` VehiDE photos (+ optional negatives)."""
        target_dir = self._resolve_target_dir(vehide_dir)
        anno_path, img_dir = _find_vehide_files(target_dir)

        if anno_path is None or img_dir is None:
            return {
                "status": "not_downloaded",
                "vehide_dir": str(target_dir),
                "message": (
                    "VehiDE images/annotations non trouvees localement. "
                    "Voir data/vehide/README.md pour telecharger via Kaggle."
                ),
                "images_evaluated": 0,
            }

        aliases = _load_aliases(self.settings)
        raw_annos = json.loads(anno_path.read_text(encoding="utf-8"))
        entries_dict = (
            raw_annos["_via_img_metadata"]
            if isinstance(raw_annos.get("_via_img_metadata"), dict)
            else raw_annos
        )

        # Resolve existing images deterministically before splitting/limiting
        resolved_entries: list[tuple[str, Path, set[str]]] = []
        seen_paths: set[Path] = set()
        for key, entry in entries_dict.items():
            if not isinstance(entry, dict):
                continue
            raw_fname = str(entry.get("filename") or entry.get("name") or key).strip()
            if not raw_fname:
                continue
            cand = (img_dir / Path(raw_fname).name).resolve()
            if not cand.exists() or cand in seen_paths:
                continue
            seen_paths.add(cand)
            gt_labels = _extract_gt_labels(entry, aliases)
            resolved_entries.append((cand.name, cand, gt_labels))

        if len(resolved_entries) >= 50 and split in {"val", "test"}:
            def _pixel_valid(item: tuple[str, Path, set[str]]) -> bool:
                try:
                    with Image.open(item[1]) as im:
                        im.load()
                        w, h = im.size
                    return w > 0 and h > 0
                except Exception:
                    return False

            with ThreadPoolExecutor(max_workers=8) as pool:
                pixel_ok = list(pool.map(_pixel_valid, resolved_entries))
            clean_entries = [
                item for item, ok in zip(resolved_entries, pixel_ok, strict=True) if ok
            ]
            strat = [sorted(lbls)[0] if lbls else "non_damage" for _, _, lbls in clean_entries]
            val_part, test_part = train_test_split(
                clean_entries,
                test_size=0.5,
                random_state=42,
                stratify=strat,
            )
            selected = list(val_part if split == "val" else test_part)
        else:
            selected = resolved_entries

        if limit > 0:
            selected = selected[:limit]

        specialist = ImageDamageSpecialist(
            LiteLLMClient(self.settings),
            settings=self.settings,
        )

        latencies: list[float] = []
        quality_ok = 0
        damage_detected_hits = 0
        confirmed_hits = 0
        gt_damaged_total = 0
        zone_hits = 0
        total_cost = 0.0
        area_pcts: list[float] = []
        triage_counts: Counter[str] = Counter()
        severity_counts: Counter[str] = Counter()
        cls_tp: Counter[str] = Counter()
        cls_fp: Counter[str] = Counter()
        cls_fn: Counter[str] = Counter()
        gt_cls_counts: Counter[str] = Counter()
        pred_cls_counts: Counter[str] = Counter()
        rows: list[dict[str, Any]] = []

        for filename, img_path, gt_labels in selected:
            gt_has_damage = bool(gt_labels)
            if gt_has_damage:
                gt_damaged_total += 1
            for g in gt_labels:
                gt_cls_counts[g] += 1

            bundle = ClaimBundle(
                claim_id=f"CLM-VEHIDE-{img_path.stem[:16]}",
                estimated_amount_eur=1500.0,
                incident=IncidentInfo(date="2026-11-17", incident_type="collision"),
                policy=PolicyInfo(policy_id="POL-VEHIDE", coverage=["collision_damage"]),
                attachments=[AttachmentRef(declared_type="image", path=img_path, label=filename)],
            )
            t0 = time.perf_counter()
            res = await specialist.extract(bundle)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            latencies.append(elapsed_ms)
            total_cost += sum(t.cost_usd for t in res.telemetry)

            ev = res.evidences[0] if res.evidences else None
            pred_classes: set[str] = set()
            if ev is not None and not res.error_states:
                quality_ok += 1
                pred_damage = bool(ev.attributes.get("damage_detected"))
                tier = str(ev.attributes.get("support_tier") or "undetermined")
                sev = str(ev.attributes.get("severity") or "undetermined")
                triage_counts[tier] += 1
                severity_counts[sev] += 1
                if isinstance(ev.attributes.get("total_damage_area_pct"), (int, float)):
                    area_pcts.append(float(ev.attributes["total_damage_area_pct"]))
                pred_classes = {
                    str(c).lower() for c in (ev.attributes.get("damage_classes") or [])
                }

                if gt_has_damage and pred_damage:
                    damage_detected_hits += 1
                    if tier in {"confirmed", "hybrid_vlm_confirmed"}:
                        confirmed_hits += 1
                pred_zone = str(ev.attributes.get("zone", "")).lower()
                if gt_labels and (
                    any(lbl in pred_zone or pred_zone in lbl for lbl in gt_labels if pred_zone)
                    or bool(gt_labels & pred_classes)
                ):
                    zone_hits += 1
            else:
                triage_counts["error"] += 1

            for p_cls in pred_classes:
                pred_cls_counts[p_cls] += 1
            for cname in gt_labels | pred_classes:
                in_gt = cname in gt_labels
                in_pred = cname in pred_classes
                if in_gt and in_pred:
                    cls_tp[cname] += 1
                elif in_pred and not in_gt:
                    cls_fp[cname] += 1
                elif in_gt and not in_pred:
                    cls_fn[cname] += 1

            rows.append(
                {
                    "filename": filename,
                    "gt_labels": sorted(gt_labels),
                    "pred_classes": sorted(pred_classes),
                    "support_tier": ev.attributes.get("support_tier") if ev else None,
                    "total_damage_area_pct": (
                        ev.attributes.get("total_damage_area_pct") if ev else None
                    ),
                    "quality_ok": ev is not None and not res.error_states,
                    "pred_zone": ev.attributes.get("zone") if ev else None,
                    "pred_severity": ev.attributes.get("severity") if ev else None,
                    "latency_ms": round(elapsed_ms, 2),
                }
            )
            await asyncio.sleep(0)

        canonical_names = [
            "broken_glass",
            "lost_parts",
            "broken_lights",
            "punctured",
            "dent",
            "torn",
            "scratch",
        ]
        all_eval_classes = canonical_names + sorted(
            (set(gt_cls_counts) | set(pred_cls_counts)) - set(canonical_names)
        )
        class_metrics: dict[str, dict[str, Any]] = {}
        for cname in all_eval_classes:
            if gt_cls_counts[cname] == 0 and pred_cls_counts[cname] == 0:
                continue
            tp_c, fp_c, fn_c = cls_tp[cname], cls_fp[cname], cls_fn[cname]
            p_c = tp_c / (tp_c + fp_c) if (tp_c + fp_c) > 0 else 1.0
            r_c = tp_c / (tp_c + fn_c) if (tp_c + fn_c) > 0 else 0.0
            f1_c = 2 * p_c * r_c / (p_c + r_c) if (p_c + r_c) > 0 else 0.0
            class_metrics[cname] = {
                "gt_images": gt_cls_counts[cname],
                "pred_images": pred_cls_counts[cname],
                "tp": tp_c,
                "fp": fp_c,
                "fn": fn_c,
                "precision": round(p_c, 4),
                "recall": round(r_c, 4),
                "f1": round(f1_c, 4),
            }

        neg_summary: dict[str, Any] = {}
        if include_negative_controls:
            neg_target = negative_dir or self.settings.negative_controls_dir
            all_neg = (
                sorted(
                    p
                    for p in neg_target.iterdir()
                    if p.is_file() and p.suffix.lower() in IMAGE_EXTS
                )
                if neg_target.is_dir()
                else []
            )
            if split == "test" and len(all_neg) >= 4:
                neg_files = all_neg[len(all_neg) // 2 :]
            elif split == "val" and len(all_neg) >= 4:
                neg_files = all_neg[: len(all_neg) // 2]
            else:
                neg_files = all_neg

            if neg_files:
                neg_fp = 0
                neg_weak = 0
                neg_confirmed_auto = 0
                neg_lat: list[float] = []
                neg_rows: list[dict[str, Any]] = []
                for np_img in neg_files:
                    b_neg = ClaimBundle(
                        claim_id=f"CLM-NEG-{np_img.stem[:16]}",
                        estimated_amount_eur=1500.0,
                        incident=IncidentInfo(date="2026-11-17", incident_type="collision"),
                        policy=PolicyInfo(policy_id="POL-NEG", coverage=["collision_damage"]),
                        attachments=[
                            AttachmentRef(declared_type="image", path=np_img, label=np_img.name)
                        ],
                    )
                    t0 = time.perf_counter()
                    r_neg = await specialist.extract(b_neg)
                    neg_lat.append((time.perf_counter() - t0) * 1000.0)
                    ev_n = r_neg.evidences[0] if r_neg.evidences else None
                    detected = bool(ev_n and ev_n.attributes.get("damage_detected"))
                    tier_n = str(ev_n.attributes.get("support_tier") or "") if ev_n else ""
                    if detected:
                        neg_fp += 1
                        if tier_n == "weak":
                            neg_weak += 1
                        if tier_n == "confirmed" and not ev_n.attributes.get(  # type: ignore[union-attr]
                            "requires_vision_confirmation"
                        ):
                            neg_confirmed_auto += 1
                    neg_rows.append(
                        {
                            "filename": np_img.name,
                            "damage_detected": detected,
                            "support_tier": tier_n,
                            "damage_classes": (
                                ev_n.attributes.get("damage_classes") if ev_n else []
                            ),
                        }
                    )
                n_neg = len(neg_files)
                fpr = neg_fp / n_neg
                neg_summary = {
                    "status": "completed",
                    "negative_dir": str(neg_target),
                    "split": split,
                    "images_evaluated": n_neg,
                    "false_positive_images": neg_fp,
                    "weak_escalated_images": neg_weak,
                    "confirmed_false_auto_images": neg_confirmed_auto,
                    "false_positive_rate": round(fpr, 4),
                    "specificity": round(1.0 - fpr, 4),
                    "confirmed_false_auto_rate": round(neg_confirmed_auto / n_neg, 4),
                    "mean_latency_ms": round(float(np.mean(neg_lat)), 2),
                    "samples": neg_rows,
                }
            else:
                neg_summary = {
                    "status": "not_provided",
                    "negative_dir": str(neg_target),
                    "images_evaluated": 0,
                }

        evaluated = len(rows)
        report: dict[str, Any] = {
            "status": "completed",
            "annotation_file": anno_path.name,
            "split": split,
            "limit": limit,
            "images_evaluated": evaluated,
            "quality_pass_rate": round(quality_ok / evaluated if evaluated else 0.0, 4),
            "damage_detection_recall": round(
                damage_detected_hits / gt_damaged_total if gt_damaged_total else 0.0, 4
            ),
            "confirmed_damage_rate": round(
                confirmed_hits / gt_damaged_total if gt_damaged_total else 0.0, 4
            ),
            "zone_match_rate": round(zone_hits / gt_damaged_total if gt_damaged_total else 0.0, 4),
            "mean_damage_area_pct": round(float(np.mean(area_pcts)) if area_pcts else 0.0, 2),
            "triage_counts": dict(triage_counts),
            "severity_counts": dict(severity_counts),
            "class_metrics": class_metrics,
            "mean_latency_ms": round(float(np.mean(latencies)) if latencies else 0.0, 2),
            "p95_latency_ms": round(float(np.percentile(latencies, 95)) if latencies else 0.0, 2),
            "total_cost_usd": round(total_cost, 6),
            "negative_controls": neg_summary,
            "samples": rows[:100] if export_artifacts else rows,
        }

        if export_artifacts:
            self.settings.results_dir.mkdir(parents=True, exist_ok=True)
            out_json = self.settings.results_dir / "vision_eval_report.json"
            out_md = self.settings.results_dir / "vision_eval_report.md"
            out_json.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
            out_md.write_text(_render_vehide_markdown(report), encoding="utf-8")

        return report
