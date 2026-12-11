"""Build the project report: figures -> self-contained HTML -> PDF (headless Edge or Chrome, no Node).

    python docs/report/build.py                       # figures + PDF
    python docs/report/build.py --preview <folder>    # also one PNG per page (needs pypdfium2) to check the layout

Every figure is drawn from a committed results file (the same functions as eval/figures.py), so a clean clone
rebuilds the same report. The source is report.html; <!--svg:figures/x.svg--> markers are replaced by the SVG itself
so its text is set in the page's IBM Plex fonts.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from eval import figures as F  # noqa: E402

FIG = HERE / "figures"
PDF = HERE / "VeriClaim-report-reLU.pdf"
BROWSERS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/microsoft-edge"]


def load(rel: str) -> dict:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def vision_ap(plt, out: Path) -> None:
    """Per-class AP50 on the VehiDE test split, fine-tuned YOLO26s vs zero-shot YOLO-World."""
    m = load("eval/vision/results/detector_metrics.json")
    zs = {c["class"]: c["ap50"] for c in m["zeroshot"]["per_class"]}
    rows = sorted(m["finetuned"]["per_class"], key=lambda c: -c["ap50"])
    names = [r["class"] for r in rows]
    ft, z = [r["ap50"] for r in rows], [zs[n] for n in names]
    fig, ax = plt.subplots(figsize=(6.2, 3.5))
    F._hgrid(ax, "x")
    ys = list(range(len(names)))
    ax.set_xlim(0, 1.0)
    ax.set_ylim(len(names) - 0.5, -0.5)
    ax.set_yticks(ys, names)
    ax.spines["left"].set_visible(False)
    ax.set_xlabel("AP50 on the VehiDE test split (2,322 images)")
    F._legend(ax, [("YOLO26s fine-tuned on VehiDE", F.SERIES[0]), ("YOLO-World v2 s, zero-shot", F.SERIES[1])])
    fig.tight_layout()
    w, gap = F.thickness(ax, 1.0, 2, horizontal=True)
    off = w / 2 + gap / 2
    for vals, colour, sign in ((ft, F.SERIES[0], -1), (z, F.SERIES[1], 1)):
        F.bars(ax, [y + sign * off for y in ys], vals, w, colour, horizontal=True, radius_px=3)
        for y, v in zip(ys, vals, strict=True):
            text = str(Decimal(str(v)).quantize(Decimal("0.001"), ROUND_HALF_UP))  # as in eval/vision/README.md
            ax.annotate(text, (v, y + sign * off), xytext=(4, 0), textcoords="offset points", va="center",
                        fontsize=7.5, color=F.INK if colour == F.SERIES[0] else F.INK2)
    F._save(fig, out, "vision_ap50")
    plt.close(fig)


def docpert_fields(plt, out: Path) -> None:
    """Quote fields read exactly, per document perturbation (6 cases each)."""
    f = load("results/eval/docpert/field_extraction.json")["by_perturbation_quote_fields"]
    perts = ["pdf_text", "scan_200dpi", "scan_45dpi", "truncated_pdf"]
    label = {"pdf_text": "PDF, text layer", "scan_200dpi": "scan 200 DPI (OCR)", "scan_45dpi": "scan 45 DPI (OCR)",
             "truncated_pdf": "truncated PDF"}
    amount = [f[f"{p}|quote_amount_eur"]["exact"] for p in perts]
    date = [f[f"{p}|quote_date"]["exact"] for p in perts]
    n = f["pdf_text|quote_amount_eur"]["n"]
    fig, ax = plt.subplots(figsize=(6.2, 2.9))
    F._hgrid(ax, "x")
    ys = list(range(len(perts)))
    ax.set_xlim(0, n + 0.6)
    ax.set_xticks(range(n + 1))
    ax.set_ylim(len(perts) - 0.5, -0.5)
    ax.set_yticks(ys, [label[p] for p in perts])
    ax.spines["left"].set_visible(False)
    ax.set_xlabel(f"quotes whose field was read exactly (of {n})")
    F._legend(ax, [("quote amount", F.SERIES[0]), ("quote date", F.SERIES[1])])
    fig.tight_layout()
    w, gap = F.thickness(ax, 1.0, 2, horizontal=True)
    off = w / 2 + gap / 2
    for vals, colour, sign in ((amount, F.SERIES[0], -1), (date, F.SERIES[1], 1)):
        F.bars(ax, [y + sign * off for y in ys], vals, w, colour, horizontal=True)
        for y, v in zip(ys, vals, strict=True):
            ax.annotate(str(v), (v, y + sign * off), xytext=(4, 0), textcoords="offset points", va="center",
                        fontsize=8)
    F._save(fig, out, "docpert_fields")
    plt.close(fig)


def make_figures() -> None:
    plt = F._plt()
    hidden, docpert = FIG / "hidden", FIG / "docpert"
    for d in (FIG, hidden, docpert):
        d.mkdir(parents=True, exist_ok=True)
    m = load("results/eval/hidden/metrics.json")
    F.routing_matrix(plt, m, hidden)
    F.fraud_threshold(plt, m, hidden)
    F.fraud_histogram(plt, m, hidden)
    F.stage_latency(plt, load("results/eval/docpert/metrics.json"), docpert)
    vision_ap(plt, FIG)
    docpert_fields(plt, FIG)
    for p in FIG.rglob("*.png"):  # the report uses the SVGs only
        p.unlink()


def inline(src: Path) -> str:
    html = src.read_text(encoding="utf-8")

    def svg(match: re.Match) -> str:
        text = (HERE / match.group(1)).read_text(encoding="utf-8")
        text = text[text.index("<svg"):]
        text = re.sub(r'<svg([^>]*?) width="[^"]+" height="[^"]+"', r'<svg\1', text, count=1)
        return text.replace("<svg", '<svg class="fig" role="img"', 1)

    html = re.sub(r"<!--svg:([^>]+?)-->", svg, html)
    return html.replace("<head>", f'<head><base href="{HERE.as_uri()}/">', 1)


def print_pdf(html: str, pdf: Path) -> None:
    browser = next((b for b in BROWSERS if Path(b).exists()), None) or shutil.which("msedge") or shutil.which("chrome")
    if not browser:
        raise SystemExit("no Edge or Chrome found")
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "report.html"
        page.write_text(html, encoding="utf-8")
        subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                        "--allow-file-access-from-files", f"--user-data-dir={tmp}/profile",
                        "--virtual-time-budget=5000", f"--print-to-pdf={pdf}", page.as_uri()],
                       check=True, capture_output=True, timeout=120)
    print(f"PDF written to {pdf.relative_to(ROOT)}")


def preview(pdf: Path, out: Path) -> None:
    import pypdfium2 as pdfium

    out.mkdir(parents=True, exist_ok=True)
    doc = pdfium.PdfDocument(str(pdf))
    for i, page in enumerate(doc, 1):
        page.render(scale=1.4).to_pil().save(out / f"page-{i:02d}.png")
    print(f"{len(doc)} pages rendered to {out}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--preview", type=Path, help="folder for one PNG per page")
    ap.add_argument("--no-figures", action="store_true", help="reuse docs/report/figures")
    args = ap.parse_args(argv)
    if not args.no_figures:
        make_figures()
    print_pdf(inline(HERE / "report.html"), PDF)
    if args.preview:
        preview(PDF, args.preview)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
