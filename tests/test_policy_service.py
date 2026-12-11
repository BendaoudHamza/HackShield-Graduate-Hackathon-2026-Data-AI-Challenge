"""Comprehensive unit and provenance tests for Milestone 1 (PolicyPackage & PolicyService)."""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from vericlaim.ingestion import load_sample_claim
from vericlaim.policy import (
    CATALOGUE_REVISION,
    DEFAULT_CONTRACT_PATH,
    DEFAULT_POLICIES_PATH,
    ClausePrecedence,
    ClauseSource,
    CoveragePart,
    DeclaredCoverage,
    DeductibleRule,
    EndorsementRule,
    EvidenceRequirement,
    ExclusionRule,
    PolicyCatalogEntry,
    PolicyCatalogue,
    PolicyCatalogueError,
    PolicyPackage,
    PolicyProvenance,
    PolicyService,
    compute_bytes_sha256,
    compute_text_sha256,
    get_clause,
    load_policy_catalog_entries,
    normalize_coverage_name,
    parse_policy_contract,
)
from vericlaim.schemas.claim import PolicyInfo

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_CLAIM_PATH = REPO_ROOT / "data" / "sample-claim" / "claim.json"


def _write_json(path: Path, data: object) -> Path:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# 1. Clause provenance & verbatim extraction
# ---------------------------------------------------------------------------


def test_extracts_c01_through_c05_verbatim_with_reproducible_hashes():
    clauses_first, ref_first, doc_sha_first = parse_policy_contract(DEFAULT_CONTRACT_PATH)
    clauses_second, ref_second, doc_sha_second = parse_policy_contract(DEFAULT_CONTRACT_PATH)

    assert set(clauses_first.keys()) == {"C-01", "C-02", "C-03", "C-04", "C-05"}
    assert ref_first == ref_second == "auto-policy-synthetic.md"
    assert doc_sha_first == doc_sha_second
    assert doc_sha_first == compute_bytes_sha256(DEFAULT_CONTRACT_PATH.read_bytes())

    expected_verbatim = {
        "C-01": (
            "Collision damage",
            "Collision damage is covered when the incident occurs between the policy effective "
            "dates and the reported damage is consistent with the declared event.",
        ),
        "C-02": (
            "Mechanical failure",
            "Mechanical failure without an insured collision is excluded from `collision_damage` coverage.",
        ),
        "C-03": (
            "Evidence requirement",
            "The claimant must provide a description of the incident and reasonable evidence of "
            "the damage. Missing evidence does not prove fraud; it requires human review.",
        ),
        "C-04": (
            "Fraud review",
            "Material contradictions between the declared date, the damage description, the repair "
            "estimate and available history require a fraud review. A fraud signal is not, by itself, "
            "proof of fraud.",
        ),
        "C-05": (
            "Deductible",
            "When a covered claim is accepted, the deductible stated in the policy is subtracted "
            "from the eligible repair amount.",
        ),
    }

    for cid, (expected_title, expected_text) in expected_verbatim.items():
        clause = clauses_first[cid]
        assert clause.clause_id == cid
        assert clause.title == expected_title
        assert clause.text == expected_text
        assert clause.source_ref == f"auto-policy-synthetic.md#{cid}"
        expected_sha = hashlib.sha256(expected_text.encode("utf-8")).hexdigest()
        assert clause.sha256 == expected_sha
        assert clause.sha256 == clauses_second[cid].sha256


def test_clause_lookup_returns_exact_clause_or_none():
    service = PolicyService()
    pkg = service.resolve("POL-SYN-AUTO-001", date(2026, 11, 17))

    c02 = get_clause(pkg, "C-02")
    assert c02 is not None
    assert c02 == service.get_clause(pkg, "C-02")
    assert c02.text == (
        "Mechanical failure without an insured collision is excluded from `collision_damage` coverage."
    )
    assert get_clause(pkg, "C-99") is None
    assert get_clause(pkg, "   ") is None


# ---------------------------------------------------------------------------
# 2. Policy resolution & validity status separation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "policy_id,incident_date,expected_product,expected_deductible,expected_coverages",
    [
        ("POL-SYN-AUTO-001", date(2026, 11, 17), "auto-premium", 300.0, ("collision_damage", "theft", "glass")),
        ("POL-SYN-AUTO-002", date(2026, 11, 20), "auto-premium", 500.0, ("collision_damage", "theft", "glass")),
        ("POL-SYN-AUTO-003", date(2026, 11, 25), "auto-standard", 750.0, ("collision_damage",)),
        ("POL-SYN-AUTO-004", date(2026, 11, 28), "auto-basic", 0.0, ("third_party_liability",)),
    ],
)
def test_all_four_synthetic_policies_resolve_and_preserve_provenance(
    policy_id: str,
    incident_date: date,
    expected_product: str,
    expected_deductible: float,
    expected_coverages: tuple[str, ...],
):
    service = PolicyService()
    pkg = service.resolve(policy_id, incident_date)

    assert pkg.resolution_status == "resolved"
    assert pkg.validity_status == "in_force"
    assert pkg.policy_id == policy_id
    assert pkg.incident_date == incident_date
    assert pkg.product == expected_product
    assert pkg.deductible is not None
    assert pkg.deductible.deductible_eur == expected_deductible
    assert pkg.deductible.clause_ids == ("C-05",)
    assert tuple(c.canonical_name for c in pkg.declared_coverages) == expected_coverages

    # No fabricated contractual version; distinct source-derived revision & catalogue revision.
    assert pkg.source_policy_version is None
    assert pkg.provenance.source_policy_version is None
    assert pkg.source_revision_id.startswith("src-sha256:")
    assert len(pkg.source_revision_id) == len("src-sha256:") + 16
    assert pkg.catalogue_revision == CATALOGUE_REVISION
    assert pkg.provenance.contract_source_sha256 == compute_bytes_sha256(
        DEFAULT_CONTRACT_PATH.read_bytes()
    )
    assert pkg.provenance.policy_source_sha256 == compute_bytes_sha256(
        DEFAULT_POLICIES_PATH.read_bytes()
    )


def test_exact_effective_date_boundaries_and_out_of_range_dates():
    service = PolicyService()

    # POL-SYN-AUTO-003 is effective 2026-06-01 to 2026-12-31.
    start_pkg = service.resolve("POL-SYN-AUTO-003", date(2026, 6, 1))
    assert start_pkg.resolution_status == "resolved"
    assert start_pkg.validity_status == "in_force"

    end_pkg = service.resolve("POL-SYN-AUTO-003", date(2026, 12, 31))
    assert end_pkg.resolution_status == "resolved"
    assert end_pkg.validity_status == "in_force"

    before_pkg = service.resolve("POL-SYN-AUTO-003", date(2026, 5, 31))
    assert before_pkg.resolution_status == "resolved"
    assert before_pkg.validity_status == "not_in_force"
    assert before_pkg.effective_from == date(2026, 6, 1)
    assert before_pkg.effective_to == date(2026, 12, 31)

    after_pkg = service.resolve("POL-SYN-AUTO-003", date(2027, 1, 1))
    assert after_pkg.resolution_status == "resolved"
    assert after_pkg.validity_status == "not_in_force"


def test_unknown_policy_id_returns_not_found_and_unknown_validity():
    service = PolicyService()
    pkg = service.resolve("POL-DOES-NOT-EXIST", date(2026, 11, 17))

    assert pkg.resolution_status == "not_found"
    assert pkg.validity_status == "unknown"
    assert pkg.source_policy_version is None
    assert pkg.declared_coverages == ()
    assert pkg.coverage_parts == ()
    assert pkg.deductible is None
    assert pkg.exclusions == ()
    assert pkg.evidence_requirements == ()
    assert set(pkg.clauses.keys()) == {"C-01", "C-02", "C-03", "C-04", "C-05"}
    assert pkg.resolution_notes


def test_missing_effective_dates_yields_unknown_never_not_in_force(tmp_path: Path):
    policies_file = _write_json(
        tmp_path / "policies.json",
        [
            {
                "policy_id": "POL-NO-DATES",
                "product": "auto-standard",
                "coverage": ["collision_damage"],
                "deductible_eur": 400,
            },
            {
                "policy_id": "POL-HALF-DATES",
                "product": "auto-standard",
                "effective_from": "2026-01-01",
                "coverage": ["collision_damage"],
                "deductible_eur": 400,
            },
        ],
    )
    service = PolicyService.from_files(policies_file, DEFAULT_CONTRACT_PATH)

    pkg_none = service.resolve("POL-NO-DATES", date(2026, 6, 15))
    assert pkg_none.resolution_status == "resolved"
    assert pkg_none.validity_status == "unknown"
    assert pkg_none.effective_from is None
    assert pkg_none.effective_to is None
    assert pkg_none.source_policy_version is None

    pkg_half = service.resolve("POL-HALF-DATES", date(2026, 6, 15))
    assert pkg_half.resolution_status == "resolved"
    assert pkg_half.validity_status == "unknown"
    assert pkg_half.effective_from == date(2026, 1, 1)
    assert pkg_half.effective_to is None


def test_non_overlapping_multiple_versions_select_exact_date_without_latest_fallback(
    tmp_path: Path,
):
    policies_file = _write_json(
        tmp_path / "policies.json",
        [
            {
                "policy_id": "POL-MULTI-001",
                "version": "2025-v1",
                "product": "auto-standard",
                "effective_from": "2025-01-01",
                "effective_to": "2025-12-31",
                "coverage": ["collision_damage"],
                "deductible_eur": 600,
            },
            {
                "policy_id": "POL-MULTI-001",
                "version": "2026-v2",
                "product": "auto-premium",
                "effective_from": "2026-01-01",
                "effective_to": "2026-12-31",
                "coverage": ["collision_damage", "glass"],
                "deductible_eur": 300,
            },
        ],
    )
    service = PolicyService.from_files(policies_file, DEFAULT_CONTRACT_PATH)

    pkg_2025 = service.resolve("POL-MULTI-001", date(2025, 7, 10))
    assert pkg_2025.resolution_status == "resolved"
    assert pkg_2025.validity_status == "in_force"
    assert pkg_2025.source_policy_version == "2025-v1"
    assert pkg_2025.deductible is not None
    assert pkg_2025.deductible.deductible_eur == 600.0

    pkg_2026 = service.resolve("POL-MULTI-001", date(2026, 7, 10))
    assert pkg_2026.resolution_status == "resolved"
    assert pkg_2026.validity_status == "in_force"
    assert pkg_2026.source_policy_version == "2026-v2"
    assert pkg_2026.deductible is not None
    assert pkg_2026.deductible.deductible_eur == 300.0
    assert pkg_2025.source_revision_id != pkg_2026.source_revision_id

    # Incident date after ALL versions -> must NOT silently fall back to 2026-v2!
    pkg_2027 = service.resolve("POL-MULTI-001", date(2027, 2, 1))
    assert pkg_2027.resolution_status == "resolved"
    assert pkg_2027.validity_status == "not_in_force"
    assert pkg_2027.source_policy_version is None
    assert pkg_2027.deductible is None
    assert len(pkg_2027.candidate_revisions) == 2


def test_overlapping_policy_versions_return_ambiguous_version_never_latest(tmp_path: Path):
    policies_file = _write_json(
        tmp_path / "policies.json",
        [
            {
                "policy_id": "POL-OVERLAP",
                "version": "2026-A",
                "product": "auto-standard",
                "effective_from": "2026-01-01",
                "effective_to": "2026-12-31",
                "coverage": ["collision_damage"],
                "deductible_eur": 500,
            },
            {
                "policy_id": "POL-OVERLAP",
                "version": "2026-B",
                "product": "auto-premium",
                "effective_from": "2026-06-01",
                "effective_to": "2027-05-31",
                "coverage": ["collision_damage", "theft"],
                "deductible_eur": 250,
            },
        ],
    )
    catalogue = PolicyCatalogue.from_files(policies_file, DEFAULT_CONTRACT_PATH)
    assert len(catalogue.find_overlapping_entries("POL-OVERLAP")) == 1

    service = PolicyService(catalogue)

    # Inside the overlap window -> ambiguous_version + unknown, never silently picks 2026-B.
    overlap_pkg = service.resolve("POL-OVERLAP", date(2026, 8, 15))
    assert overlap_pkg.resolution_status == "ambiguous_version"
    assert overlap_pkg.validity_status == "unknown"
    assert overlap_pkg.source_policy_version is None
    assert overlap_pkg.deductible is None
    assert len(overlap_pkg.candidate_revisions) == 2

    # Outside the overlap window (only 2026-A active) -> resolves uniquely.
    unique_pkg = service.resolve("POL-OVERLAP", date(2026, 3, 10))
    assert unique_pkg.resolution_status == "resolved"
    assert unique_pkg.validity_status == "in_force"
    assert unique_pkg.source_policy_version == "2026-A"


def test_multiple_versions_with_undated_entry_yields_ambiguous_version(tmp_path: Path):
    policies_file = _write_json(
        tmp_path / "policies.json",
        [
            {
                "policy_id": "POL-UNDATED-SIBLING",
                "version": "dated-2026",
                "effective_from": "2026-01-01",
                "effective_to": "2026-12-31",
                "coverage": ["collision_damage"],
                "deductible_eur": 300,
            },
            {
                "policy_id": "POL-UNDATED-SIBLING",
                "version": "undated-legacy",
                "coverage": ["collision_damage"],
                "deductible_eur": 500,
            },
        ],
    )
    service = PolicyService.from_files(policies_file, DEFAULT_CONTRACT_PATH)
    pkg = service.resolve("POL-UNDATED-SIBLING", date(2026, 5, 1))
    assert pkg.resolution_status == "ambiguous_version"
    assert pkg.validity_status == "unknown"


# ---------------------------------------------------------------------------
# 3. Sample claim inline policy (missing effective dates + French alias)
# ---------------------------------------------------------------------------


def test_sample_claim_inline_policy_preserves_identity_unknown_validity_and_no_fabricated_version():
    claim = load_sample_claim(SAMPLE_CLAIM_PATH)
    service = PolicyService()

    pkg = service.resolve(
        claim.policy.policy_id,
        claim.incident.incident_date,
        inline_policy=claim.policy,
    )

    assert pkg.policy_id == "POL-SYN-001"
    assert pkg.resolution_status == "resolved"
    assert pkg.validity_status == "unknown"
    assert pkg.effective_from is None
    assert pkg.effective_to is None
    assert pkg.source_policy_version is None
    assert pkg.provenance.source_policy_version is None
    assert pkg.source_revision_id.startswith("src-sha256:")
    assert pkg.catalogue_revision == CATALOGUE_REVISION
    assert pkg.deductible is not None
    assert pkg.deductible.deductible_eur == 300.0

    # Alias normalized while raw declaration remains traceable.
    assert len(pkg.declared_coverages) == 1
    cov = pkg.declared_coverages[0]
    assert cov.raw_name == "dommages collision"
    assert cov.canonical_name == "collision_damage"
    assert cov.normalized_from_alias is True
    assert cov.has_grounded_contractual_rule is True
    assert len(pkg.coverage_parts) == 1
    assert pkg.coverage_parts[0].coverage_id == "collision_damage"
    assert pkg.coverage_parts[0].clause_ids == ("C-01",)


def test_inline_policy_id_mismatch_is_rejected():
    service = PolicyService()
    mismatched = PolicyInfo(
        policy_id="POL-OTHER",
        coverages=["collision_damage"],
        deductible_eur=300,
        source_ref="claim.json#/policy",
    )
    with pytest.raises(ValueError, match="does not match"):
        service.resolve("POL-SYN-001", date(2026, 11, 17), inline_policy=mismatched)


# ---------------------------------------------------------------------------
# 4. Coverage catalogue, alias normalization, grounded vs ungrounded rules, C-02 scope
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected_canonical,expected_alias",
    [
        ("dommages collision", "collision_damage", True),
        ("Dommage Collision", "collision_damage", True),
        ("collision_damage", "collision_damage", False),
        ("vol", "theft", True),
        ("bris de glace", "glass", True),
        ("responsabilité civile", "third_party_liability", True),
        ("roadside_assistance", "roadside_assistance", False),
    ],
)
def test_coverage_alias_normalization(raw: str, expected_canonical: str, expected_alias: bool):
    canonical, is_alias = normalize_coverage_name(raw)
    assert canonical == expected_canonical
    assert is_alias is expected_alias


def test_declared_coverages_vs_grounded_rules_do_not_invent_unsupported_clauses():
    service = PolicyService()

    # POL-SYN-AUTO-001 declares collision_damage, theft, glass.
    pkg1 = service.resolve("POL-SYN-AUTO-001", date(2026, 11, 17))
    by_name = {cov.canonical_name: cov for cov in pkg1.declared_coverages}
    assert set(by_name.keys()) == {"collision_damage", "theft", "glass"}
    assert by_name["collision_damage"].has_grounded_contractual_rule is True
    assert by_name["collision_damage"].rule_gap_note is None

    for ungrounded in ("theft", "glass"):
        assert by_name[ungrounded].has_grounded_contractual_rule is False
        assert by_name[ungrounded].rule_gap_note is not None

    # Only collision_damage produces a contractually grounded CoveragePart.
    assert [part.coverage_id for part in pkg1.coverage_parts] == ["collision_damage"]
    assert pkg1.coverage_parts[0].clause_ids == ("C-01",)

    # POL-SYN-AUTO-004 declares only third_party_liability (no grounded coverage clause).
    pkg4 = service.resolve("POL-SYN-AUTO-004", date(2026, 11, 28))
    assert len(pkg4.declared_coverages) == 1
    assert pkg4.declared_coverages[0].canonical_name == "third_party_liability"
    assert pkg4.declared_coverages[0].has_grounded_contractual_rule is False
    assert pkg4.declared_coverages[0].rule_gap_note is not None
    assert pkg4.coverage_parts == ()
    # Full policy context still includes all C-01..C-05 clauses and grounded C-02 exclusion.
    assert set(pkg4.clauses.keys()) == {"C-01", "C-02", "C-03", "C-04", "C-05"}
    assert len(pkg4.exclusions) == 1


def test_c02_exclusion_scope_is_strictly_mechanical_failure_without_collision_under_collision_damage():
    service = PolicyService()
    pkg = service.resolve("POL-SYN-AUTO-001", date(2026, 11, 17))

    assert len(pkg.exclusions) == 1
    excl = pkg.exclusions[0]
    assert excl.clause_ids == ("C-02",)
    assert excl.applies_to_coverages == ("collision_damage",)
    assert excl.excluded_cause == "mechanical_failure"
    assert excl.requires_absence_of_insured_collision is True
    assert excl.description == pkg.clauses["C-02"].text


# ---------------------------------------------------------------------------
# 5. C-03 evidence requirements (alternatives supported, repair estimate not universally mandatory)
# ---------------------------------------------------------------------------


def test_c03_evidence_requirements_model_description_and_reasonable_damage_alternatives():
    service = PolicyService()
    pkg = service.resolve("POL-SYN-AUTO-001", date(2026, 11, 17))

    reqs = {r.requirement_id: r for r in pkg.evidence_requirements}
    assert "req-c03-incident-description" in reqs
    assert "req-c03-reasonable-damage-evidence" in reqs

    desc_req = reqs["req-c03-incident-description"]
    assert desc_req.clause_ids == ("C-03",)
    assert desc_req.mandatory is True
    assert desc_req.missing_is_not_fraud is True

    dmg_req = reqs["req-c03-reasonable-damage-evidence"]
    assert dmg_req.clause_ids == ("C-03",)
    assert dmg_req.evidence_kind == "reasonable_damage_evidence"
    assert dmg_req.missing_is_not_fraud is True
    assert "repair_estimate" in dmg_req.acceptable_alternatives
    assert "corroborating_damage_image" in dmg_req.acceptable_alternatives
    assert "other_damage_documentation" in dmg_req.acceptable_alternatives
    # Repair estimate is an acceptable alternative, NOT hardcoded as a standalone universal requirement.
    assert not any(r.evidence_kind == "repair_estimate" for r in pkg.evidence_requirements)


# ---------------------------------------------------------------------------
# 6. Validation, extra="forbid", immutability, and malformed catalogue errors
# ---------------------------------------------------------------------------


def test_models_enforce_extra_forbid_and_immutability():
    text = "Sample verbatim text."
    sha = compute_text_sha256(text)

    with pytest.raises(ValidationError):
        ClauseSource(
            clause_id="C-01",
            text=text,
            source_ref="doc.md#C-01",
            sha256=sha,
            unexpected_field="nope",  # type: ignore[call-arg]
        )

    clause = ClauseSource(clause_id="C-01", text=text, source_ref="doc.md#C-01", sha256=sha)
    with pytest.raises(ValidationError):
        clause.text = "mutated"  # type: ignore[misc]

    # Corrupted SHA-256 rejected.
    with pytest.raises(ValidationError, match="SHA-256 mismatch"):
        ClauseSource(
            clause_id="C-01",
            text=text,
            source_ref="doc.md#C-01",
            sha256="0" * 64,
        )

    with pytest.raises(ValidationError):
        CoveragePart(
            coverage_id="collision_damage",
            display_name="Collision",
            covered_incident_types=("collision",),
            clause_ids=("C-01",),
            description="desc",
            extra_field=True,  # type: ignore[call-arg]
        )

    with pytest.raises(ValidationError):
        ExclusionRule(
            exclusion_id="ex-1",
            applies_to_coverages=("collision_damage",),
            excluded_cause="mechanical_failure",
            clause_ids=("C-02",),
            description="desc",
            bogus=1,  # type: ignore[call-arg]
        )

    with pytest.raises(ValidationError):
        EndorsementRule(
            endorsement_id="end-1",
            effect="override_exclusion",
            target_coverages=("collision_damage",),
            description="desc",
            bogus=1,  # type: ignore[call-arg]
        )

    with pytest.raises(ValidationError):
        ClausePrecedence(
            higher_priority_id="C-01",
            lower_priority_id="C-01",
            scope="collision_damage",
            rationale="self override invalid",
        )


def test_invalid_date_ranges_and_deductibles_are_rejected(tmp_path: Path):
    with pytest.raises(ValidationError, match="effective_from"):
        PolicyCatalogEntry(
            policy_id="POL-BAD-DATES",
            effective_from=date(2026, 12, 31),
            effective_to=date(2026, 1, 1),
            raw_coverages=("collision_damage",),
            deductible_eur=300,
            source_ref="policies.json#POL-BAD-DATES",
        )

    for bad_deductible in (-100, True, False, float("nan"), float("inf"), "300"):
        with pytest.raises(ValidationError):
            DeductibleRule(
                deductible_eur=bad_deductible,  # type: ignore[arg-type]
                applies_to_coverages=("collision_damage",),
                clause_ids=("C-05",),
                source_ref="policies.json#POL-1",
            )

    bad_file = _write_json(
        tmp_path / "bad_dates.json",
        [
            {
                "policy_id": "POL-1",
                "effective_from": "2026-12-31",
                "effective_to": "2026-01-01",
                "coverage": ["collision_damage"],
                "deductible_eur": 100,
            }
        ],
    )
    with pytest.raises(PolicyCatalogueError, match="effective_from"):
        load_policy_catalog_entries(bad_file)

    bad_ded_file = _write_json(
        tmp_path / "bad_deductible.json",
        [
            {
                "policy_id": "POL-1",
                "effective_from": "2026-01-01",
                "effective_to": "2026-12-31",
                "coverage": ["collision_damage"],
                "deductible_eur": -50,
            }
        ],
    )
    with pytest.raises(PolicyCatalogueError, match="deductible_eur"):
        load_policy_catalog_entries(bad_ded_file)


def test_duplicate_clauses_ambiguous_headings_and_duplicate_entries_fail_explicitly(tmp_path: Path):
    dup_contract = tmp_path / "dup.md"
    dup_contract.write_text(
        "# Policy\n\n## Clause C-01 - First\n\nText one.\n\n## Clause C-01 - Second\n\nText two.\n",
        encoding="utf-8",
    )
    with pytest.raises(PolicyCatalogueError, match="Duplicate clause_id"):
        parse_policy_contract(dup_contract, required_clause_ids=None)

    ambiguous_contract = tmp_path / "ambiguous.md"
    ambiguous_contract.write_text(
        "# Policy\n\n## Some Unstructured Heading\n\nBody text.\n",
        encoding="utf-8",
    )
    with pytest.raises(PolicyCatalogueError, match="Ambiguous or unrecognized clause heading"):
        parse_policy_contract(ambiguous_contract, required_clause_ids=None)

    empty_clause = tmp_path / "empty.md"
    empty_clause.write_text("# Policy\n\n## Clause C-01 - Empty\n\n", encoding="utf-8")
    with pytest.raises(PolicyCatalogueError, match="empty body"):
        parse_policy_contract(empty_clause, required_clause_ids=None)

    missing_required = tmp_path / "partial.md"
    missing_required.write_text("# Policy\n\n## Clause C-01 - Only one\n\nText.\n", encoding="utf-8")
    with pytest.raises(PolicyCatalogueError, match="missing required clauses"):
        parse_policy_contract(missing_required)

    dup_policies = _write_json(
        tmp_path / "dup_policies.json",
        [
            {
                "policy_id": "POL-DUP",
                "effective_from": "2026-01-01",
                "effective_to": "2026-12-31",
                "coverage": ["collision_damage"],
                "deductible_eur": 300,
            },
            {
                "policy_id": "POL-DUP",
                "effective_from": "2026-01-01",
                "effective_to": "2026-12-31",
                "coverage": ["collision_damage"],
                "deductible_eur": 500,
            },
        ],
    )
    with pytest.raises(PolicyCatalogueError, match="Duplicate policy entry"):
        load_policy_catalog_entries(dup_policies)

    extra_key_policies = _write_json(
        tmp_path / "extra_key.json",
        [
            {
                "policy_id": "POL-EXTRA",
                "effective_from": "2026-01-01",
                "effective_to": "2026-12-31",
                "coverage": ["collision_damage"],
                "deductible_eur": 300,
                "invented_field": "invalid",
            }
        ],
    )
    with pytest.raises(PolicyCatalogueError, match="unexpected policy fields"):
        load_policy_catalog_entries(extra_key_policies)


def test_policy_package_rejects_dangling_clause_refs_and_invalid_status_combinations():
    c01_text = "Collision text."
    c01 = ClauseSource(
        clause_id="C-01",
        title="Collision",
        text=c01_text,
        source_ref="doc.md#C-01",
        sha256=compute_text_sha256(c01_text),
    )
    provenance = PolicyProvenance(
        policy_source_ref="policies.json#POL-1",
        policy_source_sha256="a" * 64,
        contract_source_ref="doc.md",
        contract_source_sha256="b" * 64,
        source_policy_version=None,
        source_revision_id="src-sha256:0123456789abcdef",
        catalogue_revision=CATALOGUE_REVISION,
    )

    # Dangling clause C-99 referenced in coverage_parts.
    with pytest.raises(ValidationError, match="absent from clauses"):
        PolicyPackage(
            resolution_status="resolved",
            validity_status="in_force",
            policy_id="POL-1",
            incident_date=date(2026, 6, 1),
            source_policy_version=None,
            source_revision_id=provenance.source_revision_id,
            catalogue_revision=CATALOGUE_REVISION,
            coverage_parts=(
                CoveragePart(
                    coverage_id="collision_damage",
                    display_name="Collision",
                    covered_incident_types=("collision",),
                    clause_ids=("C-99",),
                    description="Invalid ref",
                ),
            ),
            clauses={"C-01": c01},
            provenance=provenance,
        )

    # not_found cannot have validity_status='not_in_force'.
    with pytest.raises(ValidationError, match="validity_status='unknown'"):
        PolicyPackage(
            resolution_status="not_found",
            validity_status="not_in_force",
            policy_id="POL-1",
            incident_date=date(2026, 6, 1),
            source_policy_version=None,
            source_revision_id=provenance.source_revision_id,
            catalogue_revision=CATALOGUE_REVISION,
            clauses={"C-01": c01},
            provenance=provenance,
        )


def test_resolve_rejects_invalid_inputs():
    service = PolicyService()

    with pytest.raises(ValueError, match="policy_id"):
        service.resolve("   ", date(2026, 11, 17))

    with pytest.raises(TypeError, match="datetime.date"):
        service.resolve("POL-SYN-AUTO-001", datetime(2026, 11, 17, 10, 0))

    with pytest.raises(TypeError, match="datetime.date"):
        service.resolve("POL-SYN-AUTO-001", "2026-11-17")  # type: ignore[arg-type]


def test_declared_coverage_without_grounded_rule_requires_rule_gap_note():
    with pytest.raises(ValidationError, match="rule_gap_note"):
        DeclaredCoverage(
            raw_name="theft",
            canonical_name="theft",
            has_grounded_contractual_rule=False,
            rule_gap_note=None,
        )
