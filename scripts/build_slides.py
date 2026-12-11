"""Build the defense slide deck (PPTX) and convert it to PDF.

Usage: ``python scripts/build_slides.py``. Requires python-pptx and LibreOffice.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from pptx import Presentation
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "report"
PPTX = REPORT_DIR / "vericlaim-slides.pptx"
PDF = REPORT_DIR / "vericlaim-slides.pdf"

SLIDES: list[tuple[str, list[str]]] = [
    (
        "VeriClaim — explainable claim triage",
        [
            "Team singularity — ayoub bounader · ahmed bounadar",
            "HackShield Graduate Hackathon 2026 — Data & AI",
            "Car-insurance claim → traceable decision",
            "All data synthetic; prototype, not a real insurance decision",
        ],
    ),
    (
        "The problem",
        [
            "A claim folder mixes a form, photos, a repair estimate and a policy",
            "The hard part is not reading one document: it is making every",
            "conclusion verifiable — evidence cited, clauses cited, no invention",
            "Deliverables: decision, route, fraud score, citations, letter",
        ],
    ),
    (
        "Pipeline (code-orchestrated)",
        [
            "validate → form · document · image specialists (parallel)",
            "→ EvidenceStore (schema-validated, duplicate IDs rejected)",
            "→ consistency audit → clause retrieval (BM25 + optional rerank)",
            "→ fraud signals → deterministic rules → blind arbiter → letter",
            "The orchestrator is Python; no model chooses the steps",
        ],
    ),
    (
        "Safety by construction",
        [
            "Blind arbiter: sees only the evidence store, never raw files",
            "Test deletes every raw attachment; the decision is unchanged",
            "3-level citation validation: exists · supported by text · clause real",
            "Invalid citations rejected and regenerated; rules win over the LLM",
            "Missing evidence is not fraud: route to human review (C-03)",
        ],
    ),
    (
        "Measured results",
        [
            "Official cases 4/4 · held-out benchmark 40/40 · perturbations 9/9 · 229 tests",
            "0 decisions with invalid citations · 0 unsafe automatic payments",
            "229 automated tests: contracts, agents, fraud, arbiter, upload, eval",
            "Fraud P/R/F1 1.00 on the small pack; latency ~5 ms/claim offline",
            "VehiDE 400 validation: own 304/400 @0.15; public two-class 387/400",
        ],
    ),
    (
        "Vision and documents",
        [
            "SVG drawings: colour-band overlay detection, zone, severity, labels",
            "Real photos: own 7-class detector (mAP50 0.31, 76% detection @0.15)",
            "Public 2-class model: 96.8% detection; audio: Whisper base, French",
            "Documents: text/PDF parser, RapidOCR for scans, pypdfium2 for PDFs",
            "OCR numeric repair: “185o” → “1850”, compact labels for lost spaces",
        ],
    ),
    (
        "Fraud and decision",
        [
            "6 weighted signals: amount, severity, circumstances, backdating,",
            "reporting delay, declared-vs-detected zones — each cites evidence",
            "Score bands 0.30 / 0.60; coverage-first routing; deductible math",
            "Covered · not covered · human review · fraud review — never an accusation",
        ],
    ),
    (
        "Limits and next steps",
        [
            "Audio: French-only, demoed on synthetic TTS; no speaker verification",
            "Photo model gives two/seven damage classes but no zone localisation",
            "Fraud metrics on a tiny self-labelled pack: mechanism, not proof",
            "Next: parts segmentation, real audio, authenticated intake, hosted demo",
        ],
    ),
    (
        "Demo",
        [
            "vericlaim run data/sample-claim --out results/example-decision.json",
            "vericlaim run data/sample-voice-claim   # audio modality",
            "vericlaim eval        # cases + perturbations + metrics",
            "vericlaim demo        # demo · uploader · évaluation · file de revue",
            "python scripts/run_benchmark.py   # 40-claim held-out benchmark",
            "Report: report/vericlaim-report.pdf · Résumé FR: vericlaim-resume-fr.pdf",
        ],
    ),
]


def build_pptx() -> None:
    presentation = Presentation()
    presentation.slide_width = Inches(13.333)
    presentation.slide_height = Inches(7.5)
    layout = presentation.slide_layouts[1]
    for title, lines in SLIDES:
        slide = presentation.slides.add_slide(layout)
        slide.shapes.title.text = title
        slide.shapes.title.text_frame.paragraphs[0].font.size = Pt(30)
        body = slide.placeholders[1].text_frame
        body.clear()
        for index, line in enumerate(lines):
            paragraph = body.paragraphs[0] if index == 0 else body.add_paragraph()
            paragraph.text = line
            paragraph.font.size = Pt(18)
            paragraph.space_after = Pt(6)
    presentation.save(PPTX)


def convert_pdf() -> None:
    for candidate in ("soffice", "libreoffice"):
        binary = shutil.which(candidate)
        if binary:
            break
    else:
        raise SystemExit("LibreOffice not found")
    subprocess.run(
        [
            binary,
            "--headless",
            "--convert-to",
            "pdf",
            "--outdir",
            str(REPORT_DIR),
            str(PPTX),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )


def main() -> int:
    build_pptx()
    convert_pdf()
    print(f"slides written to {PDF}")
    return 0 if PDF.is_file() else 1


if __name__ == "__main__":
    raise SystemExit(main())
