from __future__ import annotations

import json
import re
import subprocess
import sys
from collections import Counter
from datetime import date
from hashlib import sha256
from pathlib import Path
from xml.etree import ElementTree

import pymupdf
import pytest

from vericlaim.agents import document
from vericlaim.agents.ocr import OcrUnavailableError, available_languages
from vericlaim.config import DATA_DIR, REPO_ROOT, Settings
from vericlaim.contract.clauses import load_contract
from vericlaim.intake import load_policies
from vericlaim.models.claim import Claim
from vericlaim.models.decision import CoverageDecision, ErrorState, FraudRisk, Route
from vericlaim.models.evidence import EvidenceStatus
from vericlaim.models.intake import AttachmentStatus, IntakeStatus, RequiredItem
from vericlaim.models.processing import ProcessingStatus
from vericlaim.pipeline import Orchestrator

HELDOUT = DATA_DIR / "heldout"
MANIFEST = "MANIFEST.sha256"
CLAIM_IDS = [f"CLM-HOLD-{number:03d}" for number in range(1, 33)]
POLICY_IDS = {f"POL-HOLD-AUTO-{number:03d}" for number in range(1, 13)}
CATEGORY_COUNTS = {
    "clean_covered": 8,
    "coverage_exclusion": 4,
    "missing_or_degraded": 6,
    "material_fraud_review": 7,
    "image_cross_modal": 4,
    "benign_boundary": 3,
}
EXTRACTION_IDS = {
    "amount_eur": "ev-pdf-estimate-amount",
    "estimate_date": "ev-pdf-estimate-date",
    "zones": "ev-pdf-estimate-zones",
}
SCAN_ID = "CLM-HOLD-018"


@pytest.fixture(scope="module")
def claims():
    return [Claim.model_validate(raw) for raw in json.loads((HELDOUT / "claims.json").read_text(encoding="utf-8"))]


@pytest.fixture(scope="module")
def labels():
    rows = json.loads((HELDOUT / "labels.json").read_text(encoding="utf-8"))
    assert [row["claim_id"] for row in rows] == CLAIM_IDS
    return {row["claim_id"]: row for row in rows}


@pytest.fixture(scope="module")
def policies():
    return load_policies(HELDOUT / "policies.json")


def file_digest(path):
    return sha256(path.read_bytes()).hexdigest()


def verify_manifest(root):
    entries = {}
    for line in (root / MANIFEST).read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        relative = Path(name)
        assert not relative.is_absolute() and ".." not in relative.parts
        assert re.fullmatch(r"[0-9a-f]{64}", digest)
        assert name not in entries
        assert (root / relative).is_file() and not (root / relative).is_symlink()
        assert file_digest(root / relative) == digest, name
        entries[name] = digest
    actual = {path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file() or path.is_symlink()}
    assert actual == {*entries, MANIFEST}
    assert list(entries) == sorted(entries)
    return entries


def test_manifest_covers_exact_files_with_matching_digests():
    entries = verify_manifest(HELDOUT)
    assert {name for name in entries if not name.startswith("attachments/")} == {
        "README.md", "claims.json", "labels.json", "policies.json",
    }


def test_claim_ids_policy_ids_and_attachments_are_disjoint_from_dev(claims, policies):
    assert [claim.claim_id for claim in claims] == CLAIM_IDS
    dev_root = DATA_DIR / "synthetic-dataset"
    sample_root = DATA_DIR / "sample-claim"
    dev = [Claim.model_validate(raw) for raw in json.loads((dev_root / "claims.json").read_text(encoding="utf-8"))]
    sample = Claim.model_validate_json((sample_root / "claim.json").read_bytes())
    assert set(CLAIM_IDS).isdisjoint(claim.claim_id for claim in [*dev, sample])
    dev_policies = set(load_policies(dev_root / "policies.json")) | {claim.policy_id for claim in [*dev, sample]}
    assert set(policies).isdisjoint(dev_policies)
    dev_attachments = {(root / attachment.path).resolve() for root, split in ((dev_root, dev), (sample_root, [sample]))
                       for claim in split for attachment in claim.attachments}
    dev_hashes = {file_digest(path) for path in dev_attachments}

    heldout_attachments = set()
    for claim in claims:
        for attachment in claim.attachments:
            name = Path(attachment.path)
            assert name.parent == Path("attachments")
            assert name.name.startswith(f"hold-{claim.claim_id[-3:]}-")
            path = (HELDOUT / name).resolve(strict=True)
            assert path.parent == (HELDOUT / "attachments").resolve()
            assert path not in heldout_attachments
            assert path not in dev_attachments
            assert file_digest(path) not in dev_hashes
            heldout_attachments.add(path)
    assert heldout_attachments == set((HELDOUT / "attachments").resolve().iterdir())


def test_policy_registry_validates_and_covers_all_claims(claims, policies):
    assert set(policies) == POLICY_IDS == {claim.policy_id for claim in claims}
    assert {policies[claim.policy_id].deductible_eur for claim in claims[:8]} == {200, 250, 300, 350, 400, 500, 600, 750}
    outside, third_party = claims[10:12]
    assert outside.incident.date > policies[outside.policy_id].effective_to
    assert policies[third_party.policy_id].coverage == ["third_party_liability"]


def test_labels_cover_all_categories_and_use_valid_outcomes(claims, policies, labels):
    assert Counter(label["category"] for label in labels.values()) == CATEGORY_COUNTS
    assert [claim_id for claim_id, label in labels.items() if label["ocr_dependent"]] == [SCAN_ID]
    assert {claim_id for claim_id, label in labels.items() if label["image_ablation_sensitive"]} == set(CLAIM_IDS[25:28])
    assert {claim_id for claim_id, label in labels.items() if label["needs_fraud_review"]} == set(CLAIM_IDS[18:27])
    contract = load_contract()
    for claim in claims:
        label = labels[claim.claim_id]
        decision = CoverageDecision(label["expected_decision"])
        route = Route(label["expected_route"])
        FraudRisk(label["expected_fraud_risk"])
        for flag in ("needs_fraud_review", "image_ablation_sensitive", "ocr_dependent"):
            assert type(label[flag]) is bool
        assert label["needs_fraud_review"] == (route == Route.FRAUD_REVIEW)
        citations = label["required_citations"]
        assert isinstance(citations, list) and citations and len(citations) == len(set(citations))
        assert all(citation in contract for citation in citations)
        errors = label["expected_error_states"]
        assert isinstance(errors, list) and len(errors) == len(set(errors))
        assert all(ErrorState(error) for error in errors)
        assert isinstance(label["notes"], str) and label["notes"].endswith(".")
        eligible = label["expected_eligible_amount_eur"]
        if decision == CoverageDecision.COVERED:
            repaired = label["expected_extraction"]["amount_eur"]
            assert type(eligible) is float and eligible == max(0, repaired - policies[claim.policy_id].deductible_eur)
        else:
            assert eligible is None
        if "expected_extraction" in label:
            extraction = label["expected_extraction"]
            assert set(extraction) == set(EXTRACTION_IDS)
            assert type(extraction["amount_eur"]) is float and extraction["amount_eur"] > 0
            assert date.fromisoformat(extraction["estimate_date"]).isoformat() == extraction["estimate_date"]
            assert isinstance(extraction["zones"], list) and extraction["zones"]
            assert all(isinstance(zone, str) and zone.strip() for zone in extraction["zones"])


def test_heldout_claims_process_offline_with_expected_intake_and_extraction(tmp_path, claims, labels, policies):
    settings = Settings(llm_api_key=None, llm_model=None, runs_dir=tmp_path, ocr_lang="eng", embedding_model=None)
    results = Orchestrator(policies=policies, allowed_root=HELDOUT, settings=settings).process_file(HELDOUT / "claims.json")
    assert [result.claim_id for result in results] == CLAIM_IDS
    missing_items = {
        "CLM-HOLD-013": [RequiredItem.REPAIR_ESTIMATE],
        "CLM-HOLD-014": [RequiredItem.DAMAGE_PHOTO],
        "CLM-HOLD-016": [RequiredItem.REPAIR_ESTIMATE],
        "CLM-HOLD-029": [RequiredItem.REPAIR_ESTIMATE],
    }
    ocr_available = "eng" in available_languages()
    for claim, result in zip(claims, results, strict=True):
        claim_id = claim.claim_id
        assert result.processing_status == ProcessingStatus.COMPLETED, (claim_id, result.errors)
        assert result.evidence_store is not None and result.evidence_store.claim_id == claim_id
        assert not result.errors
        missing = missing_items.get(claim_id, [])
        expected_intake = IntakeStatus.VALID_WITH_GAPS if missing else IntakeStatus.VALID
        if claim_id == "CLM-HOLD-016":
            expected_intake = IntakeStatus.LOW_QUALITY
            assert [item.status for item in result.intake.attachments] == [AttachmentStatus.EMPTY, AttachmentStatus.OK]
        assert result.intake_status == expected_intake, claim_id
        assert result.intake.missing == missing, claim_id

        evidence = {item.evidence_id: item for item in result.evidence_store.evidences}
        assert evidence["ev-form-incident-date"].attributes["incident_date"] == claim.incident.date.isoformat()
        assert evidence["ev-form-declared-amount"].attributes["amount_eur"] == claim.estimated_amount_eur
        assert evidence["ev-policy-reference"].attributes["policy_id"] == claim.policy_id
        assert evidence["ev-policy-coverage"].attributes["coverage"] == policies[claim.policy_id].coverage
        for item in missing:
            missing_id = f"ev-form-missing-{item.value.replace('_', '-')}"
            assert evidence[missing_id].status == EvidenceStatus.MISSING

        label = labels[claim_id]
        extraction = label.get("expected_extraction")
        errors = label["expected_error_states"]
        if label["ocr_dependent"] and not ocr_available:
            errors, extraction = [ErrorState.EXTRACTION_FAILED], None
        assert result.error_states == errors, claim_id
        if extraction is None:
            assert set(evidence).isdisjoint(EXTRACTION_IDS.values()), claim_id
            if ErrorState.EXTRACTION_FAILED in errors:
                assert evidence["ev-pdf-document"].status == EvidenceStatus.EXTRACTION_FAILED
            continue
        for field, evidence_id in EXTRACTION_IDS.items():
            assert evidence[evidence_id].status == EvidenceStatus.OK, (claim_id, field)
            assert evidence[evidence_id].attributes[field] == extraction[field], (claim_id, field)
        if claim_id == "CLM-HOLD-003":
            assert extraction["estimate_date"] == claim.incident.date.isoformat()
        if claim_id in {"CLM-HOLD-005", "CLM-HOLD-006"}:
            raw = "1 850,50 EUR" if claim_id == "CLM-HOLD-005" else "1,850.00 EUR"
            assert evidence[EXTRACTION_IDS["amount_eur"]].attributes["raw_value"] == raw
        if claim_id == "CLM-HOLD-007":
            for field, page in zip(EXTRACTION_IDS, [1, 2, 2], strict=True):
                assert f"#page={page}&" in evidence[EXTRACTION_IDS[field]].source_ref
        if claim_id == "CLM-HOLD-022":
            assert evidence["ev-pdf-estimate-amount-v2"].attributes["amount_eur"] == 4980
        if label["ocr_dependent"]:
            assert evidence["ev-pdf-document"].attributes["extraction_method"] == "ocr:tesseract"


def test_scanned_pdf_is_image_only_and_missing_ocr_preserves_store(tmp_path, claims, policies, monkeypatch):
    scan = claims[17]
    assert scan.claim_id == SCAN_ID
    pdf_path = HELDOUT / next(attachment.path for attachment in scan.attachments if attachment.path.endswith(".pdf"))
    with pymupdf.open(pdf_path) as pdf:
        assert pdf.page_count == 1
        assert not pdf[0].get_text().strip()
        assert len(pdf[0].get_images()) == 1

    def unavailable(*args, **kwargs):
        raise OcrUnavailableError("Tesseract unavailable in test")

    monkeypatch.setattr(document, "ocr_image", unavailable)
    settings = Settings(llm_api_key=None, llm_model=None, runs_dir=tmp_path, embedding_model=None)
    result = Orchestrator(policies=policies, allowed_root=HELDOUT, settings=settings).process_claim(scan.model_dump())
    assert result.processing_status == ProcessingStatus.COMPLETED
    assert result.error_states == [ErrorState.EXTRACTION_FAILED]
    assert result.evidence_store is not None
    evidence = {item.evidence_id: item for item in result.evidence_store.evidences}
    assert evidence["ev-pdf-document"].status == EvidenceStatus.EXTRACTION_FAILED
    assert set(evidence).isdisjoint(EXTRACTION_IDS.values())
    assert evidence["ev-form-description"].attributes["description"] == scan.incident.description
    assert evidence["ev-policy-reference"].attributes["policy_id"] == scan.policy_id


def test_damage_svg_metadata_matches_rendered_markers():
    for svg in sorted((HELDOUT / "attachments").glob("*.svg")):
        image = ElementTree.parse(svg).getroot()
        title = image.findtext("{http://www.w3.org/2000/svg}title")
        description = image.findtext("{http://www.w3.org/2000/svg}desc")
        assert title and description
        with pymupdf.open(svg) as document:
            raster = document[0].get_pixmap(matrix=pymupdf.Matrix(0.2, 0.2), colorspace=pymupdf.csRGB)
            pixels = raster.samples
        red = sum(r > 190 and g < 60 and b < 100 for r, g, b in zip(pixels[::3], pixels[1::3], pixels[2::3], strict=True))
        if svg.stem.endswith("front-clear"):
            assert "sans dommage" in title and "intact" in description and red == 0
        else:
            assert "dommage" in title and "zone rouge" in description and red > 100


def test_generator_reproduces_the_frozen_manifest(tmp_path):
    output = tmp_path / "heldout"
    subprocess.run([sys.executable, str(REPO_ROOT / "scripts" / "make_heldout.py"), "--output-dir", str(output)],
                   cwd=tmp_path, check=True)
    assert (output / MANIFEST).read_bytes() == (HELDOUT / MANIFEST).read_bytes()
    verify_manifest(output)
