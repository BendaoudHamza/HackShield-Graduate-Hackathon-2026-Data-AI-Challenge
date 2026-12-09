"""LLMOps JSONL telemetry logger and ReportLab PDF summary generator."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.pdfgen import canvas

from vericlaim.config import get_settings
from vericlaim.schemas.decision import PipelineResult


class TelemetryLogger:
    """Appends structured per-claim execution telemetry to results/telemetry.jsonl."""

    def __init__(self, log_path: Path | None = None) -> None:
        self.log_path = log_path or get_settings().telemetry_path
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def log_run(self, result: PipelineResult) -> None:
        """Write one JSON line summarizing latency, cost, retries, and errors."""
        entry = {
            "timestamp": datetime.now(UTC).isoformat(),
            "claim_id": result.claim_id,
            "decision": result.decision.decision.value,
            "route": result.decision.route.value,
            "fraud_score": result.decision.fraud_score,
            "citations_valid": result.citation_validation.valid
            if result.citation_validation
            else False,
            "schema_retries": result.schema_retries,
            "error_states": [e.value for e in result.error_states],
            "total_latency_ms": round(result.total_latency_ms, 2),
            "total_cost_usd": round(result.total_cost_usd, 6),
            "stages": [s.model_dump(mode="json") for s in result.stage_telemetry],
        }
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


def export_eval_pdf(report: dict[str, Any], output_pdf: Path) -> Path:
    """Render a concise PDF summary of benchmark metrics, threshold sensitivity, and RAG."""
    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    pdf = canvas.Canvas(str(output_pdf), pagesize=A4)
    _, height = A4
    y = height - 2.0 * cm

    def draw_line(
        text: str,
        *,
        bold: bool = False,
        size: float = 10.0,
        gap: float = 14.0,
    ) -> None:
        nonlocal y
        if y < 2.0 * cm:
            pdf.showPage()
            y = height - 2.0 * cm
        pdf.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        pdf.drawString(2.0 * cm, y, text[:108])
        y -= gap

    draw_line("VeriClaim v2.0 - Team Nexora-Ai Evaluation Report", bold=True, size=14, gap=22)
    draw_line(
        f"Mode: {report.get('mode', '')} | Generated: {report.get('generated_at', '')}",
        size=9,
        gap=18,
    )

    summary = report.get("summary", {})
    draw_line("1. Key Benchmark Metrics", bold=True, size=12, gap=16)
    for key, val in summary.items():
        draw_line(f"  - {key}: {val}")

    y -= 6
    draw_line("2. Fraud Confusion Matrix (Default Threshold 0.55)", bold=True, size=12, gap=16)
    cm_dict = report.get("fraud_confusion_matrix", {})
    draw_line(
        f"  TP={cm_dict.get('tp', 0)}  FP={cm_dict.get('fp', 0)}  "
        f"FN={cm_dict.get('fn', 0)}  TN={cm_dict.get('tn', 0)}"
    )

    thresholds = report.get("threshold_sensitivity", [])
    if thresholds:
        y -= 6
        draw_line("3. Threshold Sensitivity (0.40 / 0.55 / 0.70)", bold=True, size=12, gap=16)
        for row in thresholds:
            draw_line(
                f"  - thr={row.get('threshold'):.2f}: P={row.get('precision'):.3f}, "
                f"R={row.get('recall'):.3f}, F1={row.get('f1'):.3f}, "
                f"FP={row.get('fp')}, FN={row.get('fn')}, "
                f"fraud_rate={row.get('fraud_review_rate'):.3f}",
                size=9,
                gap=12,
            )

    field_metrics = report.get("field_extraction_metrics", {})
    if field_metrics:
        y -= 6
        draw_line("4. Field-Level Extraction Accuracy", bold=True, size=12, gap=16)
        for fname, finfo in field_metrics.items():
            draw_line(
                f"  - {fname}: exact_acc={finfo.get('exact_match_accuracy'):.3f}, "
                f"P={finfo.get('precision'):.3f}, R={finfo.get('recall'):.3f} "
                f"(n={finfo.get('evaluated')})",
                size=9,
                gap=12,
            )

    rag = report.get("rag_benchmark", {})
    if rag:
        y -= 6
        draw_line("5. Scaled 25-Clause Policy RAG Benchmark (top_k=4)", bold=True, size=12, gap=16)
        draw_line(
            f"  - clauses={rag.get('total_clauses')}, queries={rag.get('queries_evaluated')}, "
            f"Recall@4={rag.get('recall_at_4')}, Precision@4={rag.get('precision_at_4')}, "
            f"MRR={rag.get('mrr')}",
            size=9,
            gap=12,
        )

    y -= 6
    draw_line("6. Per-Stage Performance & Errors", bold=True, size=12, gap=16)
    for st_name, st_info in report.get("stage_breakdown", {}).items():
        draw_line(
            f"  - {st_name}: runs={st_info.get('runs')}, err={st_info.get('errors')}, "
            f"mean={st_info.get('mean_latency_ms')}ms, p95={st_info.get('p95_latency_ms')}ms",
            size=9,
            gap=12,
        )

    y -= 6
    draw_line("7. Per-Case Outcomes", bold=True, size=12, gap=16)
    for case in report.get("cases", []):
        line = (
            f"  [{case.get('suite')}] {case.get('claim_id')}: "
            f"dec={case.get('actual_decision')} (exp={case.get('expected_decision')}), "
            f"route={case.get('actual_route')} (exp={case.get('expected_route')}), "
            f"score={case.get('fraud_score')}, cit={case.get('citations_valid')}"
        )
        draw_line(line, size=8.0, gap=11)

    limits = report.get("known_limits", [])
    if limits:
        y -= 6
        draw_line("8. Known Limits", bold=True, size=12, gap=16)
        for lim in limits:
            draw_line(f"  - {lim}", size=8.5, gap=12)

    pdf.save()
    return output_pdf


def export_eval_markdown(report: dict[str, Any], output_md: Path) -> Path:
    """Render a detailed Markdown evaluation report matching RESULTS_EXPECTATIONS.md."""
    output_md.parent.mkdir(parents=True, exist_ok=True)
    summary = report.get("summary", {})
    cm_dict = report.get("fraud_confusion_matrix", {})
    lines = [
        "# VeriClaim v2.0 — Evaluation & LLMOps Benchmark Report",
        "",
        "- **Team:** Nexora-Ai",
        f"- **Mode:** `{report.get('mode', '')}`",
        f"- **Generated:** `{report.get('generated_at', '')}`",
        "",
        "## 1. Summary Metrics",
        "",
        "| Metric | Value |",
        "| --- | --- |",
    ]
    for key, val in summary.items():
        lines.append(f"| `{key}` | `{val}` |")

    lines.extend(
        [
            "",
            "## 2. Fraud Confusion Matrix (Threshold = 0.55)",
            "",
            "| TP | FP | FN | TN |",
            "| ---: | ---: | ---: | ---: |",
            (
                f"| {cm_dict.get('tp', 0)} | {cm_dict.get('fp', 0)} "
                f"| {cm_dict.get('fn', 0)} | {cm_dict.get('tn', 0)} |"
            ),
        ]
    )

    thresholds = report.get("threshold_sensitivity", [])
    if thresholds:
        lines.extend(
            [
                "",
                "## 3. Threshold Sensitivity Analysis (0.40 vs 0.55 vs 0.70)",
                "",
                "| Threshold | TP | FP | FN | TN | Precision | Recall | F1 | Fraud Review Rate |",
                "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for row in thresholds:
            lines.append(
                f"| {row['threshold']:.2f} | {row['tp']} | {row['fp']} | {row['fn']} | "
                f"{row['tn']} | {row['precision']:.4f} | {row['recall']:.4f} | "
                f"{row['f1']:.4f} | {row['fraud_review_rate']:.4f} |"
            )

    field_metrics = report.get("field_extraction_metrics", {})
    if field_metrics:
        lines.extend(
            [
                "",
                "## 4. Field-Level Extraction Accuracy",
                "",
                "| Field | Evaluated | Exact Match Acc | Precision | Recall | TP | FP | FN | TN |",
                "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for fname, finfo in field_metrics.items():
            lines.append(
                f"| `{fname}` | {finfo['evaluated']} | {finfo['exact_match_accuracy']:.4f} | "
                f"{finfo['precision']:.4f} | {finfo['recall']:.4f} | {finfo['tp']} | "
                f"{finfo['fp']} | {finfo['fn']} | {finfo['tn']} |"
            )

    rag = report.get("rag_benchmark", {})
    if rag:
        lines.extend(
            [
                "",
                "## 5. Scaled 25-Clause Policy RAG Benchmark (`top_k=4`)",
                "",
                f"- **Total Clauses:** {rag.get('total_clauses')}",
                f"- **Queries Evaluated:** {rag.get('queries_evaluated')}",
                f"- **Recall@4:** `{rag.get('recall_at_4')}`",
                f"- **Precision@4:** `{rag.get('precision_at_4')}`",
                f"- **Hit Rate@4:** `{rag.get('hit_rate_at_4')}`",
                f"- **MRR:** `{rag.get('mrr')}`",
            ]
        )

    lines.extend(
        [
            "",
            "## 6. Per-Stage Performance & Cost",
            "",
            "| Stage | Runs | Errors | Error Rate | LLM Calls | Mean ms | P95 ms |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for st_name, st_info in report.get("stage_breakdown", {}).items():
        lines.append(
            f"| `{st_name}` | {st_info['runs']} | {st_info['errors']} | "
            f"{st_info['error_rate']:.4f} | {st_info['llm_calls']} | "
            f"{st_info['mean_latency_ms']} | {st_info['p95_latency_ms']} |"
        )

    lines.extend(
        [
            "",
            "## 7. Case-by-Case Benchmark Outcomes",
            "",
            (
                "| Suite | Claim ID | Exp Dec | Act Dec | Exp Route | Act Route | "
                "Exp Fraud | Act Fraud | Score | Cit | OCR |"
            ),
            "| --- | --- | --- | --- | --- | --- | --- | --- | ---: | :---: | :---: |",
        ]
    )
    for c in report.get("cases", []):
        lines.append(
            f"| {c['suite']} | `{c['claim_id']}` | {c['expected_decision']} | "
            f"{c['actual_decision']} | {c['expected_route']} | {c['actual_route']} | "
            f"{c['expected_fraud_risk']} | {c['actual_fraud_risk']} | {c['fraud_score']:.2f} | "
            f"{'PASS' if c['citations_valid'] else 'FAIL'} | "
            f"{c.get('pdf_extraction_method') or '-'} |"
        )

    limits = report.get("known_limits", [])
    if limits:
        lines.extend(["", "## 8. Known Limits", ""])
        for lim in limits:
            lines.append(f"- {lim}")

    output_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return output_md
