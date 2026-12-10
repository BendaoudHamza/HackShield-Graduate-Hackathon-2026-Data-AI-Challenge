import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from vericlaim.analysis import analyze_evidence_consistency, classify_evidence_relevance
from vericlaim.ingestion import build_evidence_store, load_sample_claim, load_synthetic_claim
from vericlaim.schemas import (
    ConsistencyReport,
    Evidence,
    EvidenceStore,
    FraudAssessment,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_CLAIM = REPO_ROOT / "data" / "sample-claim" / "claim.json"
SYN_DIR = REPO_ROOT / "data" / "synthetic-dataset"
CLAIMS = SYN_DIR / "claims.json"
POLICIES = SYN_DIR / "policies.json"


def _make_store(
    *,
    claim_id: str = "CLM-GEN-001",
    incident_date: str = "2026-11-17",
    incident_type: str | None = "collision",
    description: str = "Choc lateral gauche en stationnement.",
    declared_amount: float = 1850.0,
    estimate_date: str | None = "2026-11-18",
    estimate_amount: float | None = 1850.0,
    estimate_zone: str | None = "aile avant gauche et portiere avant gauche",
    image_zone: str | None = "portiere avant gauche",
    image_damage: bool | None = True,
) -> EvidenceStore:
    desc_attrs: dict = {"description": description}
    if incident_type is not None:
        desc_attrs["incident_type"] = incident_type

    evidences = [
        Evidence(
            evidence_id="ev-form-incident-date",
            source_type="form",
            source_ref="claims.json#date",
            claim=f"Date sinistre : {incident_date}.",
            confidence=1.0,
            attributes={"incident_date": incident_date},
        ),
        Evidence(
            evidence_id="ev-form-incident-description",
            source_type="form",
            source_ref="claims.json#description",
            claim=description,
            confidence=1.0,
            attributes=desc_attrs,
        ),
        Evidence(
            evidence_id="ev-form-declared-amount",
            source_type="form",
            source_ref="claims.json#amount",
            claim=f"Montant declare : {declared_amount} EUR.",
            confidence=1.0,
            attributes={"declared_amount_eur": declared_amount},
        ),
        Evidence(
            evidence_id="ev-policy-coverage",
            source_type="contract",
            source_ref="policies.json#POL-1",
            claim="Police auto.",
            confidence=1.0,
            attributes={"policy_id": "POL-1", "coverages": ["collision_damage"], "deductible_eur": 300},
        ),
    ]
    if estimate_date is not None and estimate_amount is not None and estimate_zone is not None:
        evidences.extend(
            [
                Evidence(
                    evidence_id="ev-pdf-estimate-zone",
                    source_type="pdf",
                    source_ref="est.txt#Zone",
                    claim=f"Zone : {estimate_zone}.",
                    confidence=0.99,
                    attributes={"damaged_zone": estimate_zone, "document_format": "text"},
                ),
                Evidence(
                    evidence_id="ev-pdf-estimate-amount",
                    source_type="pdf",
                    source_ref="est.txt#Montant",
                    claim=f"Montant : {estimate_amount} EUR.",
                    confidence=0.99,
                    attributes={"amount_eur": estimate_amount, "document_format": "text"},
                ),
                Evidence(
                    evidence_id="ev-pdf-estimate-date",
                    source_type="pdf",
                    source_ref="est.txt#Date",
                    claim=f"Date : {estimate_date}.",
                    confidence=0.99,
                    attributes={"estimate_date": estimate_date, "document_format": "text"},
                ),
            ]
        )
    if image_zone is not None:
        evidences.append(
            Evidence(
                evidence_id="ev-image-vehicle",
                source_type="image",
                source_ref="img.svg#zone",
                claim=f"Analyse visuelle sur {image_zone}.",
                confidence=0.9,
                attributes={"zone": image_zone, "damage_detected": image_damage, "severity": "moderate"},
            )
        )
    return EvidenceStore(
        claim_id=claim_id,
        domain="auto",
        evidences=evidences,
        fraud=FraudAssessment(score=0.0, signals=[]),
        consistency=ConsistencyReport(status="consistent", issues=[]),
    )


# ------------------------------------------------------- dossiers officiels
def test_sample_claim_relevant_and_consistent():
    store = build_evidence_store(load_sample_claim(SAMPLE_CLAIM))
    res = analyze_evidence_consistency(store)
    assert res.incident_category == "collision"
    assert res.evidence_store.consistency.status == "consistent"
    assert res.evidence_store.consistency.issues == []
    assert res.evidence_store.fraud.score == 0.0
    assert all(r.status == "relevant" for r in res.relevance)


def test_syn_001_relevant_and_consistent():
    store = build_evidence_store(load_synthetic_claim("CLM-SYN-001", CLAIMS, POLICIES))
    res = analyze_evidence_consistency(store)
    assert res.incident_category == "collision"
    assert res.evidence_store.consistency.status == "consistent"
    assert res.evidence_store.fraud.score == 0.0 and res.evidence_store.fraud.signals == []
    assert all(r.status == "relevant" for r in res.relevance)


def test_syn_002_missing_estimate_is_sufficiency_issue_not_fraud():
    store = build_evidence_store(load_synthetic_claim("CLM-SYN-002", CLAIMS, POLICIES))
    res = analyze_evidence_consistency(store)
    assert res.incident_category == "collision"
    assert res.evidence_store.consistency.status == "ambiguous"
    assert res.evidence_store.fraud.score == 0.0
    assert res.evidence_store.fraud.signals == []
    by_check = {f.check: f for f in res.findings}
    assert by_check["evidence_sufficiency"].outcome == "ambiguous"
    assert by_check["declared_vs_visual_damage"].outcome == "ambiguous"
    assert all(f.outcome != "inconsistent" for f in res.findings)


def test_syn_003_bodywork_estimate_relevant_and_contradictions_detected():
    store = build_evidence_store(load_synthetic_claim("CLM-SYN-003", CLAIMS, POLICIES))
    res = analyze_evidence_consistency(store)
    rel = res.relevance_by_id()
    assert res.incident_category == "collision"
    assert rel["ev-pdf-estimate-amount"].status == "relevant"
    assert rel["ev-pdf-estimate-date"].status == "relevant"
    assert res.evidence_store.consistency.status == "inconsistent"
    by_check = {f.check: f for f in res.findings}
    assert by_check["incident_vs_document_date"].outcome == "inconsistent"
    assert set(by_check["incident_vs_document_date"].evidence_ids) == {
        "ev-form-incident-date",
        "ev-pdf-estimate-date",
    }
    assert by_check["declared_vs_estimate_amount"].outcome == "inconsistent"
    assert set(by_check["declared_vs_estimate_amount"].evidence_ids) == {
        "ev-form-declared-amount",
        "ev-pdf-estimate-amount",
    }
    # Séparation stricte : pas de score de fraude calculé ici.
    assert res.evidence_store.fraud.score == 0.0 and res.evidence_store.fraud.signals == []


def test_syn_004_bodywork_estimate_preserved_but_excluded_as_not_applicable():
    store = build_evidence_store(load_synthetic_claim("CLM-SYN-004", CLAIMS, POLICIES))
    res = analyze_evidence_consistency(store)
    rel = res.relevance_by_id()

    assert res.incident_category == "mechanical_failure"
    # Toutes les preuves ingérées sont conservées dans l'EvidenceStore avec leur provenance.
    assert len(res.evidence_store.evidences) == len(store.evidences)
    by_id = {e.evidence_id: e for e in res.evidence_store.evidences}
    for pdf_id in (
        "ev-pdf-estimate-reference",
        "ev-pdf-estimate-zone",
        "ev-pdf-estimate-amount",
        "ev-pdf-estimate-date",
    ):
        assert pdf_id in by_id
        assert by_id[pdf_id].source_ref.startswith("repair-estimate.txt#")
        assert rel[pdf_id].status == "not_applicable"
        assert by_id[pdf_id].attributes["relevance_status"] == "not_applicable"

    by_check = {f.check: f for f in res.findings}
    assert by_check["incident_vs_document_date"].outcome == "skipped"
    assert "ev-pdf-estimate-date" in by_check["incident_vs_document_date"].excluded_evidence_ids
    assert by_check["declared_vs_estimate_amount"].outcome == "skipped"
    assert "ev-pdf-estimate-amount" in by_check["declared_vs_estimate_amount"].excluded_evidence_ids
    assert by_check["incident_vs_estimate_damage"].outcome == "skipped"
    # Aucune contradiction non justifiée ne doit être levée.
    assert res.evidence_store.consistency.status == "consistent"
    assert res.evidence_store.consistency.issues == []
    assert res.evidence_store.fraud.score == 0.0


# ------------------------- indépendance vis-à-vis des identifiants & 3 états
def test_relevance_does_not_depend_on_claim_ids():
    # Même avec l'identifiant CLM-SYN-004, une collision rend le devis carrosserie pertinent.
    collision_with_syn4_id = _make_store(
        claim_id="CLM-SYN-004",
        incident_type="collision",
        description="Lateral impact while parking.",
        incident_date="2026-11-25",
        estimate_date="2026-11-18",
        declared_amount=9800.0,
        estimate_amount=1850.0,
    )
    res_a = analyze_evidence_consistency(collision_with_syn4_id)
    assert res_a.relevance_by_id()["ev-pdf-estimate-amount"].status == "relevant"
    assert res_a.evidence_store.consistency.status == "inconsistent"

    # Et un identifiant quelconque avec panne mécanique exclut le devis carrosserie.
    mech_generic = _make_store(
        claim_id="CLM-ARBITRARY-999",
        incident_type="mechanical_failure",
        description="Engine failure without a collision.",
        incident_date="2026-11-25",
        estimate_date="2026-11-18",
        declared_amount=9800.0,
        estimate_amount=1850.0,
        image_zone=None,
    )
    res_b = analyze_evidence_consistency(mech_generic)
    assert res_b.relevance_by_id()["ev-pdf-estimate-amount"].status == "not_applicable"
    assert res_b.evidence_store.consistency.status == "consistent"


def test_mechanical_estimate_is_relevant_for_mechanical_failure_and_checked():
    store = _make_store(
        claim_id="CLM-MECH-777",
        incident_type="mechanical_failure",
        description="Panne moteur soudaine sur autoroute sans collision.",
        incident_date="2026-11-25",
        estimate_date="2026-11-18",
        declared_amount=3000.0,
        estimate_amount=3000.0,
        estimate_zone="bloc moteur et culasse",
        image_zone=None,
    )
    res = analyze_evidence_consistency(store)
    assert res.relevance_by_id()["ev-pdf-estimate-date"].status == "relevant"
    assert res.evidence_store.consistency.status == "inconsistent"
    assert any(
        f.check == "incident_vs_document_date" and f.outcome == "inconsistent"
        for f in res.findings
    )


def test_uncertain_relevance_produces_no_contradiction_nor_fraud():
    # Cas 1 : nature du sinistre inconnue.
    vague = _make_store(
        claim_id="CLM-UNC-1",
        incident_type=None,
        description="Incident declare sur le vehicule.",
        incident_date="2026-11-25",
        estimate_date="2026-11-18",
        declared_amount=9000.0,
        estimate_amount=1200.0,
        image_zone="zone non identifiee",
        image_damage=None,
    )
    res_vague = analyze_evidence_consistency(vague)
    assert res_vague.incident_category == "unknown"
    assert res_vague.relevance_by_id()["ev-pdf-estimate-amount"].status == "uncertain"
    assert res_vague.relevance_by_id()["ev-image-vehicle"].status == "uncertain"
    assert res_vague.evidence_store.consistency.status == "consistent"
    assert res_vague.evidence_store.fraud.score == 0.0 and res_vague.evidence_store.fraud.signals == []

    # Cas 2 : collision avec un devis purement mécanique -> uncertain.
    mixed = _make_store(
        claim_id="CLM-UNC-2",
        incident_type="collision",
        description="Choc avant.",
        incident_date="2026-11-25",
        estimate_date="2026-11-18",
        declared_amount=9000.0,
        estimate_amount=1200.0,
        estimate_zone="alternateur et boite de vitesses",
        image_zone="pare-chocs avant",
        image_damage=True,
    )
    res_mixed = analyze_evidence_consistency(mixed)
    assert res_mixed.relevance_by_id()["ev-pdf-estimate-amount"].status == "uncertain"
    assert all(f.outcome != "inconsistent" for f in res_mixed.findings)
    assert res_mixed.evidence_store.fraud.score == 0.0


def test_all_three_relevance_states_exercised_together():
    store = _make_store(
        claim_id="CLM-3STATES",
        incident_type="collision",
        description="Choc lateral gauche.",
        estimate_zone="portiere avant gauche",
        image_zone="zone non identifiee",
        image_damage=None,
    )
    # Ajouter une image ou un audio ou verifier les 3 etats via classify_evidence_relevance
    # En ajoutant un second document mécanique (uncertain) et en testant un cas mécanique (not_applicable).
    store_with_extra = store.model_copy(
        update={
            "evidences": [
                *store.evidences,
                Evidence(
                    evidence_id="ev-pdf-mech-zone",
                    source_type="pdf",
                    source_ref="mech.txt#Zone",
                    claim="Remplacement alternateur.",
                    confidence=0.95,
                    attributes={"damaged_zone": "alternateur"},
                ),
            ]
        }
    )
    cat, rels = classify_evidence_relevance(store_with_extra)
    assert cat == "collision"
    by_id = {r.evidence_id: r for r in rels}
    assert by_id["ev-pdf-estimate-zone"].status == "relevant"
    assert by_id["ev-pdf-mech-zone"].status == "uncertain"
    assert by_id["ev-image-vehicle"].status == "uncertain"

    mech_store = _make_store(
        claim_id="CLM-NA",
        incident_type="mechanical_failure",
        description="Panne moteur sans collision.",
    )
    _, mech_rels = classify_evidence_relevance(mech_store)
    assert {r.evidence_id: r.status for r in mech_rels}["ev-pdf-estimate-zone"] == "not_applicable"


# ---------------------------------------------- contrôles croisés détaillés
def test_zone_contradiction_between_description_and_estimate():
    store = _make_store(
        claim_id="CLM-ZONE-1",
        description="Choc arriere lors d'un recul.",
        estimate_zone="pare-chocs avant",
        image_zone=None,
    )
    res = analyze_evidence_consistency(store)
    assert res.evidence_store.consistency.status == "inconsistent"
    assert any(
        f.check == "incident_vs_estimate_damage" and f.outcome == "inconsistent"
        for f in res.findings
    )


def test_zone_contradiction_with_visual_svg_fixture(tmp_path):
    svg_path = tmp_path / "rear.svg"
    svg_path.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><text>Zone : pare-chocs arriere</text>'
        '<rect fill="#dc4b4b"/></svg>',
        encoding="utf-8",
    )
    claim_data = json.loads((REPO_ROOT / "data" / "sample-claim" / "claim.json").read_text(encoding="utf-8"))
    claim_data["incident"]["description"] = "Choc frontal sur pare-chocs avant."
    claim_data["attachments"] = [
        {"type": "image", "path": "rear.svg"},
        {"type": "pdf", "path": "repair-estimate.txt"},
    ]
    (tmp_path / "claim.json").write_text(json.dumps(claim_data), encoding="utf-8")
    (tmp_path / "repair-estimate.txt").write_text(
        "Reference: DEV-1\nZone: pare-chocs avant\nMontant total TTC: 1850 EUR\nDate du devis: 2026-11-18\n",
        encoding="utf-8",
    )
    from vericlaim.ingestion import load_sample_claim

    store = build_evidence_store(load_sample_claim(tmp_path / "claim.json"))
    res = analyze_evidence_consistency(store)
    assert res.evidence_store.consistency.status == "inconsistent"
    assert any(
        f.check == "declared_vs_visual_damage" and f.outcome == "inconsistent"
        for f in res.findings
    )


def test_moderate_amount_gap_is_ambiguous():
    store = _make_store(
        declared_amount=1300.0,
        estimate_amount=1000.0,
        image_zone="portiere avant gauche",
        image_damage=True,
    )
    res = analyze_evidence_consistency(store)
    assert res.evidence_store.consistency.status == "ambiguous"
    assert any(
        f.check == "declared_vs_estimate_amount" and f.outcome == "ambiguous"
        for f in res.findings
    )


def test_official_consistency_status_does_not_allow_not_applicable():
    with pytest.raises(ValidationError):
        ConsistencyReport(status="not_applicable", issues=[])  # type: ignore[arg-type]


def test_analyzed_evidence_store_matches_official_contract():
    schema = json.loads((REPO_ROOT / "contracts" / "evidence-store.schema.json").read_text(encoding="utf-8"))
    store = build_evidence_store(load_synthetic_claim("CLM-SYN-004", CLAIMS, POLICIES))
    analyzed = analyze_evidence_consistency(store).evidence_store
    dumped = analyzed.model_dump(mode="json")
    assert set(schema["required"]) <= set(dumped)
    assert dumped["consistency"]["status"] in schema["properties"]["consistency"]["properties"]["status"]["enum"]
    for ev in dumped["evidences"]:
        assert ev["source_type"] in schema["properties"]["evidences"]["items"]["properties"]["source_type"]["enum"]
