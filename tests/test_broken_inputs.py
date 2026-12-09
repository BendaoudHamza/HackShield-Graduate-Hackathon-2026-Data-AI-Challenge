"""Broken attachments (EVALUATOR_GUIDE perturbations, D-19): each ends in a defined error state, is explained by
cited evidence, and sends the claim to human review. Types are detected from content, never from the name."""

import io

from vericlaim.ingest import filetype


def _swap(old: str, new: str, data: bytes):
    """mutate() for make_case: replace attachment ``old`` by a file ``new`` holding ``data``."""

    def mutate(claim, files):
        (files / old).unlink()
        (files / new).write_bytes(data)
        claim["attachments"] = [f"files/{new}" if p == f"files/{old}" else p for p in claim["attachments"]]

    return mutate


def _jpeg() -> bytes:
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (400, 300), "white")
    draw = ImageDraw.Draw(im)
    for i in range(0, 400, 20):
        draw.line([(i, 0), (400 - i, 300)], fill=(i % 255, 60, 120), width=3)
    buf = io.BytesIO()
    im.save(buf, format="JPEG")
    return buf.getvalue()


def _check(res, state: str, evidence_id: str):
    assert res.validation.valid, res.validation.errors
    d = res.decision
    assert d.route == "human_review" and d.decision == "undetermined"
    assert state in d.error_states and "needs_human_review" in d.error_states
    assert evidence_id in d.citations, d.citations  # the failure is explained, with a citation
    assert d.status_messages


def test_zero_byte_quote(make_case):
    res = make_case("CLM-SYN-001", lambda c, f: (f / "repair-estimate.txt").write_bytes(b""))
    _check(res, "invalid_input", "ev-intake-unsupported-att-2")
    assert res.store.get("ev-intake-unsupported-att-2").attributes["reason"] == "empty file"


def test_jpg_renamed_to_pdf_is_detected_by_content(make_case):
    res = make_case("CLM-SYN-001", _swap("repair-estimate.txt", "repair-estimate.pdf", _jpeg()))
    _check(res, "invalid_input", "ev-intake-type-mismatch-att-2")
    mismatch = res.store.get("ev-intake-type-mismatch-att-2").attributes
    assert (mismatch["declared_type"], mismatch["detected_type"]) == ("pdf", "raster")
    assert res.store.get("ev-image-repair-estimate-2") is not None  # analysed as what it is: a photo
    assert res.store.get("ev-quote-amount") is None


def test_oversized_file(make_case, monkeypatch):
    monkeypatch.setattr(filetype, "MAX_BYTES", 100)  # the kit quote is ~170 bytes; avoids writing 30 MB
    res = make_case("CLM-SYN-001")
    _check(res, "invalid_input", "ev-intake-unsupported-att-2")
    assert res.store.get("ev-intake-unsupported-att-2").attributes["reason"] == "file too large"


def test_corrupted_png(make_case):
    data = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + bytes(range(256)) * 4
    res = make_case("CLM-SYN-001", _swap("damage-left-side.svg", "damage-left-side.png", data))
    _check(res, "low_quality", "ev-image-damage-left-side")
    assert res.store.get("ev-image-damage-left-side").attributes["readable"] is False
