"""CLI entrypoint for VeriClaim reproducible offline evaluation & benchmarking.

Usage:
    uv run python -m scripts.evaluation.run_evaluation
    uv run python -m scripts.evaluation.run_evaluation --write-claims \\
        --vision-image damaged:<path>:damaged_vehicle:"CC BY-SA 3.0" \\
        --vision-image clean:<path>:clean_vehicle:"Public Domain"

Never modifies organizer datasets, contracts, expected-results.json, or model weights.
Never makes external paid LLM API calls.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .pdf_ocr_eval import evaluate_digital_pdf_extraction, evaluate_scanned_pdf_ocr
from .pipeline_eval import REPO_ROOT, run_synthetic_pipeline_evaluation
from .vision_eval import evaluate_pretrained_vision_model


def _parse_vision_image_arg(raw: str) -> dict[str, str]:
    """Parse ``label|path|expected_kind|source_license`` CLI specification."""
    parts = raw.split("|")
    if len(parts) < 2:
        raise argparse.ArgumentTypeError(
            f"Invalid --vision-image value {raw!r}. "
            "Expected 'label|path|expected_kind|source_license'."
        )
    return {
        "label": parts[0].strip(),
        "path": parts[1].strip(),
        "expected_kind": parts[2].strip() if len(parts) >= 3 and parts[2].strip() else "unlabeled",
        "source_license": (
            parts[3].strip() if len(parts) >= 4 and parts[3].strip() else "unspecified"
        ),
    }


def build_dataset_inventory() -> list[dict[str, Any]]:
    """Build an honest inventory of local datasets/fixtures present in this workspace."""
    vehide_dir = REPO_ROOT / "data" / "vehide"
    vehide_imgs = (
        sum(len(list(vehide_dir.rglob(p))) for p in ("*.jpg", "*.jpeg", "*.png", "*.webp"))
        if vehide_dir.exists()
        else 0
    )
    vehide_annos = len(list(vehide_dir.glob("*.json"))) if vehide_dir.exists() else 0

    return [
        {
            "dataset_name": "data/synthetic-dataset/ (Organizer 4-Case Synthetic Pack)",
            "samples": 4,
            "annotation_availability": "Scenario-level development expectations (expected-results.json)",
            "annotation_format": "JSON (coverage_decision, route, fraud_risk, required_citations)",
            "classes_covered": [
                "covered/low/automatic",
                "undetermined/unknown/human_review",
                "undetermined/high/fraud_review",
                "not_covered/low/automatic (contract mismatch documented)",
            ],
            "suitable_for_quantitative_evaluation": (
                "Partial — suitable for deterministic agreement and citation integrity checks only; "
                "NOT suitable for statistical fraud P/R/F1 or threshold tuning."
            ),
        },
        {
            "dataset_name": "data/sample-claim/ (Organizer Minimal Demo Pack)",
            "samples": 5,
            "annotation_availability": "Illustrative expected-evidence-store.json + known text fields",
            "annotation_format": "JSON + 3 synthetic SVG diagrams + 1 plain-text repair estimate (.txt)",
            "classes_covered": ["collision damage SVG fixtures", "repair_estimate text fields"],
            "suitable_for_quantitative_evaluation": (
                "No — minimal deterministic demonstration and regression fixture only."
            ),
        },
        {
            "dataset_name": "data/vehide/ (VehiDE Kaggle Dataset)",
            "samples": vehide_imgs,
            "annotation_availability": (
                f"{vehide_annos} JSON annotation files locally (README.md only; dataset not downloaded)"
            ),
            "annotation_format": "VIA polygon/region JSON (when downloaded externally)",
            "classes_covered": [],
            "suitable_for_quantitative_evaluation": (
                "Unavailable locally — 0 images and 0 annotations present."
            ),
        },
        {
            "dataset_name": "Controlled Synthetic Digital PDF & Scanned OCR Corpus (generated in-memory/temp)",
            "samples": 16,
            "annotation_availability": (
                "Exact known ground-truth reference strings and expected structured fields "
                "(4 positive digital + 5 negative digital + 4 positive scanned OCR + 3 negative OCR)"
            ),
            "annotation_format": "Programmatic reference strings + expected field dicts",
            "classes_covered": [
                "repair_estimate (FR, EN, bilingual, multi-page, pipe table, partial/missing fields)",
                "error cases (corrupt, empty, 0-page, encrypted, unsupported, OCR disabled/failed)",
            ],
            "suitable_for_quantitative_evaluation": (
                "Controlled synthetic evaluation only (exact CER/WER & field match on clean renders); "
                "NOT representative of noisy/skewed/handwritten real-world scans."
            ),
        },
    ]


def run_all_evaluations(
    *,
    pipeline_repeats: int = 10,
    pdf_repeats: int = 5,
    ocr_repeats: int = 3,
    vision_warm_repeats: int = 5,
    vision_images: list[dict[str, str]] | None = None,
    write_claims: bool = False,
    output_json_path: Path | None = None,
) -> dict[str, Any]:
    """Run all offline evaluation suites and return the combined machine-readable payload."""
    pipeline_eval = run_synthetic_pipeline_evaluation(
        repeats=pipeline_repeats,
        write_claim_outputs=write_claims,
    )
    digital_pdf_eval = evaluate_digital_pdf_extraction(repeats=pdf_repeats)
    scanned_ocr_eval = evaluate_scanned_pdf_ocr(repeats=ocr_repeats)
    vision_eval = evaluate_pretrained_vision_model(
        image_specs=vision_images,
        warm_repeats=vision_warm_repeats,
    )

    payload: dict[str, Any] = {
        "schema_version": "1.0.0",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "methodology_notes": {
            "external_llm_calls": "None (deterministic local offline execution only).",
            "external_llm_cost": {
                "status": "not_evaluated",
                "reason": (
                    "No paid external LLM calls were executed during this evaluation; "
                    "live cost per claim depends on provider pricing and token volume."
                ),
            },
            "thresholds_modified": False,
            "organizer_files_modified": False,
        },
        "dataset_inventory": build_dataset_inventory(),
        "synthetic_claims_pipeline": pipeline_eval,
        "digital_pdf_extraction": digital_pdf_eval,
        "scanned_pdf_ocr": scanned_ocr_eval,
        "vision_model": vision_eval,
    }

    if output_json_path is not None:
        output_json_path.parent.mkdir(parents=True, exist_ok=True)
        output_json_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run VeriClaim reproducible offline evaluation and write evaluation-metrics.json."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT / "results" / "evaluation-metrics.json",
        help="Destination path for machine-readable evaluation metrics JSON.",
    )
    parser.add_argument("--pipeline-repeats", type=int, default=10)
    parser.add_argument("--pdf-repeats", type=int, default=5)
    parser.add_argument("--ocr-repeats", type=int, default=3)
    parser.add_argument("--vision-warm-repeats", type=int, default=5)
    parser.add_argument(
        "--vision-image",
        action="append",
        type=_parse_vision_image_arg,
        default=[],
        help="Optional local raster image spec: 'label|path|expected_kind|source_license'.",
    )
    parser.add_argument(
        "--write-claims",
        action="store_true",
        help="Also refresh results/claims/CLM-SYN-*.json and results/example-decision.json.",
    )
    args = parser.parse_args(argv)

    payload = run_all_evaluations(
        pipeline_repeats=args.pipeline_repeats,
        pdf_repeats=args.pdf_repeats,
        ocr_repeats=args.ocr_repeats,
        vision_warm_repeats=args.vision_warm_repeats,
        vision_images=args.vision_image,
        write_claims=args.write_claims,
        output_json_path=args.output,
    )

    pipe = payload["synthetic_claims_pipeline"]
    cit = pipe["citation_integrity_totals"]
    dig = payload["digital_pdf_extraction"]
    ocr = payload["scanned_pdf_ocr"]
    vis = payload["vision_model"]

    print(f"Wrote metrics JSON to: {args.output}")
    print(
        "Synthetic 4-claim agreement: "
        f"coverage={pipe['agreement_summary']['coverage_decision']['matches']}/4, "
        f"fraud={pipe['agreement_summary']['fraud_risk_band']['matches']}/4, "
        f"route={pipe['agreement_summary']['final_route']['matches']}/4"
    )
    print(
        "Citation integrity: "
        f"evidence_valid={cit['evidence_citations_valid']}/{cit['evidence_citations_total']} "
        f"(invalid={cit['evidence_citations_invalid']}), "
        f"clause_valid={cit['clause_citations_valid']}/{cit['clause_citations_total']} "
        f"(invalid={cit['clause_citations_invalid']})"
    )
    print(
        "Digital PDF fields: "
        f"{dig['aggregate_field_extraction']['matched']}/{dig['aggregate_field_extraction']['total']}"
    )
    if ocr.get("ocr_available"):
        corp = ocr["corpus_transcription_metrics"]
        print(
            "Controlled synthetic OCR: "
            f"CER={corp['cer']} ({corp['cer_edit_distance']}/{corp['cer_reference_chars']}), "
            f"WER={corp['wer']} ({corp['wer_edit_distance']}/{corp['wer_reference_words']}), "
            f"fields={ocr['aggregate_field_extraction']['matched']}/{ocr['aggregate_field_extraction']['total']}"
        )
    print(
        "Vision GT status: "
        f"{vis['quantitative_ground_truth_evaluation']['status']} | "
        f"Local smoke executed: {vis['local_smoke_benchmark']['executed']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
