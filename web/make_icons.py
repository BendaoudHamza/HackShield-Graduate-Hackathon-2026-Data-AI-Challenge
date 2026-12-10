"""Generate the favicon and Apple touch icon from web/src/assets/brand/vericlaim-mark-blue.png.

The source file is never modified: the mark is only trimmed of its transparent margin, centred on a
square and resized (no recolouring, no redrawing). Outputs go to web/public/, which Vite copies into
web/dist/. Run from the repo root: .venv/Scripts/python.exe web/make_icons.py
"""

from pathlib import Path

from PIL import Image

WEB = Path(__file__).resolve().parent
SOURCE = WEB / "src" / "assets" / "brand" / "vericlaim-mark-blue.png"
PUBLIC = WEB / "public"


def square(mark: Image.Image, margin: float, background: tuple[int, int, int, int]) -> Image.Image:
    """Mark centred on a square canvas with `margin` (share of the side) on each edge."""
    art = mark.crop(mark.getchannel("A").getbbox())
    side = round(max(art.size) / (1 - 2 * margin))
    canvas = Image.new("RGBA", (side, side), background)
    canvas.alpha_composite(art, ((side - art.width) // 2, (side - art.height) // 2))
    return canvas


def main() -> None:
    mark = Image.open(SOURCE).convert("RGBA")
    PUBLIC.mkdir(exist_ok=True)
    clear = square(mark, 0.04, (0, 0, 0, 0))
    clear.resize((32, 32), Image.LANCZOS).save(PUBLIC / "favicon-32.png")
    clear.resize((192, 192), Image.LANCZOS).save(PUBLIC / "icon-192.png")
    clear.save(PUBLIC / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])
    # iOS fills transparency with black, so the touch icon gets a white background and a wider margin.
    touch = square(mark, 0.14, (255, 255, 255, 255)).convert("RGB")
    touch.resize((180, 180), Image.LANCZOS).save(PUBLIC / "apple-touch-icon.png")
    print("wrote", sorted(p.name for p in PUBLIC.iterdir()))


if __name__ == "__main__":
    main()
