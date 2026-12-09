"""VehiDE VIA-annotation vision evaluator for real vehicle-damage photography."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

import numpy as np

from vericlaim.config import Settings, get_settings
from vericlaim.llm import LiteLLMClient
from vericlaim.schemas import AttachmentRef, ClaimBundle, IncidentInfo, PolicyInfo
from vericlaim.specialists import ImageDamageSpecialist


def _find_vehide_files(vehide_dir: Path) -> tuple[Path | None, Path | None]:
    """Locate VIA annotation JSON and image directory inside data/vehide."""
    anno_candidates = [
        vehide_dir / "0Val_via_annos.json",
        vehide_dir / "0Train_via_annos.json",
    ]
    anno_path = next((p for p in anno_candidates if p.exists()), None)
    if anno_path is None:
        found = sorted(vehide_dir.glob("*via_annos.json"))
        anno_path = found[0] if found else None

    img_candidates = [vehide_dir / "image", vehide_dir / "images", vehide_dir]
    img_dir = next(
        (d for d in img_candidates if d.is_dir() and any(d.glob("*.jpg")) or any(d.glob("*.png"))),
        None,
    )
    return anno_path, img_dir


def _extract_gt_labels(entry: dict[str, Any]) -> set[str]:
    """Extract lowercase region class labels from a VehiDE VIA annotation entry."""
    labels: set[str] = set()
    regions = entry.get("regions", [])
    if isinstance(regions, dict):
        regions = list(regions.values())
    for reg in regions:
        if not isinstance(reg, dict):
            continue
        attrs = reg.get("region_attributes", {})
        if isinstance(attrs, dict):
            for val in attrs.values():
                if isinstance(val, str) and val.strip():
                    labels.add(val.strip().lower())
    return labels


class VehideEvaluator:
    """Benchmarks ImageDamageSpecialist on a local subset of VehiDE VIA annotations."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def evaluate(
        self,
        *,
        vehide_dir: Path | None = None,
        limit: int = 30,
    ) -> dict[str, Any]:
        """Run ImageDamageSpecialist on up to `limit` annotated VehiDE photos."""
        target_dir = vehide_dir or (self.settings.project_root / "data" / "vehide")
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

        raw_annos = json.loads(anno_path.read_text(encoding="utf-8"))
        items = list(raw_annos.values())[:limit]
        specialist = ImageDamageSpecialist(LiteLLMClient(self.settings))

        latencies: list[float] = []
        quality_ok = 0
        damage_detected_hits = 0
        gt_damaged_total = 0
        zone_hits = 0
        total_cost = 0.0
        rows: list[dict[str, Any]] = []

        for entry in items:
            filename = str(entry.get("filename", "")).strip()
            if not filename:
                continue
            img_path = img_dir / filename
            if not img_path.exists():
                continue

            gt_labels = _extract_gt_labels(entry)
            gt_has_damage = bool(gt_labels)
            if gt_has_damage:
                gt_damaged_total += 1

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
            if ev is not None and not res.error_states:
                quality_ok += 1
                pred_damage = bool(ev.attributes.get("damage_detected"))
                if gt_has_damage and pred_damage:
                    damage_detected_hits += 1
                pred_zone = str(ev.attributes.get("zone", "")).lower()
                if gt_labels and any(lbl in pred_zone or pred_zone in lbl for lbl in gt_labels):
                    zone_hits += 1

            rows.append(
                {
                    "filename": filename,
                    "gt_labels": sorted(gt_labels),
                    "quality_ok": ev is not None and not res.error_states,
                    "pred_zone": ev.attributes.get("zone") if ev else None,
                    "pred_severity": ev.attributes.get("severity") if ev else None,
                    "latency_ms": round(elapsed_ms, 2),
                }
            )
            await asyncio.sleep(0)

        evaluated = len(rows)
        return {
            "status": "completed",
            "annotation_file": anno_path.name,
            "images_evaluated": evaluated,
            "quality_pass_rate": round(quality_ok / evaluated if evaluated else 0.0, 4),
            "damage_detection_recall": round(
                damage_detected_hits / gt_damaged_total if gt_damaged_total else 0.0, 4
            ),
            "zone_match_rate": round(zone_hits / gt_damaged_total if gt_damaged_total else 0.0, 4),
            "mean_latency_ms": round(float(np.mean(latencies)) if latencies else 0.0, 2),
            "p95_latency_ms": round(float(np.percentile(latencies, 95)) if latencies else 0.0, 2),
            "total_cost_usd": round(total_cost, 6),
            "samples": rows,
        }
