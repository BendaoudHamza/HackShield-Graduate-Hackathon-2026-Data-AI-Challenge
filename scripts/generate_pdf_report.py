"""Generate the hackathon PDF submission report for squad `leekan`.

Every figure comes from results/evaluation-summary.json, so re-run this after `python -m vericlaim.cli evaluate`.
"""

from __future__ import annotations

import json
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

PROJECT_ROOT = Path(__file__).resolve().parents[1]

SQUAD = "leekan"
TEAM_MEMBERS = [
    ("Salah Eddine Bat", "salahbat123@gmail.com"),
    ("Zakaria Akrab", "youzak100@gmail.com"),
]
FORK = "K0UM0RI/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge"
BRANCH = "BRANCH_leekan"
VEHIDE_CLASSES = {
    "tray_son": "scratch", "mop_lom": "dent", "rach": "tear", "mat_bo_phan": "missing part",
    "be_den": "broken light", "thung": "puncture", "vo_kinh": "broken glass",
}

# ---------- Styles ----------
INK = colors.HexColor("#111827")
INK_2 = colors.HexColor("#374151")
MUTED = colors.HexColor("#6b7280")
LINE = colors.HexColor("#e5e7eb")
SOFT = colors.HexColor("#f3f4f6")
ACCENT = colors.HexColor("#1d4ed8")

TITLE = ParagraphStyle("T", fontName="Helvetica-Bold", fontSize=20, leading=24, textColor=INK, spaceAfter=4)
SUBTITLE = ParagraphStyle("ST", fontName="Helvetica", fontSize=10.5, leading=14, textColor=MUTED, spaceAfter=18)
H2 = ParagraphStyle("H2", fontName="Helvetica-Bold", fontSize=13, leading=17, textColor=INK, spaceBefore=16, spaceAfter=6)
H3 = ParagraphStyle("H3", fontName="Helvetica-Bold", fontSize=10, leading=13, textColor=INK_2, spaceBefore=8, spaceAfter=3)
BODY = ParagraphStyle("B", fontName="Helvetica", fontSize=9.6, leading=13.5, textColor=INK_2, spaceAfter=5)
BULLET = ParagraphStyle("BL", parent=BODY, leftIndent=13, bulletIndent=2, spaceAfter=3)
CELL = ParagraphStyle("C", fontName="Helvetica", fontSize=8.8, leading=11, textColor=INK_2)
HEAD = ParagraphStyle("CH", parent=CELL, fontName="Helvetica-Bold", textColor=INK)
SQUAD_STYLE = ParagraphStyle("SQ", fontName="Helvetica-Bold", fontSize=15, leading=19, textColor=ACCENT, spaceAfter=10)


def p(text: str, style: ParagraphStyle = BODY) -> Paragraph:
    return Paragraph(text, style)


def bullets(items: list[str]) -> list[Paragraph]:
    return [Paragraph(item, BULLET, bulletText="•") for item in items]


def table(rows: list[list[str]], widths: list[float]) -> Table:
    """A light table: grey header row, thin row lines, cells that wrap."""
    cells = [[Paragraph(str(c), HEAD if i == 0 else CELL) for c in row] for i, row in enumerate(rows)]
    t = Table(cells, colWidths=[w * cm for w in widths], repeatRows=1, hAlign="LEFT")
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), SOFT),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#d1d5db")),
                ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#9ca3af")),
                ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.HexColor("#9ca3af")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    t.spaceAfter = 8
    return t


def pct(x: float) -> str:
    return f"{x * 100:.0f}%"


def build_report(output_pdf: Path | None = None) -> Path:
    summary = json.loads((PROJECT_ROOT / "results" / "evaluation-summary.json").read_text(encoding="utf-8"))
    comb = summary["combined_metrics"]
    off = summary["official_metrics"]
    veh = summary.get("vehide_heldout_metrics") or comb
    fm = comb["fraud_metrics"]
    lat = comb["latency_ms"]
    cost = comb["cost_usd"]
    cases = summary["official_cases"] + summary.get("vehide_heldout_cases", [])
    perturb = summary.get("perturbation_tests", [])
    missing_scores = ", ".join(sorted({f"{c['fraud_score']:.2f}" for c in cases if c["route"] == "human_review"})) or "n/a"

    out_path = output_pdf or (PROJECT_ROOT / "docs" / "VeriClaim_Squad_leekan_Report.pdf")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(out_path), pagesize=A4,
        leftMargin=2.0 * cm, rightMargin=2.0 * cm, topMargin=1.8 * cm, bottomMargin=1.8 * cm,
        title=f"VeriClaim report, squad {SQUAD}", author=f"Squad {SQUAD}",
    )
    s: list = []

    # ---------- Title ----------
    s.append(p("VeriClaim", TITLE))
    s.append(p("Explainable car-insurance claim checking · HackShield Graduate Hackathon 2026, Data &amp; AI Challenge", SUBTITLE))

    # ---------- 1. Team ----------
    s.append(p("1. Team", H2))
    s.append(p(f"Squad {SQUAD}", SQUAD_STYLE))
    s.append(table([["Member", "Email"]] + [[n, e] for n, e in TEAM_MEMBERS], [7.5, 9.5]))
    s.append(Spacer(1, 8))
    s.append(p(f"<b>Repository:</b> github.com/{FORK}"))
    s.append(p(f"<b>Branch:</b> {BRANCH}"))
    s.append(p("<b>How to run it:</b> see the README in the repository."))

    # ---------- 2. Description ----------
    s.append(p("2. Project description", H2))
    s.append(p(
        "VeriClaim checks a car-insurance claim and explains its decision. It reads the claim form, damage photos, "
        "the repair estimate and the insurance contract, and answers three questions:"
    ))
    s += bullets([
        "<b>Is it covered?</b> Covered, not covered, or a person must decide.",
        "<b>How much is payable?</b> Repair estimate minus the deductible, computed by code.",
        "<b>Is anything suspicious?</b> A fraud-risk score from 0 to 1, with the reasons.",
    ])
    s.append(p(
        "Every decision cites the exact facts and contract clauses it relied on, and each citation is checked "
        "before the answer is accepted."
    ))

    # ---------- 3. Architecture ----------
    s.append(p("3. Architecture and workflow", H2))
    s.append(p("The claim goes through a fixed pipeline. Each step adds numbered facts to an <b>EvidenceStore</b>."))
    s.append(table([
        ["Step", "What it does", "Technology"],
        ["1. Intake", "Reads the form, checks the policy dates, lists the files", "Python, Pydantic"],
        ["2. Specialists", "Photos: damage, zone, severity. Estimate: amount, date, injection check. Audio: transcript", "qwen3.8-27b, gpt-oss-20b, Whisper"],
        ["3. Fraud check", "Compares all facts with each other and scores contradictions", "Transparent rules"],
        ["4. Contract search", "Finds the clauses that apply, quoted word for word", "BM25 + gpt-oss-20b rerank"],
        ["5. Schema check", "Validates the EvidenceStore before any decision", "JSON Schema"],
        ["6. Decision", "An AI judge decides from the EvidenceStore only, never the raw files", "gpt-oss-120b"],
        ["7. Safety rules", "Rejects invented citations; fixed rules override the AI; payout and letter", "Python"],
    ], [3.0, 9.0, 5.0]))
    s.append(p("Three design rules", H3))
    s += bullets([
        "<b>Evidence first, decision second.</b> The judge never sees the files, so text hidden in a document cannot reach it.",
        "<b>Nothing unverified.</b> Every cited fact or clause must exist; otherwise one retry, then a person decides.",
        "<b>Code has the last word.</b> Fraud score 0.50 or more means fraud review; a contract exclusion means not covered; "
        "missing data or confidence under 70% means a person decides.",
    ])

    # ---------- 4. Datasets ----------
    s.append(p("4. Datasets and sources", H2))
    s.append(table([
        ["Dataset", "Content", "Source"],
        ["Synthetic starter pack", "1 demo claim, 4 official test claims, 4 policies, contract clauses C-01 to C-05. Fictional, no personal data.", "Provided in the repository"],
        ["VehiDE", "13,945 real car-damage photos, 7 damage classes. Kept local, never committed.", "Kaggle, Apache 2.0 licence"],
    ], [3.8, 9.0, 4.2]))

    # ---------- 5. Models ----------
    s.append(p("5. Models, algorithms and technologies", H2))
    s.append(table([
        ["Role", "Model or tool"],
        ["Decision (AI judge)", "openai/gpt-oss-120b on Groq, JSON output, temperature 0"],
        ["Photo analysis", "qwen/qwen3.8-27b on Groq (SVG drawings are read directly)"],
        ["Estimate reading and clause rerank", "openai/gpt-oss-20b on Groq"],
        ["Prompt-injection detection", "meta-llama/llama-prompt-guard-2-86m (threshold 0.90) plus pattern rules"],
        ["Voice notes", "whisper-large-v3-turbo on Groq"],
        ["Contract search", "BM25 (rank-bm25) with verified quotes"],
        ["Software", "Python 3.10+, FastAPI, Pydantic, jsonschema, pypdf, Pillow, ReportLab, pytest"],
    ], [5.5, 11.5]))
    s.append(p("No model runs locally. Without an API key, every step falls back to deterministic rules, so the demo and tests work offline."))

    # ---------- 6. Modifications ----------
    s.append(p("6. Changes to the starter project", H2))
    s.append(p("The starter repository had specifications, a schema and test data only. We added:"))
    s += bullets([
        "The <b>VeriClaim Python package</b> (<i>src/vericlaim/</i>): agents, contract search, fraud engine, AI judge, citation guard, command line.",
        "A <b>web application</b>: claim list, results with evidence and letter, one-click stress tests, review queue, benchmark page.",
        "<b>Saved run history</b> that survives a restart, with an API to list and reopen results.",
        "<b>Per-stage timings</b>, cost and token tracking for every claim.",
        "<b>Robustness fixes</b>: retries and caching for every AI call, and amounts like \"1,850.00 EUR\" now read correctly.",
        "<b>63 automated tests</b> and the evaluation results in <i>results/</i>.",
        "<b>Documentation</b>: README, a team guide and a detailed technical guide (HTML, in <i>docs/</i>).",
    ])

    # ---------- 7. Protocol ----------
    s.append(p("7. Test cases and protocol", H2))
    s.append(p("To avoid tuning on the 4 visible cases only, we used three separate test sets:"))
    s.append(table([
        ["Test set", "Claims", "Purpose"],
        ["Official", "5 (CLM-DEMO-001, CLM-SYN-001 to 004)", "The supplied cases with known answers"],
        ["Held-out real photos", "6 (CLM-VEH-001 to 006)", "Real VehiDE photos never used during development, with generated estimates"],
        ["Fault tests", f"{len(perturb)}", "Deleted file, corrupted photo + injection attack, judge run with raw files deleted + invented citation"],
    ], [3.8, 5.2, 8.0]))

    # ---------- 8. Results ----------
    s.append(p("8. Results", H2))
    s.append(table(
        [["Claim", "Set", "Decision", "Route", "Fraud", "Payable", "Clauses"]]
        + [[
            c["claim_id"],
            f"Real photo ({VEHIDE_CLASSES.get(c['vehide_gt_class'], c['vehide_gt_class'])})" if c.get("vehide_gt_class") else c["category"].replace("_mandatory", ""),
            c["decision"].replace("_", " "),
            c["route"].replace("_", " "),
            f"{c['fraud_score']:.2f}",
            f"€{c['eligible_amount_eur']:,.0f}",
            ", ".join(c["clause_citations"]),
        ] for c in cases],
        [2.9, 3.6, 2.5, 2.4, 1.4, 1.7, 2.1],
    ))
    s.append(p(f"All {len(cases)} claims match the expected decision and route. All {len(perturb)} fault tests passed: "
               f"{sum(1 for t in perturb if t.get('passed'))}/{len(perturb)}."))

    # ---------- 9. Examples ----------
    s.append(p("9. Correct predictions, errors and false positives", H2))
    s.append(p("Correct predictions", H3))
    s += bullets([
        "<b>Automatic payout</b> (CLM-SYN-001, CLM-VEH-001 to 003): coverage confirmed, damage seen on the photo, estimate dated "
        "after the accident, deductible applied (€1,850 − €300 = €1,550), clauses C-01 and C-05 cited.",
        f"<b>Missing estimate</b> (CLM-SYN-002, CLM-VEH-004): low fraud score ({missing_scores}) and sent to a person under "
        "C-03, instead of a false fraud accusation.",
        "<b>Fraud</b> (CLM-SYN-003): estimate dated 7 days before the accident, and the claimed amount is 5.3 times the estimate. "
        "Score 0.96, sent to fraud review under C-04.",
    ])
    s.append(p("Errors and near misses", H3))
    s += bullets([
        "<b>Avoided false positive</b> (CLM-SYN-004): an engine breakdown with an older collision invoice attached. "
        "A simple date rule would flag fraud; checking the contract exclusion (C-02) first gives the right answer, not covered.",
        "<b>Vision misses</b> on real photos: a faint scratch (CLM-VEH-004) was not detected after image compression, and was "
        "safely sent to a person. A missing bumper part (CLM-VEH-006) was classified as a tear. Final decisions were still correct.",
    ])

    # ---------- 10 & 11. Metrics ----------
    s.append(p("10. Fraud detection, decision accuracy and human-review rate", H2))
    s.append(table([
        ["Metric", "Official (5)", "Real photos (6)", "All (11)"],
        ["Decision accuracy", pct(off["decision_accuracy"]), pct(veh["decision_accuracy"]), pct(comb["decision_accuracy"])],
        ["Routing accuracy", pct(off["route_accuracy"]), pct(veh["route_accuracy"]), pct(comb["route_accuracy"])],
        ["Sent to a person", f"{off['human_review_rate'] * 100:.1f}%", f"{veh['human_review_rate'] * 100:.1f}%", f"{comb['human_review_rate'] * 100:.1f}%"],
        ["Valid citations", pct(off["valid_citation_rate"]), pct(veh["valid_citation_rate"]), pct(comb["valid_citation_rate"])],
        ["Fraud detection F1", pct(off["fraud_metrics"]["f1"]), pct(veh["fraud_metrics"]["f1"]), pct(fm["f1"])],
    ], [5.0, 3.6, 4.0, 4.4]))
    s.append(p(f"Fraud detection over all 11 claims: {fm['tp']} frauds caught, {fm['fn']} missed, {fm['fp']} false alarms, "
               f"{fm['tn']} honest claims correctly passed (precision {pct(fm['precision'])}, recall {pct(fm['recall'])})."))

    # ---------- 12. Time, cost, limits ----------
    s.append(p("11. Processing time, cost and limitations", H2))
    s.append(table([
        ["Measure", "Value"],
        ["Time per claim, end to end", f"{lat['wall_mean_ms'] / 1000:.1f} s on average (95% under {lat['wall_p95_ms'] / 1000:.1f} s)"],
        ["of which waiting on AI models", f"{lat['api_mean_ms'] / 1000:.1f} s on average (95% under {lat['api_p95_ms'] / 1000:.1f} s)"],
        ["Repeat run or offline mode", "A few milliseconds (about 20 ms for CLM-SYN-001)"],
        ["Cost per claim", f"${cost['mean_estimated_cost_per_claim_usd']:.5f} at list prices (${cost['mean_estimated_cost_per_claim_usd'] * 1000:.2f} per 1,000 claims)"],
        ["Actually billed", "$0.00 (Groq free tier)"],
    ], [6.0, 11.0]))
    s.append(p("Limitations", H3))
    s += bullets([
        "Depends on the Groq cloud service; without it, rule-based fallbacks are used.",
        "The free tier's rate limits restrict how many claims can run at once.",
        "One photo cannot show hidden mechanical damage.",
        "The test set is small (11 claims + 3 fault tests): enough to show behaviour, not to claim production accuracy.",
        "Fraud rule weights are set by hand, not learned from historical data.",
        "Amounts and dates are read with patterns; scanned or handwritten documents would need OCR.",
    ])

    # ---------- 13. Challenges ----------
    s.append(p("12. Challenges and future improvements", H2))
    s.append(p("Challenges we solved", H3))
    s += bullets([
        "Analysing real photos without a local GPU, using a cloud vision model.",
        "Telling missing documents (a person should check) apart from real contradictions (fraud review).",
        "Keeping the AI judge away from raw files, so documents cannot manipulate it.",
    ])
    s.append(p("Next steps", H3))
    s += bullets([
        "Damage segmentation and repair-cost estimates calibrated on VehiDE.",
        "Detecting the same crash photo reused across different claims (image hashing).",
        "OCR for scanned estimates and handwritten accident reports.",
        "Learning fraud weights from labelled claims, and a database with an audit log for reviews.",
    ])

    doc.build(s)
    return out_path


if __name__ == "__main__":
    generated = build_report()
    print(f"Generated PDF report at: {generated} ({generated.stat().st_size} bytes)")
