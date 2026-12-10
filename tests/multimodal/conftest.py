from __future__ import annotations

import io
import json
import os
from pathlib import Path

# Tests must never call a paid API, whatever the local .env contains. Setting the
# variables to "" (instead of deleting them) also stops python-dotenv from loading
# them later, because load_dotenv() never overrides an existing variable.
for _var in ("OPENAI_API_KEY", "LLM_API_KEY", "OPENAI_MODEL_VISION", "OPENAI_MODEL_DOCUMENT"):
    os.environ[_var] = ""
os.environ["MM_VLM_CACHE"] = "0"

import numpy as np
import pytest
from PIL import Image

REPO = Path(__file__).resolve().parents[2]
SAMPLE = REPO / "data" / "sample-claim"
SYNTH = REPO / "data" / "synthetic-dataset"


@pytest.fixture(autouse=True)
def _no_llm(monkeypatch):
    """Tests never call the real API; LLM paths are exercised with fakes."""
    for var in ("OPENAI_API_KEY", "LLM_API_KEY", "OPENAI_MODEL_VISION", "OPENAI_MODEL_DOCUMENT"):
        monkeypatch.setenv(var, "")


@pytest.fixture
def sample_form() -> dict:
    return json.loads((SAMPLE / "claim.json").read_text(encoding="utf-8"))


@pytest.fixture
def synthetic_forms() -> list[dict]:
    return json.loads((SYNTH / "claims.json").read_text(encoding="utf-8"))


def png_file(path: Path, arr: np.ndarray) -> Path:
    buf = io.BytesIO()
    Image.fromarray(arr.astype(np.uint8)).save(buf, format="PNG")
    path.write_bytes(buf.getvalue())
    return path


def make_text_pdf(path: Path, lines: list[str]) -> Path:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(path), pagesize=A4)
    y = 800
    for line in lines:
        c.drawString(60, y, line)
        y -= 22
    c.save()
    return path


def make_image_only_pdf(path: Path) -> Path:
    """A PDF that contains only a raster image (no text layer) = 'scanned'."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    img = Image.new("RGB", (600, 300), "white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    c = canvas.Canvas(str(path), pagesize=A4)
    c.drawImage(ImageReader(buf), 50, 500, width=500, height=250)
    c.save()
    return path


# --- helpers going through the contract boundary (AgentInput -> AgentReport) ---

def att(path: Path, media_type: str = "image", attachment_id: str | None = None):
    import hashlib

    from backend.multimodal.common.security import slug
    from backend.multimodal.compat import AttachmentRef

    data = path.read_bytes() if path.exists() else b""
    return AttachmentRef(
        attachment_id=attachment_id or f"att-{slug(path.stem)}", media_type=media_type, path=str(path),
        filename=path.name, size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest() if data else None,
        source_ref_base=path.name,
    )


def run_agent(agent_cls, *paths: Path, media_type: str = "image", claim_id: str = "T"):
    from backend.multimodal.compat import AgentInput

    return agent_cls().report(AgentInput(claim_id=claim_id, domain="auto", attachments=[att(p, media_type) for p in paths]))


def run_form(form, claim_id: str | None = None, ref: str = "claims.json"):
    from backend.multimodal.agents import FormAgent
    from backend.multimodal.compat import AgentInput

    cid = claim_id or (form.get("claim_id") if isinstance(form, dict) else None) or "T"
    data = form if isinstance(form, dict) else {}
    return FormAgent(form_ref_base=ref).report(AgentInput(claim_id=cid, domain="auto", form_data=data))


def ev(report, evidence_id):
    return next((e for e in report.result.evidences if e.evidence_id == evidence_id), None)
