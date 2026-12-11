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
REPORT_DIR = ROOT / "report"
DOCUMENTS = (
    ("source.md", "vericlaim-report"),
    ("resume-fr.md", "vericlaim-resume-fr"),
)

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


def build_html(source: Path, html: Path) -> None:
    text = source.read_text(encoding="utf-8")
    body = markdown.markdown(text, extensions=["tables", "sane_lists"])
    html.write_text(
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


def build_pdf(html: Path) -> Path:
    subprocess.run(
        [
            find_libreoffice(),
            "--headless",
            "--convert-to",
            "pdf",
            "--outdir",
            str(REPORT_DIR),
            str(html),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    return html.with_suffix(".pdf")


def main() -> int:
    built: list[Path] = []
    for source_name, stem in DOCUMENTS:
        source = REPORT_DIR / source_name
        if not source.is_file():
            continue
        html = REPORT_DIR / f"{stem}.html"
        build_html(source, html)
        try:
            built.append(build_pdf(html))
        finally:
            html.unlink(missing_ok=True)
    if not built:
        print("no report source found")
        return 1
    for path in built:
        print(f"report written to {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
