from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, StreamObject

from claimshield.policy.documents import parse_contract

PACK = Path(__file__).resolve().parents[2] / "data/synthetic-dataset"
CONTRACT = PACK / "contracts/auto-policy-synthetic.md"


def test_markdown_locations_and_reviewed_terms():
    raw = CONTRACT.read_bytes()
    clauses, digest = parse_contract(CONTRACT.name, raw)
    assert [c.clause_id for c in clauses] == ["C-01", "C-02", "C-03", "C-04", "C-05"]
    assert clauses[0].source_ref.endswith("#L3-L5")
    for c in clauses:
        assert c.text in raw.decode()
    assert parse_contract("policy.txt", raw.replace(b"## ", b""))[1] == digest
    assert parse_contract("policy.txt", raw + b"\nAdditional exclusion.")[1] != digest


def test_identifiers_required_and_unique():
    for raw in [b"Unstructured text", b"Clause C-01\nx\nC-01: duplicate"]:
        with pytest.raises(ValueError):
            parse_contract("x.txt", raw)


def test_pdf_pages_and_continuation():
    writer = PdfWriter()
    for lines in [["Clause C-01 - Collision", "Damage is covered."], ["Continued here.", "Clause C-02 - Wear", "Wear excluded."]]:
        page = writer.add_blank_page(width=400, height=400)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")})
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        stream = StreamObject()
        stream.set_data(("BT /F1 12 Tf 20 360 Td " + " 0 -14 Td ".join(f"({line}) Tj" for line in lines) + " ET").encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
    buf = BytesIO()
    writer.write(buf)
    clauses, _ = parse_contract("policy.pdf", buf.getvalue())
    assert clauses[0].text.endswith("Continued here.")
    assert "page=1&line=1&end_page=2&end_line=1" in clauses[0].source_ref
    assert clauses[1].clause_id == "C-02"
