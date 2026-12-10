"""Smoke test of the Streamlit demo (AppTest, headless) and unit tests of app/demo.py."""

import hashlib
import io
import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

REPO_ROOT = Path(__file__).resolve().parents[1]
APP = REPO_ROOT / "app" / "streamlit_app.py"
sys.path.insert(0, str(REPO_ROOT / "app"))

import demo  # noqa: E402

CLAIM_DATA = [REPO_ROOT / "data" / d for d in ("sample-claim", "synthetic-dataset", "hidden-eval-v2")]


def _tree(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


@pytest.fixture(scope="module")
def app_syn001() -> AppTest:
    at = AppTest.from_file(str(APP), default_timeout=60)
    at.run()
    assert not at.exception, at.exception
    at.selectbox(key="claim_key").select("CLM-SYN-001").run()
    assert not at.exception, at.exception
    return at


def _metric(at: AppTest, label: str) -> str:
    return next(m.value for m in at.metric if m.label == label)


def _markdown(at: AppTest) -> str:
    return "\n".join(m.value for m in at.markdown)


def test_app_runs_clm_syn_001(app_syn001: AppTest) -> None:
    at = app_syn001
    md = _markdown(at)
    assert "### :green[:material/check_circle: Covered]" in md
    assert "### :green[:material/bolt: Automatic]" in md
    assert _metric(at, "Eligible amount") == "1 550.00 EUR"
    assert "citations valid" in md and "citations support the conclusion" in md
    assert any("Risk indicators" in i.value or "not proof of fraud" in i.value for i in at.info)
    headers = [h.value for h in at.header]
    assert headers[:8] == [
        "1. Incoming claim",
        "2. Specialist outputs",
        "3. EvidenceStore",
        "4. Consistency and fraud score",
        "5. Decision",
        "6. Citation validator",
        "7. Blind arbiter proof",
        "8. Draft letter and trace",
    ]


def test_blind_arbiter_button_shows_identical_decision(app_syn001: AppTest) -> None:
    at = app_syn001
    at.button(key="blind_proof").click().run()
    assert not at.exception
    assert any("Identical decision" in s.value for s in at.success)


def test_degrade_toggle_routes_to_fraud_review() -> None:
    before = [_tree(d) for d in CLAIM_DATA]
    at = AppTest.from_file(str(APP), default_timeout=60)
    at.run()
    at.selectbox(key="claim_key").select("CLM-SYN-001")
    at.toggle(key="degrade_inflate_amount").set_value(True).run()
    assert not at.exception
    assert "Fraud review]" in _markdown(at)
    assert any("Degraded copy" in (w.proto.title or "") or "Declared amount" in w.value for w in at.warning)
    assert [_tree(d) for d in CLAIM_DATA] == before


def test_catalog_has_dev_photo_and_hidden_claims() -> None:
    keys = [c.key for c in demo.catalog()]
    assert keys[:5] == ["CLM-DEMO-001", "CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"]
    assert {"PHO-001", "PHO-002", "PHO-003"} <= set(keys)
    assert sum(k.startswith("HV2-") for k in keys) >= 3


def test_photo_missing_claim_runs_without_vision() -> None:
    res = demo.run_demo("PHO-003")
    assert res["decision"]["route"] == "human_review"
    assert "invalid_input" in res["decision"]["error_states"]
    assert "C-03" in res["decision"]["citations"]


def test_letter_title_is_not_a_page_heading() -> None:
    md = demo.letter_markdown("# Claim decision\n\nBody")
    assert md.startswith("**Claim decision**") and "\n# " not in md


@pytest.mark.parametrize(
    ("option", "route", "rule"),
    [
        ("drop_attachment", "human_review", "R4_missing_evidence"),
        ("shift_date", "automatic", "R3_outside_period"),
        ("corrupt_estimate", "human_review", "R1_blocking_error"),
        ("inflate_amount", "fraud_review", "R5_fraud_review"),
    ],
)
def test_each_degradation_runs_on_a_copy(option: str, route: str, rule: str) -> None:
    before = [_tree(d) for d in CLAIM_DATA]
    res = demo.run_demo("CLM-SYN-001", (option,))
    assert res["decision"]["route"] == route
    assert res["decision"]["rule_fired"] == rule
    assert res["degradations"] and res["schema_valid"]
    assert res["expected"] is None  # labels do not apply to a degraded copy
    assert [_tree(d) for d in CLAIM_DATA] == before


@pytest.mark.parametrize("key", ["CLM-DEMO-001", "CLM-SYN-003", "CLM-SYN-004"])
def test_blind_arbiter_proof_is_identical_without_file_access(key: str) -> None:
    res = demo.run_demo(key)
    proof = demo.blind_arbiter_proof(res["store"], res["decision"])
    assert proof["identical"], proof["diff"] or proof["error"]
    assert proof["file_access_attempts"] == []
    assert proof["folder_contents"] == ["evidence-store.json"]


def test_file_guard_blocks_and_restores_open(tmp_path: Path) -> None:
    target = tmp_path / "x.txt"
    target.write_text("raw", encoding="utf-8")
    with demo.no_file_access() as attempts, pytest.raises(PermissionError):
        target.read_text(encoding="utf-8")
    assert attempts and target.read_text(encoding="utf-8") == "raw"


def test_draw_detections_hook_returns_png() -> None:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (120, 80), "white").save(buf, format="PNG")
    out = demo.draw_detections(
        buf.getvalue(), [{"bbox": [10, 10, 60, 50], "label": "dent", "confidence": 0.8}]
    )
    img = Image.open(io.BytesIO(out))
    assert img.size == (120, 80)
    assert img.getpixel((10, 30)) != (255, 255, 255)  # box edge drawn
    assert img.getpixel((100, 70)) == (255, 255, 255)


def test_displayed_photo_has_the_plate_stamp_blurred() -> None:
    """demo.draw_detections is the app's only way to show a photo; its output is blurred top-left."""
    import numpy as np
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (800, 600), (128, 128, 128))
    draw = ImageDraw.Draw(img)
    for x in range(0, 240, 4):  # "BKS: ..." text stand-in
        draw.line([(x, 0), (x, 48)], fill="white", width=2)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95)

    def detail(im: Image.Image) -> float:
        return float(np.abs(np.diff(np.asarray(im.convert("L").crop((0, 0, 240, 48)), float), axis=1)).mean())

    shown = Image.open(io.BytesIO(demo.draw_detections(buf.getvalue(), [])))
    assert detail(shown) < 0.1 * detail(img)


def test_app_blurs_photos_it_displays(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run the app on PHO-001 (needs the VehiDE photo): the displayed photo goes through the blur."""
    res = demo.run_demo("PHO-001")
    if not any(a["exists"] for a in res["attachments"] if a["suffix"] in demo.RASTER_EXT):
        pytest.skip("VehiDE photo not downloaded")
    calls: list[tuple[int, int]] = []
    real_blur = demo.vision.blur_stamp

    def spy(img, region=None):  # noqa: ANN001, ANN202
        calls.append(img.size)
        return real_blur(img, region)

    monkeypatch.setattr(demo.vision, "blur_stamp", spy)
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.run()
    at.selectbox(key="claim_key").select("PHO-001").run()
    assert not at.exception, at.exception
    assert calls, "the photo was displayed without the stamp blur"
    sidebar = "\n".join(c.value for c in at.sidebar.caption)
    assert "Vision model ready on cpu" in sidebar or "Vision model unavailable" in sidebar


def test_markdown_images_are_split_out() -> None:
    md = "# T\n\ntext\n\n![Route confusion](figures/a.png)\n\nmore\n"
    blocks = demo.split_markdown_images(md, base=Path("results"))
    assert [b[0] for b in blocks] == ["md", "img", "md"]
    assert blocks[1][1:] == ("Route confusion", Path("results/figures/a.png"))


class _FakeOllama:
    """Stands in for OllamaBackend in the app test: a valid answer citing the decision's clauses."""

    model = "fake-qwen"
    gpu_layers = 0

    def __init__(self, *args: object, **kwargs: object) -> None:
        pass

    def __call__(self, messages: list[dict[str, str]]) -> str:
        import json

        payload = json.loads(messages[1]["content"].split("\n\nBoth")[0])
        cites = " ".join(f"[{c}]" for c in payload["decision"]["citations"] if c.startswith("C-"))
        return json.dumps(
            {"explanation": f"Plain-language text {cites}.", "letter": f"DRAFT. Dear policyholder {cites}."}
        )


def test_llm_toggle_shows_template_and_llm_side_by_side(monkeypatch: pytest.MonkeyPatch) -> None:
    import vericlaim.writer

    monkeypatch.setattr(vericlaim.writer, "OllamaBackend", _FakeOllama)
    at = AppTest.from_file(str(APP), default_timeout=60)
    at.run()
    at.selectbox(key="claim_key").select("CLM-SYN-001")
    at.toggle(key="llm_writer").set_value(True).run()
    assert not at.exception, at.exception
    md = _markdown(at)
    assert "Plain-language text [C-01] [C-05]." in md
    assert ":green-badge[accepted]" in md
    assert any("Template (canonical" in c.value for c in at.caption)
    assert _metric(at, "Eligible amount") == "1 550.00 EUR"  # the decision is unchanged
