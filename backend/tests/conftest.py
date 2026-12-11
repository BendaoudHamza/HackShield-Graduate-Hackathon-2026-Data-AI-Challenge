from __future__ import annotations

import io
import json
import os
import uuid
from datetime import date
from pathlib import Path

import pytest

os.environ.setdefault("VERICLAIM_DATABASE_URL",
                      "postgresql+psycopg://vericlaim:vericlaim@localhost:5432/vericlaim_test")
os.environ["VERICLAIM_TODAY"] = "2026-12-10"
os.environ.setdefault("VERICLAIM_WARM_UP_MODEL", "false")
os.environ.setdefault("VERICLAIM_EXTRACT_ON_SUBMIT", "false")
os.environ.setdefault("VERICLAIM_ANALYSE_ON_SUBMIT", "false")
os.environ.setdefault("VERICLAIM_TRANSCRIBE_VOICE", "false")  # no speech model in tests; test_audio_agent.py fakes it
os.environ.setdefault("VERICLAIM_READ_STATEMENT", "false")  # nor Ollama for the statement's facts
os.environ.setdefault("VERICLAIM_CHECK_PHOTO_CONTENT", "false")  # test photos are noise; see test_photo_content.py
os.environ.setdefault("VERICLAIM_REQUIRE_LOGIN", "true")  # the login tests; test_no_login.py turns it off
os.environ.setdefault("VERICLAIM_CHECK_CONDITIONS", "false")
# Never send a test's trace to Langfuse, even with keys in backend/.env (the environment wins over the file).
for _key in ("PUBLIC_KEY", "SECRET_KEY", "HOST"):
    os.environ[f"VERICLAIM_LANGFUSE_{_key}"] = ""

from vericlaim.intake import Policy  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
DATASET = REPO / "data" / "synthetic-dataset"
# expected-results.json, by claim id: the decision each of the 4 synthetic claims must get
EXPECTED = {e["claim_id"]: e for e in json.loads((DATASET / "expected-results.json").read_text())}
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
        sign_in(c, "admin")  # most tests read staff routes; the access tests use their own clients
        yield c


DEMO_PASSWORD = "vericlaim-demo"


def sign_in(client, username: str) -> dict[str, str]:
    """Sign the test client in as one of the demo accounts (the session cookie is kept by the client). Returns
    an Authorization header for the same session, to send one request as this person from another client.
    """
    answer = client.post("/auth/login", json={"username": username, "password": DEMO_PASSWORD})
    assert answer.status_code == 200, answer.text
    return {"Authorization": f"Bearer {answer.headers['x-session-token']}"}


def staff_headers(client, username: str) -> dict[str, str]:
    """An Authorization header for a demo account, without changing who the client's cookie belongs to."""
    from fastapi.testclient import TestClient

    with TestClient(client.app) as other:
        return sign_in(other, username)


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


# --------------------------------------------------------------------------- EvidenceStore records (decision tests)


def ev(evidence_id: str, source_type: str = "form", confidence: float = 1.0, **attributes):
    """One evidence record, as an agent would write it."""
    from vericlaim.evidence import Evidence

    return Evidence(evidence_id=evidence_id, source_type=source_type, confidence=confidence,
                    claim=f"Fact {evidence_id}.", attributes=attributes)


def claim_records(incident="2026-11-17", kind="collision", claimed=1850.0, start="2026-01-01", end="2026-12-31",
                  coverage=("collision_damage", "theft", "glass"), deductible=300.0, estimate=1850.0,
                  estimate_date="2026-11-18", currency="EUR", damage=0.9):
    """The records of a CLM-SYN-001-like claim: form, policy, one damage image, one repair estimate. Pass None to
    leave out the estimate (estimate=None) or the damage image (damage=None).
    """
    records = [
        ev("ev-form-incident-date", date=incident), ev("ev-form-incident-type", type=kind, reader="field"),
        ev("ev-form-claimed-amount", amount_eur=claimed),
        ev("ev-policy-found", "contract", policy_id="POL-T"),
        ev("ev-policy-dates", "contract", **{"from": start, "to": end}),
        ev("ev-policy-coverage", "contract", coverage=list(coverage)),
        ev("ev-policy-deductible", "contract", amount_eur=deductible),
    ]
    if damage is not None:
        records.append(ev("ev-image-damage-closeup-dent-1", "image", damage, level="damage", zone="left door"))
    if estimate is not None:
        common = {"document_type": "repair_estimate", "reader": "fake", "checks_failed": []}
        records += [
            ev("ev-pdf-estimate-amount", "pdf", 0.95, amount_incl_tax=estimate, amount_excl_tax=None, currency=currency,
               amount_eur=estimate if currency == "EUR" else None, **common),
            ev("ev-pdf-estimate-date", "pdf", 0.95, date=estimate_date, **common),
        ]
    return records


def store_of(records, claim_id: str = "CLM-T"):
    """The EvidenceStore of these records, with the fraud and consistency results computed from them."""
    from vericlaim.consistency import audit_consistency
    from vericlaim.fraud import assess_fraud
    from vericlaim.models import EvidenceStore

    return EvidenceStore(claim_id=claim_id, evidences=records, fraud=assess_fraud(records),
                         consistency=audit_consistency(records))


CLAUSES = frozenset({"C-01", "C-02", "C-03", "C-04", "C-05"})


# The sample repair estimate (data/sample-claim/repair-estimate.txt) as NuExtract3 reads it.
ESTIMATE_ANSWER = {
    "document_type": "repair_estimate", "document_date": "2026-11-18", "incident_date": None, "reference": "DEV-001",
    "issuer": None, "location": None, "vehicle": {"make_model": "modele fictif VC-01", "plate": None},
    "third_party": {"plate": None, "insurer": None}, "damage_zone": "aile avant gauche et portiere avant gauche",
    "damaged_parts": ["aile avant gauche", "portiere avant gauche"], "line_items": [], "total_excl_tax": None,
    "vat": None, "total_incl_tax": 1850, "currency": "EUR",
}


class EstimateModel:
    """Stands in for NuExtract3 in the pipeline tests: every document is the sample estimate (or the call raises)."""

    model = "fake-estimate-model"

    def __init__(self, answer=None, error: Exception | None = None):
        self.answer = answer or ESTIMATE_ANSWER
        self.error = error

    def extract(self, text, images):
        if self.error:
            raise self.error
        return dict(self.answer)

    def unload(self) -> None:
        pass


def fake_models(**changes):
    """The pipeline's models, all fake: no YOLO weights, no Ollama."""
    from vericlaim.orchestrator import Models

    return Models(**({"detector": FakeDetector(), "locator": FakeLocator(), "documents": EstimateModel()} | changes))


@pytest.fixture()
def fakes(monkeypatch):
    """Every pipeline built from the settings gets fake models: a dent on every photo, the sample estimate. The 4
    dataset claims then get their expected decisions.
    """
    import vericlaim.admin_api as admin_api
    from vericlaim import orchestrator

    models = fake_models(detector=FakeDetector([box("dent", 0.9)]), locator=FakeLocator(),
                         documents=EstimateModel())
    monkeypatch.setattr(orchestrator, "default_models", lambda *args, **kwargs: models)
    monkeypatch.setattr(admin_api, "default_models", lambda *args, **kwargs: models)
    return models


@pytest.fixture
def langfuse_memory():
    """A Langfuse client that keeps its spans in memory (nothing is sent), and the exporter to read them."""
    langfuse = pytest.importorskip("langfuse")
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    exporter = InMemorySpanExporter()  # Langfuse keeps one client per public key: a new key per test
    client = langfuse.Langfuse(public_key=f"pk-lf-test-{uuid.uuid4().hex}", secret_key="sk-lf-test",
                               base_url="http://127.0.0.1:9", span_exporter=exporter)
    yield client, exporter
    client.shutdown()
