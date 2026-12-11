"""Build the VeriClaim report and French summary as designed PDFs.

Markdown + raw HTML -> styled HTML (python-markdown) -> PDF (headless Chrome) ->
page numbers and metadata (pypdf). Charts come from ``scripts/charts.py``.

Run from the repository root: ``python scripts/build_report.py``.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import markdown
import pypdf

from charts import build_charts
from pdf_tools import html_to_pdf, stamp_page_numbers

ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "report"
STYLE = REPORT_DIR / "style.css"

DOCUMENTS = (
    (
        "source.md",
        "vericlaim-report",
        "VeriClaim — from claim file to a defensible decision",
        "en",
    ),
    (
        "source-fr.md",
        "vericlaim-report-fr",
        "VeriClaim — du dossier de sinistre à une décision défendable",
        "fr",
    ),
)


def build_html(source: Path, html: Path, css: str, lang: str) -> None:
    text = source.read_text(encoding="utf-8")
    body = markdown.markdown(
        text,
        extensions=["tables", "sane_lists", "fenced_code", "md_in_html"],
    )
    html.write_text(
        f"<!doctype html><html lang='{lang}'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"<style>{css}</style></head><body>{body}</body></html>",
        encoding="utf-8",
    )


def main() -> int:
    if not STYLE.is_file():
        print("missing report/style.css")
        return 1
    css = STYLE.read_text(encoding="utf-8")
    built = build_charts()
    print(f"charts: {len(built)} files")
    for source_name, stem, title, lang in DOCUMENTS:
        source = REPORT_DIR / source_name
        if not source.is_file():
            print(f"skip missing {source}")
            continue
        html = REPORT_DIR / f"{stem}.html"
        pdf = REPORT_DIR / f"{stem}.pdf"
        try:
            build_html(source, html, css, lang)
            html_to_pdf(html, pdf)
            stamp_page_numbers(
                pdf,
                start_page=2,
                title=title,
                subject="VeriClaim — HackShield Graduate Hackathon 2026",
            )
        finally:
            html.unlink(missing_ok=True)
        pages = len(pypdf.PdfReader(str(pdf)).pages)
        print(f"report written to {pdf} ({pages} pages)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
