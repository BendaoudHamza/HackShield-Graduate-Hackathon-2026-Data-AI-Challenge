"""Print HTML to PDF with Chrome and stamp page numbers with pypdf/Pillow."""

from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
from pathlib import Path

import pypdf
from PIL import Image, ImageDraw, ImageFont
from matplotlib import font_manager


def find_chrome() -> str:
    for candidate in (
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
        "/usr/bin/google-chrome",
    ):
        path = shutil.which(candidate) if "/" not in candidate else candidate
        if path and Path(path).exists():
            return path
    raise SystemExit(
        "Chrome/Chromium not found; install it to build the PDF deliverables"
    )


def html_to_pdf(html_path: Path, pdf_path: Path) -> None:
    """Render a local HTML file to PDF with headless Chrome."""
    chrome = find_chrome()
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        subprocess.run(
            [
                chrome,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                "--no-pdf-header-footer",
                "--run-all-compositor-stages-before-draw",
                "--virtual-time-budget=5000",
                f"--print-to-pdf={tmp_path}",
                html_path.resolve().as_uri(),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        shutil.move(str(tmp_path), str(pdf_path))
    finally:
        tmp_path.unlink(missing_ok=True)


def _font_path() -> str:
    try:
        return font_manager.findfont("Noto Sans", fallback_to_default=True)
    except Exception:  # pragma: no cover - defensive
        return "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def stamp_page_numbers(
    pdf_path: Path,
    *,
    start_page: int = 1,
    title: str = "",
    author: str = "Team singularity",
    subject: str = "VeriClaim",
) -> None:
    """Add a page number in the bottom-right margin and PDF metadata."""
    reader = pypdf.PdfReader(str(pdf_path))
    total = len(reader.pages)
    writer = pypdf.PdfWriter()
    writer.append(reader)

    font_path = _font_path()
    for index, page in enumerate(writer.pages):
        number = index + 1
        if number < start_page:
            continue
        width = float(page.mediabox.width)
        height = float(page.mediabox.height)
        dpi = 150
        px_width = int(round(width / 72 * dpi))
        px_height = int(round(height / 72 * dpi))
        image = Image.new("RGBA", (px_width, px_height), (255, 255, 255, 0))
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(font_path, 17)
        text = f"{number} / {total}"
        left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
        text_width = right - left
        text_height = bottom - top
        x = px_width - text_width - 88
        y = px_height - 84
        draw.rectangle(
            [x - 12, y - 7, x + text_width + 12, y + text_height + 7],
            fill=(255, 255, 255, 255),
        )
        draw.text((x, y), text, font=font, fill=(110, 122, 138, 255))
        buffer = io.BytesIO()
        image.save(buffer, format="PDF", resolution=dpi)
        buffer.seek(0)
        overlay = pypdf.PdfReader(buffer).pages[0]
        page.merge_page(overlay)

    writer.add_metadata(
        {
            "/Title": title or pdf_path.stem,
            "/Author": author,
            "/Subject": subject,
            "/Creator": "VeriClaim report builder (Chrome + pypdf)",
        }
    )
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        with tmp_path.open("wb") as handle:
            writer.write(handle)
        shutil.move(str(tmp_path), str(pdf_path))
    finally:
        tmp_path.unlink(missing_ok=True)
