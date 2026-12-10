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
os.environ.setdefault("VERICLAIM_WARM_UP_MODEL", "false")
os.environ.setdefault("VERICLAIM_EXTRACT_ON_SUBMIT", "false")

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


def scene(seed: int, size=(1200, 900), quality: int = 90):
    """Make a test photo with a clear structure (coloured blocks), as JPEG bytes. The same seed always gives the
    same picture and different seeds give unrelated pictures, so perceptual hashes behave like on real photos
    (random noise does not).
    """
    import random

    from PIL import Image, ImageDraw

    rng = random.Random(seed)
    img = Image.new("RGB", size, tuple(rng.randrange(256) for _ in range(3)))
    draw = ImageDraw.Draw(img)
    for _ in range(12):
        x, y = rng.randrange(size[0]), rng.randrange(size[1])
        draw.rectangle([x, y, x + rng.randrange(80, 500), y + rng.randrange(80, 400)],
                       fill=tuple(rng.randrange(256) for _ in range(3)))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


class FakeDetector:
    """Returns fixed boxes, and remembers the minimum score it was asked for."""

    name = "fake-detector"

    def __init__(self, detections=(), error: Exception | None = None):
        self.detections = list(detections)
        self.error = error
        self.min_scores: list[float] = []

    def detect(self, image, min_score):
        """Return the fixed boxes scoring at least min_score, or raise the configured error."""
        self.min_scores.append(min_score)
        if self.error:
            raise self.error
        return [d for d in self.detections if d.score >= min_score]


class FakeLocator:
    """Puts every box on the same fixed panel (or on none), and remembers the boxes it was given."""

    name = "fake-locator"

    def __init__(self, hit=None, error: Exception | None = None):
        self.hit = hit
        self.error = error
        self.boxes: list[list] = []

    def locate(self, image, boxes):
        """Return the fixed panel for each box, or raise the configured error."""
        self.boxes.append(list(boxes))
        if self.error:
            raise self.error
        return [self.hit for _ in boxes]


def box(damage_type: str, score: float):
    """A damage box with a fixed position, for the fake detector."""
    from vericlaim.agents.detector import Detection

    return Detection(damage_type=damage_type, score=score, box=(10.0, 20.0, 300.0, 400.0))


# --------------------------------------------------------------------------- Postgres (vericlaim_test database)


def _test_db_ready() -> bool:
    """Create the vericlaim_test database if needed. Returns False when Postgres is not running, so the database
    tests are skipped.
    """
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url
    from sqlalchemy.exc import OperationalError

    from vericlaim.config import get_settings

    url = make_url(get_settings().database_url)
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            if not conn.execute(text("select 1 from pg_database where datname = :n"), {"n": url.database}).scalar():
                conn.execute(text(f'create database "{url.database}"'))
        return True
    except OperationalError:
        return False
    finally:
        admin.dispose()


POSTGRES_READY = _test_db_ready()
needs_postgres = pytest.mark.skipif(not POSTGRES_READY, reason="Postgres not reachable")


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """A test client for the API, on an empty test database, that saves uploaded files in a temporary folder.
    """
    from fastapi.testclient import TestClient

    from vericlaim.api import app
    from vericlaim.config import get_settings
    from vericlaim.db import init_db

    monkeypatch.setattr(type(get_settings()), "uploads_dir", property(lambda self: tmp_path / "uploads"))
    init_db(reset=True)
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def loaded(client):
    """The same test client, with the synthetic dataset loaded in the database."""
    from vericlaim.config import get_settings
    from vericlaim.db import new_session
    from vericlaim.store import load_dataset

    with new_session() as session:
        load_dataset(session, get_settings())
    return client


def query(sql: str):
    """Run a SQL query on the test database and return all the rows."""
    from sqlalchemy import text

    from vericlaim.db import get_engine

    with get_engine().connect() as conn:
        return conn.execute(text(sql)).all()
