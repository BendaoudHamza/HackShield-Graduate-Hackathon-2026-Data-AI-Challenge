from __future__ import annotations

import io
import json
import os
from datetime import date
from pathlib import Path

import pytest

os.environ.setdefault("VERICLAIM_DATABASE_URL",
                      "postgresql+psycopg://vericlaim:vericlaim@localhost:5432/vericlaim_test")
os.environ["VERICLAIM_TODAY"] = "2026-12-10"

from vericlaim.intake import Policy  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
DATASET = REPO / "data" / "synthetic-dataset"
TODAY = date(2026, 12, 10)


@pytest.fixture(scope="session")
def policies() -> dict[str, Policy]:
    """The 4 policies of policies.json, read once for all the tests."""
    return {p["policy_id"]: Policy(**p) for p in json.loads((DATASET / "policies.json").read_text())}


@pytest.fixture(scope="session")
def dataset_claims() -> list[dict]:
    """The 4 claims of claims.json."""
    return json.loads((DATASET / "claims.json").read_text())


def photo(size=(1200, 900), brightness: int | None = None) -> bytes:
    """Make a test JPEG photo (random noise). `brightness` makes it darker: 40 gives a photo that is too dark.
    """
    from PIL import Image

    img = Image.effect_noise(size, 60).convert("RGB")
    if brightness is not None:
        img = img.point(lambda v: v * brightness // 255)
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    return buf.getvalue()


def estimate_pdf() -> bytes:
    """Make a test PDF repair estimate in French: total 1 850,00 EUR, dated 18/11/2026."""
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    for line in ["GARAGE DU CENTRE - DEVIS", "Date: 18/11/2026", "Porte arriere gauche - reparation",
                 "Total TTC: 1 850,00 EUR"]:
        pdf.cell(0, 10, line, new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())
