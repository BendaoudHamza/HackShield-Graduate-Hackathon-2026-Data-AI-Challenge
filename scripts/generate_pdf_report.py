"""Generate the 13-section Hackathon PDF Submission Report for Squad `leekan`."""

from __future__ import annotations

import json
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Registered team "leekan"
TEAM_MEMBERS = [
    ("Salah Eddine Bat", "salahbat123@gmail.com"),
    ("Zakaria Akrab", "youzak100@gmail.com"),
]


_CELL = ParagraphStyle("Cell", fontName="Helvetica", fontSize=8.3, leading=10.2, textColor=colors.HexColor("#1e293b"))
_HEAD = ParagraphStyle("Head", parent=_CELL, fontName="Helvetica-Bold", textColor=colors.white)


def _make_table(rows: list[list[str]], col_widths: list[float] | None = None) -> Table:
    """Table whose cells wrap: every string becomes a Paragraph (header row in white bold)."""
    wrapped = [
        [Paragraph(str(cell).replace("&", "&amp;").replace("\n", "<br/>"), _HEAD if i == 0 else _CELL) for cell in row]
        for i, row in enumerate(rows)
    ]
    tbl = Table(wrapped, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
                ("TOPPADDING", (0, 0), (-1, 0), 6),
                ("BACKGROUND", (0, 1), (-1, -1), colors.HexColor("#f8fafc")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f1f5f9")]),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return tbl


def build_report(output_pdf: Path | None = None) -> Path:
    summary_path = PROJECT_ROOT / "results" / "evaluation-summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    comb = summary["combined_metrics"]
    off = summary["official_metrics"]
    veh = summary.get("vehide_heldout_metrics") or comb
    fm = comb["fraud_metrics"]

    out_path = output_pdf or (PROJECT_ROOT / "docs" / "VeriClaim_Squad_leekan_Report.pdf")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    doc = SimpleDocTemplate(
        str(out_path),
        pagesize=A4,
        leftMargin=1.8 * cm,
        rightMargin=1.8 * cm,
        topMargin=1.8 * cm,
        bottomMargin=1.8 * cm,
        title="VeriClaim Technical Report — Squad leekan",
        author="Squad leekan",
    )

    styles = getSampleStyleSheet()
    h1 = ParagraphStyle(
        "TitleMain",
        parent=styles["Title"],
        fontSize=17,
        leading=21,
        textColor=colors.HexColor("#0f172a"),
        spaceAfter=4,
    )
    sub = ParagraphStyle(
        "SubTitle",
        parent=styles["Normal"],
        fontSize=9.5,
        textColor=colors.HexColor("#475569"),
        spaceAfter=12,
    )
    h2 = ParagraphStyle(
        "SectionHeading",
        parent=styles["Heading2"],
        fontSize=11.5,
        leading=15,
        textColor=colors.HexColor("#0369a1"),
        spaceBefore=10,
        spaceAfter=4,
    )
    body = ParagraphStyle(
        "BodyCompact",
        parent=styles["Normal"],
        fontSize=9.2,
        leading=13,
        textColor=colors.HexColor("#1e293b"),
        spaceAfter=5,
    )

    story = []
    story.append(Paragraph("VeriClaim: Multimodal Auto Insurance Claim Triage & Blind Arbitration", h1))
    story.append(
        Paragraph(
            "HackShield Graduate Hackathon 2026 (Phase E2 — Data & AI Challenge) • Branch: BRANCH_leekan",
            sub,
        )
    )

    # 1. Team Table
    story.append(Paragraph("1. Registered Squad & Team Roster", h2))
    story.append(
        _make_table(
            [["Registered Team Name", "Member", "Email"]]
            + [["leekan", name, email] for name, email in TEAM_MEMBERS],
            col_widths=[4.2 * cm, 6.0 * cm, 7.2 * cm],
        )
    )
    story.append(Spacer(1, 4))
    story.append(
        Paragraph(
            "<b>Code:</b> GitHub fork <i>K0UM0RI/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge</i>, "
            "branch <b>BRANCH_leekan</b>. Install and run instructions are in the README.",
            body,
        )
    )

    # 2. Project Description
    story.append(Paragraph("2. Project Description", h2))
    story.append(
        Paragraph(
            "VeriClaim automates automobile insurance First Notice of Loss (FNOL) triage while preserving "
            "100% auditability. Given a multimodal claim dossier (structured JSON claim form, vehicle damage "
            "photographs or vector diagrams, PDF/text repair estimates, policy records, and optional audio "
            "statements), VeriClaim extracts typed facts into a schema-validated <b>EvidenceStore</b>, retrieves "
            "applicable contract clauses, scores cross-modal fraud indicators without automatic accusation, and "
            "executes a <b>Blind Arbiter</b> that decides coverage, net payout after deductible, human/fraud escalation, "
            "and a draft settlement letter.",
            body,
        )
    )

    # 3. Implemented Architecture & Workflow
    story.append(Paragraph("3. Implemented Architecture & Workflow", h2))
    story.append(
        Paragraph(
            "Our design enforces three non-negotiable architectural invariants: (1) <b>Deterministic Python "
            "Orchestrator</b> controlling state transitions, retries, and explicit error codes (<i>invalid_input, "
            "low_quality, extraction_failed, citation_invalid, needs_human_review</i>); (2) <b>Strict EvidenceStore "
            "Boundary</b> validated against <i>contracts/evidence-store.schema.json</i> (Draft 2020-12); and (3) "
            "<b>Zero-Raw-File Blind Arbiter</b> paired with a deterministic Python <b>Citation &amp; Payout Guard</b> "
            "that rejects any invented identifier and computes deductible math in code. All neural inference runs "
            "via Groq Cloud APIs with zero local ML model weights.",
            body,
        )
    )
    story.append(
        _make_table(
            [
                ["Stage", "Component", "Inputs -> Outputs", "Technology"],
                ["1", "Intake & Policy Agent", "Raw JSON + Policies -> NormalizedClaim + ev-form-*", "Python / Pydantic v2"],
                ["2a", "Vision Damage Agent", "VehiDE JPG/PNG or SVG -> ev-image-* (zone, class, severity)", "Groq qwen/qwen3.8-27b + XML"],
                ["2b", "Document / PDF Agent", "PDF / TXT Estimate -> ev-pdf-* + Prompt-Injection Check", "pypdf + Groq gpt-oss-20b"],
                ["3", "Fraud & Consistency", "Specialist Evidences -> FraudSummary + ConsistencySummary", "Cross-Modal Rule & Ratio Engine"],
                ["4", "Hybrid Contract RAG", "EvidenceStore Facts + Policy MD -> ev-contract-c-*", "BM25Okapi + gpt-oss-20b Rerank"],
                ["5", "Blind Arbiter & Guard", "ONLY EvidenceStore JSON -> Decision + Verified Citations + Letter", "Groq openai/gpt-oss-120b"],
            ],
            col_widths=[1.4 * cm, 3.7 * cm, 7.1 * cm, 5.2 * cm],
        )
    )

    # 4. Datasets Used & Sources
    story.append(Paragraph("4. Datasets Used and Their Sources", h2))
    story.append(
        Paragraph(
            "• <b>Starter Synthetic Insurance Pack</b> (<i>data/sample-claim/</i> &amp; <i>data/synthetic-dataset/</i>): "
            "1 demonstration dossier (CLM-DEMO-001) + 4 mandatory evaluation claims (CLM-SYN-001..004), 4 policies, "
            "and 5 contract clauses (C-01..C-05). Fictional synthetic data; zero personal data.<br/>"
            "• <b>VehiDE Dataset</b> (Kaggle: <i>hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection</i>, "
            "Apache 2.0 License): 13,945 high-resolution vehicle damage photographs (11,621 train / 2,324 validation) "
            "with 36,081 polygon instances across 7 classes (<i>tray_son, mop_lom, rach, mat_bo_phan, be_den, thung, vo_kinh</i>). "
            "Kept strictly local and gitignored; paired with ReportLab-generated PDF repair estimates for held-out multimodal testing.",
            body,
        )
    )

    # 5. Models, Algorithms & Technologies
    story.append(Paragraph("5. Models, Algorithms, and Technologies Used", h2))
    story.append(
        Paragraph(
            "• <b>Cloud Vision VLM:</b> <i>qwen/qwen3.8-27b</i> via Groq Cloud multimodal endpoint (131k context, JSON output).<br/>"
            "• <b>Blind Arbiter LLM:</b> <i>openai/gpt-oss-120b</i> via Groq Cloud (JSON mode, 0.0 temperature, deterministic guardrails).<br/>"
            "• <b>Document &amp; RAG Reranker LLM:</b> <i>openai/gpt-oss-20b</i> + <i>whisper-large-v3-turbo</i> (optional audio).<br/>"
            "• <b>Contract Retrieval:</b> Section-aware clause parser + <i>rank-bm25</i> (BM25Okapi) + 3-tier citation verification.<br/>"
            "• <b>Injection classifier:</b> <i>meta-llama/llama-prompt-guard-2-86m</i> (threshold 0.90) on repair-estimate text, plus regex rules.<br/>"
            "• <b>Backend, UI &amp; Testing:</b> Python 3.10+ (tested on 3.13), FastAPI, Pydantic v2, jsonschema, httpx, pypdf, Pillow, "
            "ReportLab; a single-file HTML/JavaScript web portal with no external dependencies; pytest (63 tests).",
            body,
        )
    )

    # 6. Modifications Made to Starter Project
    story.append(Paragraph("6. Modifications Made to the Starter Project", h2))
    story.append(
        Paragraph(
            "The starter repository contained only Markdown specifications, JSON schemas, and synthetic test files. "
            "On branch <i>BRANCH_leekan</i> we added: (1) modular Python package <i>src/vericlaim/</i> implementing agents, "
            "hybrid RAG, fraud scoring, Blind Arbiter, Citation Guard, orchestrator, and CLI; (2) a FastAPI REST server and a "
            "web portal (<i>src/vericlaim/api/</i>): a claims workspace with claim list, result tabs (overview, evidence, files, "
            "letter, technical), one-click stress tests, a human review queue and a benchmark page; (3) evaluation outputs "
            "(<i>results/example-decision.json</i>, <i>results/evaluation-summary.json</i>); and (4) a hardened <i>.gitignore</i> "
            "keeping <i>.env</i> secrets and <i>data/vehide/*</i> images out of Git.<br/>"
            "Release <b>v0.2.0</b> then added: saved run history (atomic JSON files, survives restarts) with "
            "<i>/api/runs</i> endpoints; per-stage timings in the telemetry; the Prompt Guard classifier wired into document "
            "injection detection; cached and retried audio transcription; a fix so repair amounts written as "
            "\"1,850.00 EUR\" or \"1 850,00 €\" are read as 1850 (previously 1.85); 63 automated tests across 4 files "
            "(pipeline, LLM client resilience, web portal, v0.2.0 upgrades); and two HTML guides "
            "(<i>docs/VeriClaim_Guide.html</i>, <i>docs/VeriClaim_Zero_to_Hero.html</i>).",
            body,
        )
    )

    # 7. Test Cases & Experimental Protocol
    story.append(Paragraph("7. Test Cases and Experimental Protocol", h2))
    story.append(
        Paragraph(
            "To avoid overfitting to the 4 visible development cases (an explicit red flag in <i>EVALUATOR_GUIDE.md</i>), "
            "we evaluated VeriClaim across three distinct suites: (A) <b>Official Suite (5 claims)</b>: CLM-DEMO-001 + "
            "mandatory CLM-SYN-001..004; (B) <b>Held-Out VehiDE + PDF Multimodal Suite (6 claims)</b>: real VehiDE "
            "validation photos across 6 damage classes paired with generated PDF invoices covering auto-approval, "
            "missing document, pre-dated/inflated fraud, and excluded third-party policies; and (C) <b>Fault &amp; "
            "Perturbation Suite (3 tests)</b>: deleted file, corrupted JPEG + PDF prompt injection, and physical "
            "deletion of raw files prior to Blind Arbiter execution + hallucinated citation injection (all 3 passed). "
            "The same failure modes (missing estimate, pre-dated estimate, corrupted photo, prompt injection) can be "
            "triggered on any sample claim from the web portal during the demonstration.",
            body,
        )
    )

    # 8. Results & Evaluation of Metrics
    story.append(Paragraph("8. Results and Evaluation of Metrics", h2))
    case_rows = [["Claim ID", "Suite / Modality", "Decision", "Route", "Fraud", "Eligible", "Citations"]]
    for rec in summary["official_cases"] + summary.get("vehide_heldout_cases", []):
        suite_lbl = f"VehiDE ({rec['vehide_gt_class']})" if rec.get("vehide_gt_class") else rec["category"].replace("_mandatory", "")
        case_rows.append(
            [
                rec["claim_id"],
                suite_lbl,
                rec["decision"],
                rec["route"],
                f"{rec['fraud_score']:.2f}",
                f"{rec['eligible_amount_eur']:.0f} EUR",
                ", ".join(rec["clause_citations"]),
            ]
        )
    story.append(
        _make_table(
            case_rows,
            col_widths=[2.7 * cm, 3.3 * cm, 2.3 * cm, 2.5 * cm, 1.4 * cm, 2.0 * cm, 3.2 * cm],
        )
    )
    story.append(Spacer(1, 5))

    # 9. Examples of Correct Predictions, Errors & False Positives
    all_cases = summary["official_cases"] + summary.get("vehide_heldout_cases", [])
    missing_scores = ", ".join(
        sorted({f"{c['fraud_score']:.2f}" for c in all_cases if c["route"] == "human_review"})
    ) or "n/a"
    story.append(Paragraph("9. Examples of Correct Predictions, Errors, and False-Positive Analysis", h2))
    story.append(
        Paragraph(
            "• <b>Correct Automatic Settlement (CLM-SYN-001 &amp; CLM-VEH-001..003):</b> Matched collision/glass coverage, "
            "verified visual damage via SVG/<i>qwen3.8-27b</i>, confirmed estimate date &gt;= incident date, subtracted "
            "policy deductible (e.g., 1,850 - 300 = 1,550 EUR), and cited C-01 &amp; C-05.<br/>"
            "• <b>Correct Ambiguity Abstention vs. False-Positive Prevention (CLM-SYN-002 &amp; CLM-VEH-004):</b> "
            f"When repair estimates were missing, our engine assigned low risk ({missing_scores}) and routed to "
            "<i>human_review</i> citing C-03 rather than triggering a false-positive fraud accusation.<br/>"
            "• <b>Nuance / Potential Error Boundary Observed:</b> On CLM-SYN-004 (declared mechanical engine failure on a "
            "third-party policy), the starter dataset attaches a sample collision invoice dated 10 days earlier. A naive "
            "date-rule would flag a false-positive fraud review; modeling statutory peril exclusion (C-02) prior to "
            "collision invoice matching prevented this false positive. On real VehiDE photographs, "
            "<i>qwen/qwen3.8-27b</i> matched <i>mop_lom</i> (CLM-VEH-001), <i>vo_kinh</i> (CLM-VEH-002), "
            "and <i>rach</i> (CLM-VEH-005) exactly, while showing two instructive zero-shot vision errors: "
            "a faint surface scratch (<i>tray_son</i> in CLM-VEH-004) was classified as <i>none</i> after "
            "960px JPEG compression (safely routed to <i>human_review</i> under C-03), and a detached bumper "
            "(<i>mat_bo_phan</i> in CLM-VEH-006) was mapped to adjacent severe class <i>rach</i>.",
            body,
        )
    )

    # 10 & 11. Fraud Detection, Decision Accuracy & Human-Review Rate
    story.append(Paragraph("10 & 11. Fraud-Detection Performance, Decision Accuracy & Human-Review Rate", h2))
    story.append(
        _make_table(
            [
                ["Metric", "Official Suite (n=5)", "Held-Out VehiDE+PDF (n=6)", "Combined Total (n=11)"],
                ["Decision Accuracy", f"{off['decision_accuracy']*100:.1f}%", f"{veh['decision_accuracy']*100:.1f}%", f"{comb['decision_accuracy']*100:.1f}%"],
                ["Routing Accuracy", f"{off['route_accuracy']*100:.1f}%", f"{veh['route_accuracy']*100:.1f}%", f"{comb['route_accuracy']*100:.1f}%"],
                ["Human / Fraud Review Rate", f"{off['human_review_rate']*100:.1f}%", f"{veh['human_review_rate']*100:.1f}%", f"{comb['human_review_rate']*100:.1f}%"],
                ["Valid Citation Rate (0% Hallucinated)", f"{off['valid_citation_rate']*100:.1f}%", f"{veh['valid_citation_rate']*100:.1f}%", f"{comb['valid_citation_rate']*100:.1f}%"],
                [
                    "Fraud Detection (TP / FP / TN / FN | F1)",
                    f"F1 = {off['fraud_metrics']['f1']*100:.1f}%",
                    f"F1 = {veh['fraud_metrics']['f1']*100:.1f}%",
                    f"TP={fm['tp']} FP={fm['fp']} TN={fm['tn']} FN={fm['fn']} | P={fm['precision']*100:.0f}% R={fm['recall']*100:.0f}% F1={fm['f1']*100:.1f}%",
                ],
            ],
            col_widths=[4.6 * cm, 3.4 * cm, 3.8 * cm, 5.6 * cm],
        )
    )

    # 12. Processing Time, Estimated Cost & System Limitations
    story.append(Paragraph("12. Processing Time, Estimated Cost, and System Limitations", h2))
    lat = comb["latency_ms"]
    cost = comb["cost_usd"]
    story.append(
        Paragraph(
            f"• <b>Processing Time:</b> with the cloud models, a claim takes <b>{lat['wall_mean_ms'] / 1000:.1f} s</b> "
            f"end to end on average (p95: <b>{lat['wall_p95_ms'] / 1000:.1f} s</b>), of which "
            f"<b>{lat['api_mean_ms'] / 1000:.1f} s</b> (p95: {lat['api_p95_ms'] / 1000:.1f} s) is time spent waiting on "
            "model APIs. Re-running a claim whose AI answers are already in the content-addressed cache, or running "
            "in rule-based mode without an API key, takes milliseconds (about 20 ms for CLM-SYN-001).<br/>"
            f"• <b>Estimated Cost:</b> Actual expenditure on Groq's Developer Free Tier (1,000 req/day, 8,000 TPM) is "
            f"<b>$0.00 USD</b>. At published commercial per-token pricing, mean cost is "
            f"<b>${cost['mean_estimated_cost_per_claim_usd']:.5f} USD per claim</b> "
            f"(~${cost['mean_estimated_cost_per_claim_usd'] * 1000:.2f} per 1,000 claims).<br/>"
            "• <b>System Limitations:</b> (1) Relies on external Groq Cloud availability (mitigated by deterministic "
            "regex/EvidenceStore fallback); (2) Free-tier 8,000 TPM burst limit restricts high-concurrency batching; "
            "(3) Single-photo visual cost estimation cannot observe hidden internal chassis/mechanical damage; "
            "(4) Synthetic policy corpus currently spans 5 core clauses without multi-endorsement riders; "
            "(5) the evaluation set is small (11 claims + 3 fault tests), enough to show behaviour but not to claim "
            "production accuracy; (6) fraud rule weights are hand-set, not learned from labelled history; "
            "(7) amounts and dates are extracted with patterns (ISO dates), so scanned estimates would need OCR.",
            body,
        )
    )

    # 13. Challenges Encountered & Future Improvements
    story.append(Paragraph("13. Challenges Encountered and Future Improvements", h2))
    story.append(
        Paragraph(
            "• <b>Key Challenges Solved:</b> Avoiding heavy local GPU model dependencies by leveraging Groq's multimodal "
            "<i>qwen/qwen3.8-27b</i> endpoint for VehiDE photos; separating missing-document ambiguity (C-03) from "
            "active cross-modal contradiction fraud signals (C-04); and enforcing strict Blind Arbiter isolation.<br/>"
            "• <b>Future Improvements:</b> (1) Fine-tuned polygon segmentation overlay + repair labor-hour matrix "
            "calibrated on VehiDE's 36k regions; (2) Cross-claim perceptual image hashing (pHash) database in Supabase "
            "to catch recycled crash photos across multiple policyholders; (3) Multi-page OCR for handwritten police "
            "reports (Constat Amiable) and Langfuse trace streaming.",
            body,
        )
    )

    doc.build(story)
    return out_path


if __name__ == "__main__":
    generated = build_report()
    print(f"Generated PDF report at: {generated} ({generated.stat().st_size} bytes)")
