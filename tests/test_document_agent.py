import datetime as dt
import json
from pathlib import Path

import pymupdf
import pytest

from vericlaim.agents import IntakeNotProcessableError, document, form_policy
from vericlaim.agents.document import TextExtractionError, extract_text
from vericlaim.agents.estimate import parse_amount, parse_date, parse_estimate, parse_zones
from vericlaim.config import DATA_DIR
from vericlaim.intake import intake_claim, intake_file, load_policies
from vericlaim.models import EvidenceStore, IntakeStatus
from vericlaim.validation import validate_evidence_store

SAMPLE_DIR = DATA_DIR / "sample-claim"
ESTIMATE_TXT = SAMPLE_DIR / "repair-estimate.txt"
GOLDEN = SAMPLE_DIR / "expected-evidence-store.json"


@pytest.fixture(scope="module")
def policies():
    return load_policies()


def make_pdf(path: Path, text: str | None, password: str | None = None) -> Path:
    doc = pymupdf.open()
    page = doc.new_page()
    if text:
        page.insert_text((72, 72), text, fontsize=11)
    kwargs = {"encryption": pymupdf.PDF_ENCRYPT_AES_256, "user_pw": password, "owner_pw": password + "o"} if password else {}
    doc.save(path, **kwargs)
    doc.close()
    return path


def run_on(base_dir, policies, *files: str):
    raw = {"claim_id": "CLM-DOC", "policy_id": "POL-SYN-AUTO-001",
           "incident": {"date": "2026-11-17", "type": "mechanical_failure", "description": "x"},
           "estimated_amount_eur": 1850, "attachments": list(files)}
    intake = intake_claim(raw, policies=policies, base_dir=base_dir, allowed_root=base_dir)
    assert intake.can_proceed, intake.errors
    return intake, {e.evidence_id: e for e in document.run(intake)}


# --- Text extraction -----------------------------------------------------------


def test_txt_extraction_real_file():
    extracted = extract_text(ESTIMATE_TXT)
    assert extracted.method == "text:utf-8-sig"
    assert "Montant total TTC: 1850 EUR" in extracted.text


def test_pdf_extraction(tmp_path):
    pdf = make_pdf(tmp_path / "e.pdf", ESTIMATE_TXT.read_text(encoding="utf-8"))
    extracted = extract_text(pdf)
    assert extracted.method == "pymupdf" and extracted.page == 1
    assert "Date du devis: 2026-11-18" in extracted.text


def test_cp1252_fallback(tmp_path):
    path = tmp_path / "e.txt"
    path.write_bytes("Véhicule: modèle fictif\nMontant total TTC: 1850 EUR\n".encode("cp1252"))
    extracted = extract_text(path)
    assert extracted.method == "text:cp1252" and "Véhicule" in extracted.text


@pytest.mark.parametrize(
    "name, content, reason",
    [
        ("empty.txt", b"   \n\t", "no text"),
        ("bad.txt", b"Montant \x81\x8d\x8f\x90\x9d", "not valid"),
        ("nul.txt", b"abc\x00def", "binary"),
        ("corrupt.pdf", b"%PDF-1.7\nthis is not a pdf at all\n", "cannot be opened"),
    ],
)
def test_extraction_errors(tmp_path, name, content, reason):
    path = tmp_path / name
    path.write_bytes(content)
    with pytest.raises(TextExtractionError, match=reason):
        extract_text(path)


def test_pdf_without_text_and_encrypted_pdf(tmp_path):
    with pytest.raises(TextExtractionError, match="no extractable text"):
        extract_text(make_pdf(tmp_path / "blank.pdf", None))
    with pytest.raises(TextExtractionError, match="password"):
        extract_text(make_pdf(tmp_path / "locked.pdf", "Montant total TTC: 1 EUR", password="secret"))


# --- Field parsing -------------------------------------------------------------


@pytest.mark.parametrize("raw, value", [("1850 EUR", 1850), ("1 850,00 €", 1850), ("1.850,50 EUR", 1850.5),
                                        ("1850.50", 1850.5), ("1.850", 1850), ("1 850 euros", 1850),
                                        ("1,850.00 EUR", 1850.0), ("1.850,00 EUR", 1850.0),
                                        ("1 850,50 EUR", 1850.5), ("1.850 EUR", 1850.0)])
def test_parse_amount(raw, value):
    assert parse_amount(raw) == value


@pytest.mark.parametrize("raw", ["abc", "EUR", "12-34", ""])
def test_parse_amount_rejects(raw):
    with pytest.raises(ValueError):
        parse_amount(raw)


def test_parse_date():
    assert parse_date("2026-11-18") == dt.date(2026, 11, 18)
    assert parse_date("18/11/2026") == dt.date(2026, 11, 18)  # day first
    for bad in ["2026-02-30", "11/18/2026", "18 Nov 2026"]:
        with pytest.raises(ValueError):
            parse_date(bad)


def test_parse_zones():
    assert parse_zones("aile avant gauche et portiere avant gauche") == ["aile avant gauche", "portiere avant gauche"]
    assert parse_zones("pare-chocs avant, capot") == ["pare-chocs avant", "capot"]


def test_parse_real_estimate():
    parsed = parse_estimate(ESTIMATE_TXT.read_text(encoding="utf-8"))
    assert parsed.is_estimate and parsed.title_found
    assert parsed.fields["amount"][0].value == 1850
    assert parsed.fields["date"][0].value == dt.date(2026, 11, 18)
    assert parsed.fields["reference"][0].value == "DEV-001"
    assert parsed.fields["vehicle"][0].value == "modele fictif VC-01"


def test_label_variants_and_empty_value_does_not_steal_next_line():
    parsed = parse_estimate("DEVIS\n  montant TOTAL ttc - 1850 EUR\nZone:\nDate du devis : 18/11/2026\n")
    assert parsed.fields["amount"][0].value == 1850
    assert parsed.fields["date"][0].value == dt.date(2026, 11, 18)
    assert "zones" not in parsed.fields  # "Zone:" with nothing after it is not a value


def test_english_estimate_labels():
    parsed = parse_estimate("REPAIR ESTIMATE\nTotal amount: 1,850.00 EUR\nEstimate date: 2026-11-18\n"
                            "Repair zones: front left fender, front left door\nReference: DEV-001\nVehicle: VC-01\n")
    assert parsed.is_estimate and parsed.title_found
    assert parsed.fields["amount"][0].value == 1850.0
    assert parsed.fields["date"][0].value == dt.date(2026, 11, 18)
    assert parsed.fields["zones"][0].value == ["front left fender", "front left door"]
    assert parsed.fields["reference"][0].value == "DEV-001"
    assert parsed.fields["vehicle"][0].value == "VC-01"


# --- Agent on real repository claims ---------------------------------------------


def test_real_txt_estimate(policies):
    results = {r.claim_id: r for r in intake_file(DATA_DIR / "synthetic-dataset" / "claims.json", policies=policies)}
    evs = {e.evidence_id: e for e in document.run(results["CLM-SYN-001"])}
    assert evs["ev-pdf-document"].attributes["document_type"] == "repair_estimate"
    amount = evs["ev-pdf-estimate-amount"]
    assert amount.attributes["amount_eur"] == 1850 and amount.confidence == 0.99
    assert amount.source_ref == "../sample-claim/repair-estimate.txt#Montant total TTC"
    assert evs["ev-pdf-estimate-date"].attributes["estimate_date"] == "2026-11-18"
    assert evs["ev-pdf-estimate-zones"].attributes["zones"] == ["aile avant gauche", "portiere avant gauche"]
    assert all(e.status == "ok" for e in evs.values())
    assert document.run(results["CLM-SYN-002"]) == []  # no document; the gap comes from the form agent


def test_matches_golden_document_fact(policies):
    sample = intake_file(SAMPLE_DIR / "claim.json", policies=policies)[0]
    golden = {e["evidence_id"]: e for e in json.loads(GOLDEN.read_text(encoding="utf-8"))["evidences"]}
    ev = {e.evidence_id: e for e in document.run(sample)}["ev-pdf-estimate-amount"]
    expected = golden["ev-pdf-estimate-amount"]
    assert (ev.source_type, ev.source_ref, ev.confidence) == (expected["source_type"], expected["source_ref"],
                                                             expected["confidence"])
    assert ev.attributes["amount_eur"] == expected["attributes"]["amount_eur"]


def test_pdf_estimate_end_to_end(tmp_path, policies):
    make_pdf(tmp_path / "estimate.pdf", ESTIMATE_TXT.read_text(encoding="utf-8"))
    _, evs = run_on(tmp_path, policies, "estimate.pdf")
    assert evs["ev-pdf-estimate-amount"].attributes["amount_eur"] == 1850
    assert evs["ev-pdf-estimate-amount"].source_ref == "estimate.pdf#page=1&field=Montant total TTC"
    assert evs["ev-pdf-estimate-date"].attributes["estimate_date"] == "2026-11-18"
    assert evs["ev-pdf-document"].attributes["extraction_method"] == "pymupdf"


def test_multipage_pdf_estimate_field_sources(tmp_path, policies):
    path = tmp_path / "estimate.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), "DEVIS\nMontant total TTC: 1850 EUR\nZone: capot")
        pdf.new_page().insert_text((72, 72), "Date du devis: 2026-11-18\nDate du devis: invalide\n"
                                   "Montant total TTC: 1850 EUR\nMontant total TTC: 1900 EUR")
        pdf.save(path)

    _, evs = run_on(tmp_path, policies, path.name)
    assert evs["ev-pdf-estimate-amount"].source_ref == "estimate.pdf#page=1&field=Montant total TTC"
    assert evs["ev-pdf-estimate-date"].source_ref == "estimate.pdf#page=2&field=Date du devis"
    assert evs["ev-pdf-estimate-amount-v2"].source_ref == "estimate.pdf#page=2&field=Montant total TTC"
    assert evs["ev-pdf-estimate-amount-v2"].attributes["amount_eur"] == 1900.0
    assert "ev-pdf-estimate-amount-v3" not in evs
    assert evs["ev-pdf-estimate-date-v2"].status == "extraction_failed"
    assert evs["ev-pdf-estimate-date-v2"].source_ref == "estimate.pdf#page=2&field=Date du devis"


@pytest.mark.parametrize("filename, estimate_date", [("repair-estimate.pdf", "2026-11-18"),
                                                     ("repair-estimate-backdated.pdf", "2026-11-16")])
def test_team_pdf_estimates(policies, filename, estimate_date):
    _, evs = run_on(DATA_DIR / "team-fixtures", policies, filename)
    amount = evs["ev-pdf-estimate-amount"]
    date = evs["ev-pdf-estimate-date"]
    assert amount.attributes["amount_eur"] == 1850.0
    assert amount.source_ref == f"{filename}#page=1&field=Montant total TTC"
    assert date.attributes["estimate_date"] == estimate_date
    assert date.source_ref == f"{filename}#page=1&field=Date du devis"


def test_missing_required_field_reported(tmp_path, policies):
    (tmp_path / "e.txt").write_text("DEVIS DE REPARATION\nMontant total TTC: 900 EUR\n", encoding="utf-8")
    _, evs = run_on(tmp_path, policies, "e.txt")
    assert evs["ev-pdf-estimate-amount"].status == "ok"
    for name in ("date", "zones"):
        failed = evs[f"ev-pdf-estimate-{name}"]
        assert failed.status == "extraction_failed" and failed.confidence == 0.0
        assert failed.attributes["reason"] == "label not found"
    assert "ev-pdf-estimate-reference" not in evs  # optional field: absent, not failed


def test_unparseable_value_reported(tmp_path, policies):
    (tmp_path / "e.txt").write_text("DEVIS\nMontant total TTC: a lot\nDate du devis: 2026-02-30\nZone: capot\n")
    _, evs = run_on(tmp_path, policies, "e.txt")
    assert evs["ev-pdf-estimate-amount"].status == "extraction_failed"
    assert evs["ev-pdf-estimate-amount"].attributes["raw_value"] == "a lot"
    assert evs["ev-pdf-estimate-date"].status == "extraction_failed"
    assert "amount_eur" not in evs["ev-pdf-estimate-amount"].attributes  # nothing invented


def test_document_not_assumed_to_be_estimate(tmp_path, policies):
    (tmp_path / "letter.txt").write_text("Bonjour, voici ma declaration de sinistre.\n", encoding="utf-8")
    _, evs = run_on(tmp_path, policies, "letter.txt")
    assert list(evs) == ["ev-pdf-document"]
    assert evs["ev-pdf-document"].status == "extraction_failed"
    assert evs["ev-pdf-document"].attributes["document_type"] == "unknown"


@pytest.mark.parametrize("name, content", [("bad.txt", b"\x81\x8d\x8f\x90\x9d"),
                                           ("corrupt.pdf", b"%PDF-1.7\nnot really a pdf\n")])
def test_failed_document_does_not_stop_others(tmp_path, policies, name, content):
    (tmp_path / name).write_bytes(content)
    (tmp_path / "good.txt").write_bytes(ESTIMATE_TXT.read_bytes())
    _, evs = run_on(tmp_path, policies, name, "good.txt")
    assert evs["ev-pdf-document"].status == "extraction_failed"
    assert evs["ev-pdf-document"].source_ref == name
    assert evs["ev-pdf-document-d2"].status == "ok"
    assert evs["ev-pdf-estimate-amount-d2"].attributes["amount_eur"] == 1850


def test_blank_pdf_reported(tmp_path, policies):
    make_pdf(tmp_path / "scan.pdf", None)
    _, evs = run_on(tmp_path, policies, "scan.pdf")
    assert evs["ev-pdf-document"].status == "extraction_failed"
    assert "OCR" in evs["ev-pdf-document"].attributes["reason"]


def test_file_removed_after_intake(tmp_path, policies):
    (tmp_path / "e.txt").write_bytes(ESTIMATE_TXT.read_bytes())
    intake, _ = run_on(tmp_path, policies, "e.txt")
    (tmp_path / "e.txt").unlink()
    [ev] = document.run(intake)
    assert ev.status == "extraction_failed" and "cannot read" in ev.attributes["reason"]


def test_contradictions_kept(tmp_path, policies):
    text = "DEVIS\nMontant total TTC: 1850 EUR\nMontant total TTC: 9800 EUR\nMontant total TTC: 1850 EUR\n"
    (tmp_path / "e.txt").write_text(text, encoding="utf-8")
    make_pdf(tmp_path / "b.pdf", ESTIMATE_TXT.read_text(encoding="utf-8").replace("2026-11-18", "2026-11-16"))
    (tmp_path / "a.txt").write_bytes(ESTIMATE_TXT.read_bytes())
    _, evs = run_on(tmp_path, policies, "e.txt", "a.txt", "b.pdf")
    assert evs["ev-pdf-estimate-amount"].attributes["amount_eur"] == 1850
    assert evs["ev-pdf-estimate-amount-v2"].attributes["amount_eur"] == 9800  # second distinct value kept
    assert "ev-pdf-estimate-amount-v3" not in evs  # exact repeat is one fact
    assert evs["ev-pdf-estimate-date-d2"].attributes["estimate_date"] == "2026-11-18"
    assert evs["ev-pdf-estimate-date-d3"].attributes["estimate_date"] == "2026-11-16"


def test_source_files_not_modified(tmp_path, policies):
    before = ESTIMATE_TXT.read_bytes()
    results = intake_file(DATA_DIR / "synthetic-dataset" / "claims.json", policies=policies)
    for r in results:
        document.run(r)
    assert ESTIMATE_TXT.read_bytes() == before


def test_invalid_intake_is_refused(tmp_path, policies):
    (tmp_path / "e.docx").write_bytes(b"x")
    raw = {"claim_id": "C", "policy_id": "POL-SYN-AUTO-001",
           "incident": {"date": "2026-11-17", "type": "collision", "description": "x"},
           "estimated_amount_eur": 1, "attachments": ["e.docx"]}
    intake = intake_claim(raw, policies=policies, base_dir=tmp_path, allowed_root=tmp_path)
    assert intake.status == IntakeStatus.INVALID_INPUT
    with pytest.raises(IntakeNotProcessableError):
        document.run(intake)


# --- Integration -----------------------------------------------------------------


@pytest.mark.parametrize("claims_file", ["synthetic-dataset/claims.json", "sample-claim/claim.json"])
def test_both_agents_build_a_schema_valid_store(policies, claims_file):
    for intake in intake_file(DATA_DIR / claims_file, policies=policies):
        evidences = form_policy.run(intake) + document.run(intake)
        store = EvidenceStore(claim_id=intake.claim_id, evidences=evidences, fraud={"score": 0, "signals": []},
                              consistency={"status": "consistent", "issues": []})
        assert validate_evidence_store(store.to_json_dict()) == store  # also proves ids are unique across agents
