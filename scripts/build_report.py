"""Build the PDF report from its Markdown source.

Markdown -> styled HTML (python-markdown) -> PDF (LibreOffice headless).
Run from the repository root: ``python scripts/build_report.py``.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "report" / "source.md"
HTML = ROOT / "report" / "vericlaim-report.html"
PDF = ROOT / "report" / "vericlaim-report.pdf"

_CSS = """
body { font-family: 'Liberation Sans', Arial, sans-serif; font-size: 10.5pt;
       color: #1d2733; margin: 28px 34px; line-height: 1.45; }
h1 { font-size: 20pt; color: #0b1f33; border-bottom: 2px solid #0b1f33;
     padding-bottom: 6px; }
h2 { font-size: 13.5pt; color: #0b1f33; margin-top: 22px;
     border-bottom: 1px solid #c9d2db; padding-bottom: 3px; }
table { border-collapse: collapse; width: 100%; margin: 10px 0 16px; }
th, td { border: 1px solid #b9c4cf; padding: 5px 8px; text-align: left;
         font-size: 9.5pt; }
th { background: #eef2f6; }
code { background: #f2f5f8; padding: 1px 4px; font-size: 9.5pt; }
li { margin-bottom: 3px; }
"""


def build_html() -> None:
    text = SOURCE.read_text(encoding="utf-8")
    body = markdown.markdown(text, extensions=["tables", "sane_lists"])
    HTML.write_text(
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<style>{_CSS}</style></head><body>{body}</body></html>",
        encoding="utf-8",
    )


def find_libreoffice() -> str:
    for candidate in ("soffice", "libreoffice"):
        path = shutil.which(candidate)
        if path:
            return path
    raise SystemExit("LibreOffice not found; install it to build the PDF report")


def build_pdf() -> None:
    subprocess.run(
        [
            find_libreoffice(),
            "--headless",
            "--convert-to",
            "pdf",
            "--outdir",
            str(ROOT / "report"),
            str(HTML),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )


def main() -> int:
    build_html()
    try:
        build_pdf()
    finally:
        HTML.unlink(missing_ok=True)
    if not PDF.is_file():
        print("PDF was not produced")
        return 1
    print(f"report written to {PDF}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
