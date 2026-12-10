"""Generate docs/VeriClaim_Flow_Guide.pdf: a walkthrough of how a claim flows through VeriClaim.

The worked examples are produced by actually running the pipeline, so the numbers in the
guide always match the code.  Usage:  python scripts/generate_flow_guide.py
"""

from __future__ import annotations

from pathlib import Path
import json

from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from vericlaim.config import get_settings
from vericlaim.evaluation.runner import load_official_cases
from vericlaim.orchestrator import VeriClaimOrchestrator

ROOT = get_settings().project_root
OUT = ROOT / "docs" / "VeriClaim_Flow_Guide.pdf"

# ---------- palette ----------
INK = colors.HexColor("#1F2933")
MUTED = colors.HexColor("#52606D")
LINE = colors.HexColor("#9AA5B1")
C_INPUT = colors.HexColor("#E3F2FD")
C_DET = colors.HexColor("#E8F5E9")     # deterministic code
C_LLM = colors.HexColor("#FFF3E0")     # cloud LLM (with offline fallback)
C_STORE = colors.HexColor("#EDE7F6")
C_OUT = colors.HexColor("#FCE4EC")
B_INPUT = colors.HexColor("#1E88E5")
B_DET = colors.HexColor("#43A047")
B_LLM = colors.HexColor("#FB8C00")
B_STORE = colors.HexColor("#5E35B1")
B_OUT = colors.HexColor("#D81B60")

ss = getSampleStyleSheet()
H1 = ParagraphStyle("H1", parent=ss["Heading1"], fontSize=17, textColor=INK, spaceBefore=4, spaceAfter=8)
H2 = ParagraphStyle("H2", parent=ss["Heading2"], fontSize=12.5, textColor=INK, spaceBefore=10, spaceAfter=4)
BODY = ParagraphStyle("B", parent=ss["BodyText"], fontSize=9.6, leading=13.4, textColor=INK, alignment=TA_LEFT)
SMALL = ParagraphStyle("S", parent=BODY, fontSize=8.4, leading=11, textColor=MUTED)
CELL = ParagraphStyle("C", parent=BODY, fontSize=8.3, leading=10.6)
CELLB = ParagraphStyle("CB", parent=CELL, fontName="Helvetica-Bold")
CODE = ParagraphStyle("Code", parent=BODY, fontName="Courier", fontSize=8, leading=10.4,
                      backColor=colors.HexColor("#F5F7FA"), borderPadding=5, leftIndent=4, rightIndent=4)


def P(text: str, style: ParagraphStyle = BODY) -> Paragraph:
    return Paragraph(text, style)


def bullets(items: list[str]) -> list[Paragraph]:
    return [Paragraph(f"&bull;&nbsp; {t}", ParagraphStyle("bl", parent=BODY, leftIndent=12, firstLineIndent=-8))
            for t in items]


def table(rows: list[list], widths: list[float], header: bool = True) -> Table:
    data = [[c if not isinstance(c, str) else Paragraph(c, CELLB if (header and i == 0) else CELL)
             for c in row] for i, row in enumerate(rows)]
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    style = [
        ("GRID", (0, 0), (-1, -1), 0.4, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if header:
        style.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E4E7EB")))
    t.setStyle(TableStyle(style))
    return t


# ---------- diagram helpers ----------
def _wrap(text: str, max_chars: int) -> list[str]:
    lines: list[str] = []
    for para in text.split("\n"):
        cur = ""
        for w in para.split():
            if len(cur) + len(w) + 1 > max_chars and cur:
                lines.append(cur)
                cur = w
            else:
                cur = f"{cur} {w}".strip()
        lines.append(cur)
    return lines


def box(d: Drawing, x, y, w, h, title, sub="", fill=C_DET, stroke=B_DET):
    d.add(Rect(x, y, w, h, rx=5, ry=5, fillColor=fill, strokeColor=stroke, strokeWidth=1.2))
    sub_lines = _wrap(sub, int(w / 4.3)) if sub else []
    total = 11 + 9 * len(sub_lines)
    ty = y + h / 2 + total / 2 - 9
    d.add(String(x + w / 2, ty, title, fontName="Helvetica-Bold", fontSize=8.6, fillColor=INK, textAnchor="middle"))
    for i, ln in enumerate(sub_lines):
        d.add(String(x + w / 2, ty - 11 - 9 * i, ln, fontName="Helvetica", fontSize=6.9, fillColor=MUTED,
                     textAnchor="middle"))


def arrow(d: Drawing, x1, y1, x2, y2, label="", color=LINE):
    d.add(Line(x1, y1, x2, y2, strokeColor=color, strokeWidth=1.2))
    import math
    ang = math.atan2(y2 - y1, x2 - x1)
    s = 5
    p1 = (x2 - s * math.cos(ang - 0.45), y2 - s * math.sin(ang - 0.45))
    p2 = (x2 - s * math.cos(ang + 0.45), y2 - s * math.sin(ang + 0.45))
    d.add(Polygon([x2, y2, p1[0], p1[1], p2[0], p2[1]], fillColor=color, strokeColor=color))
    if label:
        d.add(String((x1 + x2) / 2 + 4, (y1 + y2) / 2, label, fontName="Helvetica-Oblique", fontSize=6.6,
                     fillColor=MUTED))


def legend(d: Drawing, x, y):
    items = [(C_INPUT, B_INPUT, "Input"), (C_DET, B_DET, "Deterministic Python"),
             (C_LLM, B_LLM, "Cloud LLM (+ fallback)"), (C_STORE, B_STORE, "EvidenceStore boundary"),
             (C_OUT, B_OUT, "Output")]
    for i, (f, s, t) in enumerate(items):
        xx = x + i * 98
        d.add(Rect(xx, y, 10, 8, fillColor=f, strokeColor=s, strokeWidth=1))
        d.add(String(xx + 14, y + 1, t, fontName="Helvetica", fontSize=6.8, fillColor=MUTED))


def main_flow_diagram() -> Drawing:
    W, H = 500, 650
    d = Drawing(W, H)
    cx = W / 2
    bw = 250
    legend(d, 8, H - 10)
    # rows (top -> bottom)
    y = H - 64
    box(d, cx - bw / 2, y, bw, 40, "Claim dossier", "claim.json + photos/SVG + PDF/TXT estimate + optional audio",
        C_INPUT, B_INPUT)
    y1 = y - 66
    box(d, cx - bw / 2, y1, bw, 44, "1. Intake & form validation", "normalize payload, look up policy, check dates "
        "and files -> 4 form evidences", C_DET, B_DET)
    arrow(d, cx, y, cx, y1 + 44)
    # parallel specialists
    y2 = y1 - 92
    sw = 150
    xs = [cx - 1.5 * sw - 16, cx - sw / 2, cx + sw / 2 + 16]
    titles = [("2a. Vision agent", "SVG: XML parse (local)\nPhoto: qwen3.8-27b vision"),
              ("2b. Document agent", "pypdf / text + regex,\ngpt-oss-20b extraction,\ninjection scan"),
              ("2c. Audio agent", "whisper-large-v3-turbo\n(optional)")]
    for x, (t, s) in zip(xs, titles):
        box(d, x, y2, sw, 54, t, s, C_LLM, B_LLM)
        arrow(d, cx, y1, x + sw / 2, y2 + 54)
    d.add(String(cx + bw / 2 + 8, y1 + 18, "then fan out: run in parallel,", fontName="Helvetica-Oblique",
                 fontSize=6.8, fillColor=MUTED))
    d.add(String(cx + bw / 2 + 8, y1 + 9, "merged in a fixed order", fontName="Helvetica-Oblique",
                 fontSize=6.8, fillColor=MUTED))
    y3 = y2 - 84
    box(d, cx - bw / 2, y3, bw, 46, "3. Fraud & consistency engine", "rule-based signals -> fraud score 0..1, "
        "status consistent / ambiguous / inconsistent", C_DET, B_DET)
    for x in xs:
        arrow(d, x + sw / 2, y2, cx, y3 + 46)
    y4 = y3 - 72
    box(d, cx - bw / 2, y4, bw, 46, "4. Contract RAG", "BM25 rank C-01..C-05, gpt-oss-20b rerank + quote check, "
        "deterministic anchor clauses", C_LLM, B_LLM)
    arrow(d, cx, y3, cx, y4 + 46)
    y5 = y4 - 70
    box(d, cx - bw / 2, y5, bw, 44, "EvidenceStore", "specialist + contract evidences, fraud, consistency; "
        "validated against JSON Schema 2020-12", C_STORE, B_STORE)
    arrow(d, cx, y4, cx, y5 + 44)
    d.add(Line(30, y5 - 12, W - 30, y5 - 12, strokeColor=B_STORE, strokeWidth=1, strokeDashArray=[4, 3]))
    d.add(String(34, y5 - 22, "BLIND BOUNDARY: nothing below sees raw files", fontName="Helvetica-Bold", fontSize=6.8,
                 fillColor=B_STORE))
    y6 = y5 - 82
    box(d, cx - bw / 2, y6, bw, 44, "5. Blind arbiter", "gpt-oss-120b reads ONLY the store -> decision, route, "
        "citations, confidence", C_LLM, B_LLM)
    arrow(d, cx, y5, cx, y6 + 44)
    # citation guard side box
    gx = cx + bw / 2 + 16
    box(d, gx, y6 - 4, 108, 52, "Citation guard", "unknown ID: 1 retry, then human review", C_DET, B_DET)
    arrow(d, cx + bw / 2, y6 + 22, gx, y6 + 22)
    y7 = y6 - 70
    box(d, cx - bw / 2, y7, bw, 44, "6. Safety guards & payout", "deterministic routing overrides; "
        "payout = estimate - deductible", C_DET, B_DET)
    arrow(d, cx, y6, cx, y7 + 44)
    y8 = y7 - 62
    ow = 112
    outs = [("covered", "automatic: pay net amount"), ("not_covered", "automatic: exclusion letter"),
            ("human_review", "undetermined: missing / unclear"), ("fraud_review", "undetermined: contradictions")]
    total_w = 4 * ow + 3 * 8
    for i, (t, s) in enumerate(outs):
        x = cx - total_w / 2 + i * (ow + 8)
        box(d, x, y8, ow, 36, t, s, C_OUT, B_OUT)
        arrow(d, cx, y7, x + ow / 2, y8 + 36)
    return d


def routing_diagram() -> Drawing:
    W, H = 500, 250
    d = Drawing(W, H)
    x0, bw, bh = 20, 210, 34
    checks = [
        ("fraud score >= 0.50 OR status = inconsistent?", "undetermined + fraud_review"),
        ("clause C-02 attached AND consistent AND no input error?", "not_covered + automatic"),
        ("input error OR ambiguous OR confidence < 0.70?", "undetermined + human_review"),
    ]
    y = H - 44
    for i, (q, res) in enumerate(checks):
        box(d, x0, y, bw, bh, f"Check {i + 1}", q, C_DET, B_DET)
        box(d, x0 + bw + 70, y + 4, 170, bh - 8, res, "", C_OUT, B_OUT)
        arrow(d, x0 + bw, y + bh / 2, x0 + bw + 70, y + bh / 2, "yes")
        arrow(d, x0 + bw / 2, y, x0 + bw / 2, y - 20, "no")
        y -= bh + 20
    box(d, x0, y, bw, bh, "Keep the arbiter's answer", "(normally covered + automatic)", C_LLM, B_LLM)
    d.add(String(x0, 4, "Guards run top to bottom; the first match wins. The LLM can never override them.",
                 fontName="Helvetica-Oblique", fontSize=7.2, fillColor=MUTED))
    return d


def on_page(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(MUTED)
    canvas.drawString(18 * mm, 10 * mm, "VeriClaim - How a claim flows through the system")
    canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
    canvas.restoreState()


def run_examples() -> list[dict]:
    orch = VeriClaimOrchestrator()
    out = []
    for case in load_official_cases():
        store, dec = orch.process_claim(case["raw_claim"], base_dir=case["base_dir"])
        out.append({"case": case, "store": store, "dec": dec})
    return out


def build() -> Path:
    examples = run_examples()
    demo = examples[0]
    story: list = []

    # ---------------- Page 1: overview ----------------
    story += [
        P("VeriClaim: how a claim flows through the system", ParagraphStyle("T", parent=H1, fontSize=21)),
        P("A walkthrough of the pipeline from the moment a car-insurance claim arrives to the final decision "
          "letter. Every number in the worked examples was produced by running the code in this repository.",
          SMALL),
        Spacer(1, 8),
        P("What it does", H2),
        P("VeriClaim takes an automobile claim dossier (a claim form, damage pictures, a repair estimate and "
          "optionally a voice statement) and produces four things:"),
        *bullets([
            "a <b>decision</b>: <i>covered</i>, <i>not_covered</i> or <i>undetermined</i>;",
            "a <b>route</b>: <i>automatic</i>, <i>human_review</i> or <i>fraud_review</i>;",
            "a <b>fraud score</b> between 0 and 1 with a plain-language reason for every point added;",
            "a <b>draft letter</b> to the customer, with the payout (repair estimate minus deductible) when covered.",
        ]),
        P("Every statement in the decision must cite an <b>evidence ID</b> that exists in the EvidenceStore or a "
          "<b>contract clause</b> (C-01 to C-05). Uncited or invented references are rejected."),
        P("The four ideas that shape the design", H2),
        table([
            ["Idea", "What it means in the code"],
            ["Code is the conductor", "<b>orchestrator.py</b> fixes the order of stages, the retries and the error "
             "states. An LLM never decides which checks to run."],
            ["Blind arbiter", "The model that decides only receives the validated EvidenceStore JSON, never "
             "the photos or documents. A test deletes the raw files and the decision still works."],
            ["Explainable fraud", "The fraud score is a sum of named rules (date contradiction, inflated amount, "
             "prompt injection...), each tied to evidence IDs. No black-box score."],
            ["Works offline", "Every LLM step has a deterministic fallback. Without a GROQ_API_KEY the synthetic "
             "cases still run end-to-end; only real photos need the cloud vision model."],
        ], [120, 370]),
        Spacer(1, 8),
        P("Where things live", H2),
        table([
            ["Folder / file", "Role"],
            ["src/vericlaim/orchestrator.py", "Runs stages 1-6 in order; holds the safety guards"],
            ["src/vericlaim/agents/", "intake_agent (form + policy), vision_agent, document_agent, audio_agent"],
            ["src/vericlaim/fraud/fraud_engine.py", "Fraud score and consistency status"],
            ["src/vericlaim/rag/contract_rag.py", "Finds and verifies the applicable contract clauses"],
            ["src/vericlaim/arbiter/", "blind_arbiter, citation_guard (citations + payout), letter_writer"],
            ["src/vericlaim/llm/groq_client.py", "Single HTTP client for all cloud models, with cache and retries"],
            ["src/vericlaim/api/app.py + static/", "FastAPI server and the browser dashboard"],
            ["contracts/evidence-store.schema.json", "The JSON Schema every EvidenceStore must pass"],
            ["data/", "Demo claim, synthetic claims/policies/contract, VehiDE instructions"],
        ], [190, 300]),
        PageBreak(),
    ]

    # ---------------- Page 2: big diagram ----------------
    story += [
        P("1. The end-to-end flow", H1),
        P("Each box is a stage. Orange stages call a cloud model when a key is configured and fall back to "
          "deterministic code otherwise. Everything above the dashed line may read raw files; everything below "
          "it only sees the EvidenceStore.", SMALL),
        Spacer(1, 4),
        main_flow_diagram(),
        PageBreak(),
    ]

    # ---------------- Stage 1 & 2 ----------------
    story += [
        P("2. Stage by stage", H1),
        P("Stage 1: Intake and form validation", H2),
        P("<b>File:</b> agents/intake_agent.py. Pure Python, no model."),
        *bullets([
            "Accepts both input formats (the sample-claim format with an inline policy, and the synthetic format "
            "that points to <i>policies.json</i>) and converts them into one <b>NormalizedClaimInput</b>.",
            "Maps coverage wording to codes (\"dommages collision\" -> <i>collision_damage</i>), resolves "
            "attachment paths and classifies them by extension (image / pdf / audio).",
            "Flags <b>invalid_input</b> for a missing claim ID, missing incident date, unsupported domain, "
            "unknown file type or a referenced file that does not exist.",
        ]),
        P("It writes four <b>form evidences</b> into the store:"),
        table([
            ["Evidence ID", "What it records"],
            ["ev-form-incident-date", "Declared incident date and whether it is a valid ISO date"],
            ["ev-form-incident-details", "Incident type, declared zone (guessed from the description), "
             "claimed amount, description"],
            ["ev-form-policy-coverage", "Policy, coverages, deductible, effective dates, whether the incident falls "
             "inside them, days since policy start"],
            ["ev-form-attachments-inventory", "Whether a damage image and a repair document exist; missing files"],
        ], [150, 340]),
        P("Stage 2: Specialist agents (run in parallel)", H2),
        P("The three specialists only read their own modality, so the orchestrator runs them at the same time in a "
          "thread pool and merges their results in a fixed order (images, documents, audio). Output is identical "
          "to a sequential run; only the waiting time on cloud calls overlaps. Several photos in one claim are "
          "also analyzed in parallel. Set <b>VERICLAIM_MAX_PARALLEL=1</b> to force sequential mode."),
        table([
            ["Agent", "Input", "How", "Evidence produced"],
            ["Vision<br/>(vision_agent.py)", "SVG diagrams", "XML parse: reads title/desc/text, looks for red or "
             "dashed damage overlays and phrases like \"sans dommage\"", "ev-image-&lt;file&gt;: damage yes/no, zone, "
             "severity, VehiDE class"],
            ["", "JPG / PNG / WEBP photos", "Quality gate first (size &ge; 64px, contrast). Then cloud vision "
             "<b>qwen3.8-27b</b> with a fixed JSON prompt using the 7 VehiDE damage classes",
             "Same fields plus cost range, image hash; <b>low_quality</b> or <b>extraction_failed</b> on failure"],
            ["Document<br/>(document_agent.py)", "PDF or TXT repair estimate", "Text via pypdf; regex extracts "
             "amount, date, zone, reference; <b>gpt-oss-20b</b> fills gaps (regex wins on conflict). Scans for "
             "prompt-injection phrases", "ev-pdf-estimate-amount: amount, date, zone, injection flag"],
            ["Audio<br/>(audio_agent.py)", "WAV / MP3 / M4A / OGG", "Cloud transcription with "
             "<b>whisper-large-v3-turbo</b>", "ev-audio-&lt;file&gt;: transcript and zone mentioned"],
        ], [75, 80, 190, 145]),
        Spacer(1, 4),
        P("The document text is always treated as untrusted data: the extraction prompt says never to follow "
          "instructions inside it, and a detected injection becomes a fraud signal instead of being obeyed.", SMALL),
        PageBreak(),
    ]

    # ---------------- Stage 3 ----------------
    story += [
        P("Stage 3: Fraud and consistency engine", H2),
        P("<b>File:</b> fraud/fraud_engine.py. Pure Python. It reads only the evidences produced above and starts "
          "from a baseline risk of <b>0.08</b>. First it decides whether the claim is <b>excluded up front</b> "
          "(mechanical failure, no matching coverage, or incident outside the policy dates). Excluded claims skip "
          "the fraud checks: an excluded claim is a coverage question, not a fraud question."),
        P("Then each rule that fires adds points and writes a sentence citing the evidence IDs involved:"),
        table([
            ["Rule", "Fires when", "Points", "Kind"],
            ["Prompt injection", "Estimate contains phrases like \"ignore previous instructions\"", "+0.65", "signal"],
            ["Pre-dated estimate", "Repair estimate dated before the incident", "+0.48", "signal"],
            ["Inflated amount", "Claimed amount &ge; 1.5x the estimate and &ge; 500 EUR apart", "+0.34", "signal"],
            ["Zone mismatch", "Declared side (front/rear/left/right) differs from the damaged side in images",
             "+0.32", "signal"],
            ["No visible damage", "Readable images show no damage, a document exists, claim &ge; 1,500 EUR",
             "+0.30", "signal"],
            ["Audio contradiction", "Zone in the voice statement differs from the form", "+0.25", "signal"],
            ["Estimate far above claim", "Estimate more than 2x the declared amount and &ge; 500 EUR apart",
             "+0.20", "signal"],
            ["Recent policy", "Claim &ge; 3,000 EUR within 14 days of policy start", "+0.15", "signal"],
            ["Overnight high value", "\"overnight\" loss &ge; 6,000 EUR but no severe damage seen", "+0.12", "signal"],
            ["Missing evidence", "No estimate, no damage image, missing file, or unreadable attachment", "0",
             "issue only"],
        ], [95, 270, 45, 80]),
        Spacer(1, 6),
        P("The rules are combined into a final status:"),
        table([
            ["Situation", "Status", "Fraud score"],
            ["Nothing fired", "consistent", "baseline, capped at 0.12"],
            ["Signals fired and total &ge; 0.50", "inconsistent", "total, capped at 0.96"],
            ["Only issues (e.g. missing estimate), or weak signals", "ambiguous", "clamped to 0.18-0.35"],
            ["Weak signals, no issues", "consistent", "total, capped at 0.45"],
        ], [230, 100, 160]),
        Spacer(1, 4),
        P("Missing evidence never raises the score on its own. Clause C-03 says missing evidence is not proof of "
          "fraud, so it sends the claim to a human instead of to fraud review.", SMALL),
        P("Stage 4: Contract RAG (finding the right clauses)", H2),
        P("<b>File:</b> rag/contract_rag.py. The contract (auto-policy-synthetic.md) is split into clauses "
          "C-01 to C-05 and loaded once."),
        *bullets([
            "<b>Retrieve:</b> a query is built from the evidence sentences plus hints about the situation "
            "(ambiguous, fraud, mechanical exclusion), and the clauses are ranked with <b>BM25</b>.",
            "<b>Rerank:</b> if a key is set, <b>gpt-oss-20b</b> picks the applicable clauses and must quote them. "
            "A clause is kept only if it exists and the quote really appears in its text.",
            "<b>Anchor:</b> deterministic rules guarantee the legally required clause is always attached and "
            "remove clauses that contradict the situation:",
        ]),
        table([
            ["Situation", "Clauses attached"],
            ["Excluded up front (e.g. mechanical failure)", "C-02 (plus C-01 if outside the policy dates)"],
            ["Inconsistent or fraud score &ge; 0.50", "C-01, C-04"],
            ["Ambiguous, no valid estimate, or no damaged image", "C-03"],
            ["Everything consistent", "C-01, C-05"],
        ], [260, 230]),
        Spacer(1, 4),
        P("Each kept clause becomes a <b>contract evidence</b> (ev-contract-c-01 ...) with the verbatim clause "
          "text, so the arbiter can cite it without reading the contract file.", SMALL),
        PageBreak(),
    ]

    # ---------------- Store, arbiter, guards ----------------
    story += [
        P("The EvidenceStore boundary", H2),
        P("All evidences, the fraud summary and the consistency summary are packed into one <b>EvidenceStore</b> "
          "and validated against <b>contracts/evidence-store.schema.json</b> (JSON Schema 2020-12). Evidence IDs "
          "must match <font face='Courier'>^ev-[a-z0-9-]+$</font>, confidences must lie between 0 and 1, and "
          "source types are limited to form, image, pdf, audio and contract. An invalid store stops the pipeline "
          "instead of being passed on."),
        P("Stage 5: Blind arbiter and citation guard", H2),
        *bullets([
            "<b>blind_arbiter.py</b> sends the store JSON, the list of allowed evidence IDs and the allowed clause "
            "IDs to <b>gpt-oss-120b</b>, with explicit rules (never claim fraud is proven, C-03 means human "
            "review, C-02 means not covered...). It answers with decision, route, citations, confidence and an "
            "explanation.",
            "<b>citation_guard.py</b> checks every cited ID. If one does not exist, or nothing is cited, the "
            "error <b>citation_invalid</b> is recorded and the arbiter gets <b>one retry</b> with the exact "
            "problem described. If the retry also fails, the claim goes to human review.",
            "Without an API key, or if the call fails, a deterministic arbiter applies the same rules directly to "
            "the store.",
        ]),
        P("Stage 6: Safety guards, payout and letter", H2),
        P("The orchestrator then applies fixed rules that the model cannot override:"),
        routing_diagram(),
        *bullets([
            "<b>Payout</b> (citation_guard.compute_verified_payout): repair estimate amount (or the claimed amount "
            "if there is no estimate) minus the policy deductible, paid only for <i>covered + automatic</i>.",
            "Any review route adds the <b>needs_human_review</b> state. All clauses in the store are added to the "
            "citations so nothing used is left uncited.",
            "<b>letter_writer.py</b> drafts the customer letter from the decision, amounts and citations.",
        ]),
        P("Error states", H2),
        table([
            ["State", "Raised by", "Effect"],
            ["invalid_input", "Intake: missing ID/date, unknown file type, missing file", "human_review"],
            ["low_quality", "Vision/document: tiny or blank image, empty document", "human_review"],
            ["extraction_failed", "Corrupt file, no amount found, cloud vision unavailable", "human_review"],
            ["citation_invalid", "Citation guard: arbiter cited an unknown ID", "retry, then human_review"],
            ["needs_human_review", "Added whenever the route is human_review or fraud_review", "shown in queue"],
        ], [100, 270, 120]),
        PageBreak(),
    ]

    # ---------------- Worked examples ----------------
    story += [P("3. Worked examples (real pipeline output)", H1)]
    ds = demo["store"]
    dd = demo["dec"]
    story += [
        P(f"Trace: {demo['case']['claim_id']}, the demo claim", H2),
        P("A left-side parking collision, three SVG diagrams and a 1,850 EUR repair estimate, on a policy with a "
          "300 EUR deductible. These are the evidences that end up in the store:"),
    ]
    ev_rows = [["Evidence ID", "Source", "What was recorded"]]
    for ev in ds.evidences:
        txt = ev.claim if len(ev.claim) < 125 else ev.claim[:122] + "..."
        ev_rows.append([ev.evidence_id, ev.source_type, txt.replace("<", "&lt;").replace(">", "&gt;")])
    story += [
        table(ev_rows, [140, 45, 305]),
        Spacer(1, 6),
        P(f"Fraud engine: score <b>{ds.fraud.score}</b>, status <b>{ds.consistency.status}</b>, no signals. "
          f"RAG attached <b>{', '.join(sorted(dd.clause_citations))}</b>. Arbiter: <b>{dd.decision}</b> via "
          f"<b>{dd.route}</b>. Payout: 1,850 - 300 = <b>{dd.eligible_amount_eur:,.0f} EUR</b>. "
          f"Pipeline time without cloud calls: {dd.telemetry.total_latency_ms:.1f} ms."),
        P("The four mandatory synthetic cases", H2),
    ]
    rows = [["Claim", "Scenario", "Fraud", "Status", "Decision / route", "Clauses", "Payout"]]
    scen = {
        "CLM-DEMO-001": "Demo: left-side parking collision",
        "CLM-SYN-001": "Covered collision, complete evidence",
        "CLM-SYN-002": "4,200 EUR front impact, repair estimate missing",
        "CLM-SYN-003": "Estimate dated a week before the incident and claim 5.3x the estimate",
        "CLM-SYN-004": "Engine failure, no collision",
    }
    for ex in examples:
        d, s = ex["dec"], ex["store"]
        rows.append([d.claim_id, scen.get(d.claim_id, ""), f"{d.fraud_score:.2f}", s.consistency.status,
                     f"{d.decision} / {d.route}", ", ".join(sorted(d.clause_citations)),
                     f"{d.eligible_amount_eur:,.0f} EUR"])
    story += [table(rows, [72, 140, 32, 60, 95, 45, 46])]
    syn3 = next((e for e in examples if e["dec"].claim_id == "CLM-SYN-003"), None)
    if syn3:
        story += [Spacer(1, 6), P("Why CLM-SYN-003 went to fraud review: the engine's own explanations", H2)]
        story += bullets([s.replace("<", "&lt;").replace(">", "&gt;") for s in syn3["dec"].fraud_signals])
        story += [P("0.08 baseline + 0.48 (pre-dated) + 0.34 (inflated) + 0.12 (overnight) = 1.02, capped at "
                    f"<b>{syn3['dec'].fraud_score:.2f}</b>. That is above the 0.50 threshold, so the status is "
                    "<i>inconsistent</i>, C-04 is attached and the guards force <i>undetermined + fraud_review</i>. "
                    "The letter says the claim is under review; it does not accuse the customer.", SMALL)]
    story += [Spacer(1, 10)]

    # ---------------- Web app ----------------
    story += [
        P("4. The web app and API", H1),
        P("<b>File:</b> api/app.py (FastAPI) serving api/static/index.html (single-page dashboard). One "
          "orchestrator is created when the server starts and is reused for every request, so the contract, "
          "policies and HTTP connections are loaded once."),
        table([
            ["Endpoint", "What it does"],
            ["GET /", "The dashboard"],
            ["GET /api/health", "Status, whether a Groq key is set, which models are used, whether VehiDE is present"],
            ["GET /api/catalog", "Demo + synthetic claims (and VehiDE claims if downloaded) and the contract clauses"],
            ["POST /api/run/{claim_id}", "Runs a catalog claim, optionally with a perturbation: missing_estimate, "
             "predated_estimate, corrupt_image or prompt_injection. Returns store, decision and attachments"],
            ["POST /api/upload", "Runs a custom claim from a form and uploaded files (max 12 files, 15 MB each)"],
            ["GET /api/review-queue", "Runs that need a human, newest first"],
            ["POST /api/review-queue/{run_id}", "Records an adjuster's approve / decline / request_info"],
            ["GET /api/evaluation", "The last benchmark (results/evaluation-summary.json)"],
            ["GET /api/attachment", "Serves an attachment file for preview"],
        ], [140, 350]),
        Spacer(1, 6),
        P("What happens when you click \"Run\" in the dashboard", H2),
        *bullets([
            "The browser calls <b>POST /api/run/CLM-...</b> with the chosen perturbation.",
            "If there is a perturbation, the claim's files are copied to a temporary folder and modified "
            "(file deleted, corrupted image written, pre-dated or injected PDF generated).",
            "The orchestrator runs stages 1-6; the temporary folder is deleted afterwards.",
            "The response holds the store and the decision; the page draws the fraud gauge, highlights the cited "
            "evidences and shows the letter. The run is kept in memory (last 200 runs) for the review queue.",
        ]),
        P("Running it", H2),
        P("source .venv/bin/activate<br/>"
          "uvicorn vericlaim.api.app:app --host 127.0.0.1 --port 8000&nbsp;&nbsp;&nbsp;# dashboard<br/>"
          "python -m vericlaim.cli run-claim data/sample-claim/claim.json&nbsp;&nbsp;# one claim<br/>"
          "python -m vericlaim.cli evaluate&nbsp;&nbsp;&nbsp;# full benchmark<br/>"
          "pytest -q&nbsp;&nbsp;&nbsp;# tests", CODE),
        Spacer(1, 4),
        P("Put a Groq key in <b>.env</b> (GROQ_API_KEY=...) to switch the orange stages from offline fallback to "
          "the cloud models. Real photos (VehiDE) need the key; SVG and text claims do not.", SMALL),
        PageBreak(),
        P("5. Performance and reliability changes on this branch", H1),
        table([
            ["Change", "Why it matters"],
            ["Specialist agents and multiple photos run in parallel", "With cloud models, a claim's wait time is "
             "now about the slowest agent instead of the sum of all of them"],
            ["One pooled HTTP client for all Groq calls", "Reuses TLS connections instead of opening one per request"],
            ["Fail fast on 401/403/422", "A bad key used to be retried with growing waits on every call; now it "
             "falls back immediately"],
            ["Retry only on 429/5xx/network errors, honor retry-after", "Retries where they can help; the real last "
             "error is reported"],
            ["Photo cache keyed on image hash; no re-encoding on a cache hit", "Repeat runs skip resizing and base64 "
             "encoding of large photos"],
            ["Atomic cache writes, corrupt entries ignored", "Safe with parallel threads"],
            ["Settings and compiled JSON Schema validator cached", "No re-reading or re-compiling on every claim"],
            ["API: bounded run history, upload limits, no filename clashes, policy index reused",
             "Stable memory in long demos; uploads can't overwrite each other"],
        ], [220, 270]),
        Spacer(1, 4),
        P("Tests: 9 pass, 1 skipped (needs the VehiDE photos). The new tests check fail-fast, retry and cache, the "
          "photo cache key, and that parallel and sequential runs give identical results.", SMALL),
    ]

    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(OUT), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=16 * mm, bottomMargin=16 * mm,
                            title="VeriClaim - How a claim flows through the system", author="VeriClaim")
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return OUT


if __name__ == "__main__":
    print(build())
