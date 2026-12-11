"""Tests d'intégration multimodale (ImageAnalysisAgent + PDFAnalysisAgent -> Orchestrator -> Pipeline -> API)."""

from __future__ import annotations

import io
import json
import re
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from vericlaim.agents.image_analysis import (
    CompositeImageAnalysisBackend,
    ImageAnalysisAgent,
    PretrainedCarDamageBackend,
    PretrainedCarDamageConfig,
    SVGFixtureImageBackend,
)
from vericlaim.agents.pdf_analysis import PDFAnalysisAgent
from vericlaim.api import create_app
from vericlaim.api.store import RunStore
from vericlaim.orchestration import AgentOrchestrator, ClaimsPipeline
from vericlaim.schemas.claim import AttachmentRef, IncidentInfo, NormalizedClaim, PolicyInfo

_EVIDENCE_ID_RE = re.compile(r"^ev-[a-z0-9-]+$")


class _FakeBoxes:
    def __init__(self, detections: list[tuple[list[float], float, int]]) -> None:
        self.xyxy = [d[0] for d in detections]
        self.conf = [d[1] for d in detections]
        self.cls = [d[2] for d in detections]

    def __len__(self) -> int:
        return len(self.xyxy)


class _FakeYOLO:
    names = {
        0: "dent",
        1: "scratch",
        2: "crack",
        3: "shattered_glass",
        4: "broken_lamp",
        5: "flat_tire",
    }

    def __init__(self, detections: list[tuple[list[float], float, int]]) -> None:
        self._detections = detections

    def predict(self, **_kwargs: Any) -> list[Any]:
        return [SimpleNamespace(boxes=_FakeBoxes(self._detections), names=self.names)]


def _make_digital_pdf(pages_lines: list[list[str]]) -> bytes:
    writer = PdfWriter()
    for lines in pages_lines:
        page = writer.add_blank_page(width=595, height=842)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
                NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
            }
        )
        font_ref = writer._add_object(font)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
        )
        if lines:
            cmds = ["BT", "/F1 11 Tf", "50 780 Td", "16 TL"]
            for idx, line in enumerate(lines):
                escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
                cmds.append(f"({escaped}) Tj" if idx == 0 else f"T* ({escaped}) Tj")
            cmds.append("ET")
            stream = DecodedStreamObject()
            stream.set_data("\n".join(cmds).encode("cp1252"))
            page[NameObject("/Contents")] = writer._add_object(stream)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _make_jpeg_bytes(size: tuple[int, int] = (320, 240)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color=(90, 110, 130)).save(buf, format="JPEG")
    return buf.getvalue()


def _build_mocked_image_agent(
    tmp_path: Path, detections: list[tuple[list[float], float, int]]
) -> ImageAnalysisAgent:
    weights = tmp_path / "damage_best.pt"
    weights.write_bytes(b"unit-test-weights")
    pretrained = PretrainedCarDamageBackend(
        PretrainedCarDamageConfig(model_path=weights, confidence_threshold=0.25),
        model_loader=lambda _p: _FakeYOLO(detections),
        device_resolver=lambda: "cpu",
    )
    return ImageAnalysisAgent(
        backend=CompositeImageAnalysisBackend(
            svg_backend=SVGFixtureImageBackend(),
            raster_backend=pretrained,
        )
    )


def test_multimodal_orchestrator_and_claims_pipeline_with_raster_and_digital_pdf(tmp_path):
    img_path = tmp_path / "collision_photo.jpg"
    img_path.write_bytes(_make_jpeg_bytes())

    pdf_path = tmp_path / "repair_estimate.pdf"
    pdf_path.write_bytes(
        _make_digital_pdf(
            [
                [
                    "DEVIS CARROSSERIE",
                    "Reference: DEV-MM-2026-01",
                    "Vehicule: Peugeot 208",
                    "Zone: portiere avant gauche",
                ],
                [
                    "Montant total TTC: 1850 EUR",
                    "Date du devis: 2026-11-18",
                ],
            ]
        )
    )

    claim = NormalizedClaim(
        claim_id="CLM-MM-INT-001",
        domain="auto",
        incident=IncidentInfo(
            incident_date=date(2026, 11, 17),
            incident_type="collision",
            location="Lyon",
            description="Collision latérale sur la portière avant gauche lors d'un stationnement.",
        ),
        declared_amount_eur=1850.0,
        declared_amount_source_ref="submitted#declared_amount_eur",
        source_format="synthetic_dataset",
        source_file="submitted-claim.json",
        policy=PolicyInfo(
            policy_id="POL-SYN-AUTO-001",
            product="auto-premium",
            effective_from=date(2026, 1, 1),
            effective_to=date(2026, 12, 31),
            coverages=["collision_damage", "theft", "glass"],
            deductible_eur=300.0,
            source_ref="policies.json#POL-SYN-AUTO-001",
        ),
        attachments=[
            AttachmentRef(
                attachment_type="image",
                original_path="collision_photo.jpg",
                resolved_path=img_path,
                exists=True,
                filename="collision_photo.jpg",
            ),
            AttachmentRef(
                attachment_type="pdf",
                original_path="repair_estimate.pdf",
                resolved_path=pdf_path,
                exists=True,
                filename="repair_estimate.pdf",
            ),
        ],
    )

    image_agent = _build_mocked_image_agent(tmp_path, [([30.0, 40.0, 220.0, 180.0], 0.89, 0)])
    pdf_agent = PDFAnalysisAgent()
    orchestrator = AgentOrchestrator(image_agent=image_agent, pdf_agent=pdf_agent)
    pipeline = ClaimsPipeline(orchestrator=orchestrator)

    result = pipeline.run(claim)

    # 1. Sorties brutes multimodales présentes et fidèles
    assert len(result.image_outputs) == 1
    assert result.image_outputs[0].status == "analyzed"
    assert result.image_outputs[0].detected_damage is True
    assert result.image_outputs[0].damage_type == "dent"
    assert result.image_outputs[0].severity == "unknown"
    assert result.image_outputs[0].vehicle_zone == "zone non identifiee"
    assert len(result.image_outputs[0].bounding_boxes) == 1

    assert len(result.pdf_outputs) == 1
    assert result.pdf_outputs[0].status == "extracted"
    assert result.pdf_outputs[0].extraction_metadata["extraction_engine"] == "pypdf"
    assert len(result.pdf_outputs[0].page_references) == 2

    # 2. EvidenceStore validé : IDs conformes, uniques, provenance préservée
    ev_ids = [ev.evidence_id for ev in result.evidence_store.evidences]
    assert len(ev_ids) == len(set(ev_ids))
    assert all(_EVIDENCE_ID_RE.match(eid) for eid in ev_ids)
    by_id = {ev.evidence_id: ev for ev in result.evidence_store.evidences}
    assert "ev-image-collision-photo" in by_id
    assert "ev-pdf-estimate-amount" in by_id
    assert by_id["ev-pdf-estimate-amount"].attributes["page_number"] == 2
    assert len(by_id["ev-image-collision-photo"].attributes["bounding_boxes"]) == 1

    # 3. Generator, Reflection et EvidenceValidator intacts :
    # ReflectionAgent détecte honnêtement que vehicle_zone='zone non identifiee' (non inférée
    # depuis une bbox seule) et corrige declared_vs_visual_damage -> ambiguous (validation_passed=True).
    assert result.final_analysis is not None
    assert result.final_analysis.validation_passed is True
    assert result.final_analysis.reflection_decision == "corrected"
    assert any(
        c.affected_target_key == "declared_vs_visual_damage"
        for c in result.final_analysis.reflection_output.critiques
    )

    # 4. Décision gouvernée par les règles Python existantes :
    # Police résolue/en vigueur + zone visuelle non identifiée -> human_review (jamais fraude)
    assert result.policy_package.resolution_status == "resolved"
    assert result.policy_package.validity_status == "in_force"
    assert result.coverage_assessment.decision == "undetermined"
    assert result.final_decision.final_route == "human_review"
    assert result.fraud_assessment.risk in ("low", "unknown")


def test_scanned_pdf_and_no_detection_image_routes_to_human_review_not_fraud(tmp_path):
    img_path = tmp_path / "no_det.jpg"
    img_path.write_bytes(_make_jpeg_bytes())

    scanned_pdf = tmp_path / "scanned.pdf"
    scanned_pdf.write_bytes(_make_digital_pdf([[]]))

    claim = NormalizedClaim(
        claim_id="CLM-MM-INT-002",
        domain="auto",
        incident=IncidentInfo(
            incident_date=date(2026, 11, 17),
            incident_type="collision",
            location="Paris",
            description="Choc arrière en circulation urbaine.",
        ),
        declared_amount_eur=1400.0,
        declared_amount_source_ref="submitted#declared_amount_eur",
        source_format="synthetic_dataset",
        source_file="submitted-claim.json",
        policy=PolicyInfo(
            policy_id="POL-SYN-AUTO-001",
            product="auto-premium",
            effective_from=date(2026, 1, 1),
            effective_to=date(2026, 12, 31),
            coverages=["collision_damage", "theft", "glass"],
            deductible_eur=300.0,
            source_ref="policies.json#POL-SYN-AUTO-001",
        ),
        attachments=[
            AttachmentRef(
                attachment_type="image",
                original_path="no_det.jpg",
                resolved_path=img_path,
                exists=True,
                filename="no_det.jpg",
            ),
            AttachmentRef(
                attachment_type="pdf",
                original_path="scanned.pdf",
                resolved_path=scanned_pdf,
                exists=True,
                filename="scanned.pdf",
            ),
        ],
    )

    image_agent = _build_mocked_image_agent(tmp_path, [])
    pipeline = ClaimsPipeline(
        orchestrator=AgentOrchestrator(image_agent=image_agent, pdf_agent=PDFAnalysisAgent())
    )
    res = pipeline.run(claim)

    assert res.pdf_outputs[0].status == "scanned_ocr_required"
    assert res.pdf_outputs[0].ocr_applied is False
    assert res.image_outputs[0].status == "uncertain"
    assert res.image_outputs[0].detected_damage is False
    # Absence de détection / PDF scanné -> revue humaine, jamais accusation de fraude
    assert res.coverage_assessment.decision == "undetermined"
    assert res.final_decision.final_route == "human_review"
    assert res.fraud_assessment.risk in ("low", "unknown")


def test_fastapi_submit_multimodal_raster_and_digital_pdf(tmp_path):
    store = RunStore(upload_root=tmp_path / "uploads")
    image_agent = _build_mocked_image_agent(
        tmp_path,
        [([40.0, 50.0, 210.0, 190.0], 0.86, 0)],
    )
    app = create_app(run_store=store, image_agent=image_agent, pdf_agent=PDFAnalysisAgent())

    claim_payload = {
        "claim_id": "CLM-API-MM-001",
        "policy_id": "POL-SYN-AUTO-001",
        "incident_date": "2026-11-17",
        "incident_type": "collision",
        "location": "Lyon",
        "description": "Choc latéral gauche sur la portière avant gauche.",
        "declared_amount_eur": 1850.0,
    }
    pdf_bytes = _make_digital_pdf(
        [
            [
                "Reference: DEV-API-MM-1",
                "Zone: portiere avant gauche",
                "Montant total TTC: 1850 EUR",
                "Date du devis: 2026-11-18",
            ]
        ]
    )
    jpg_bytes = _make_jpeg_bytes()

    with TestClient(app) as client:
        resp = client.post(
            "/api/runs/submit",
            data={"claim": json.dumps(claim_payload)},
            files=[
                ("files", ("damage_photo.jpg", jpg_bytes, "image/jpeg")),
                ("files", ("repair_estimate.pdf", pdf_bytes, "application/pdf")),
            ],
        )
        assert resp.status_code == 202
        run_id = resp.json()["run_id"]

        run_resp = client.get(f"/api/runs/{run_id}")
        assert run_resp.status_code == 200
        record = run_resp.json()
        assert record["status"] == "completed"
        result = record["result"]

        # Compatible directement avec l'onglet AI Analysis du Claim Workspace
        assert len(result["image_outputs"]) == 1
        assert result["image_outputs"][0]["status"] == "analyzed"
        assert result["image_outputs"][0]["detected_damage"] is True
        assert result["image_outputs"][0]["severity"] == "unknown"
        assert len(result["image_outputs"][0]["bounding_boxes"]) == 1

        assert len(result["pdf_outputs"]) == 1
        assert result["pdf_outputs"][0]["status"] == "extracted"
        assert result["pdf_outputs"][0]["document_type"] == "repair_estimate"
        assert result["pdf_outputs"][0]["extraction_metadata"]["extraction_engine"] == "pypdf"

        # Preuve image + PDF dans EvidenceStore + décision gouvernée par les règles Python
        ev_ids = {ev["evidence_id"] for ev in result["evidence_store"]["evidences"]}
        assert "ev-image-damage-photo" in ev_ids
        assert "ev-pdf-estimate-amount" in ev_ids
        assert result["final_analysis"]["validation_passed"] is True
        assert result["policy_package"]["resolution_status"] == "resolved"
        # Zone carrosserie non déduite d'une bbox seule -> ReflectionAgent corrige -> human_review
        assert result["final_decision"]["coverage_decision"] == "undetermined"
        assert result["final_decision"]["final_route"] == "human_review"


def test_svg_fixture_with_digital_pypdf_estimate_reaches_covered_automatic(tmp_path):
    svg_path = Path(__file__).resolve().parent.parent / "data" / "sample-claim" / "damage-left-side.svg"
    pdf_path = tmp_path / "digital_estimate.pdf"
    pdf_path.write_bytes(
        _make_digital_pdf(
            [
                [
                    "Reference: DEV-AUTO-COVER-1",
                    "Zone: portiere avant gauche",
                    "Montant total TTC: 1850 EUR",
                    "Date du devis: 2026-11-18",
                ]
            ]
        )
    )

    claim = NormalizedClaim(
        claim_id="CLM-MM-INT-003",
        domain="auto",
        incident=IncidentInfo(
            incident_date=date(2026, 11, 17),
            incident_type="collision",
            location="Lyon",
            description="Collision latérale sur la portière avant gauche.",
        ),
        declared_amount_eur=1850.0,
        declared_amount_source_ref="submitted#declared_amount_eur",
        source_format="synthetic_dataset",
        source_file="submitted-claim.json",
        policy=PolicyInfo(
            policy_id="POL-SYN-AUTO-001",
            product="auto-premium",
            effective_from=date(2026, 1, 1),
            effective_to=date(2026, 12, 31),
            coverages=["collision_damage", "theft", "glass"],
            deductible_eur=300.0,
            source_ref="policies.json#POL-SYN-AUTO-001",
        ),
        attachments=[
            AttachmentRef(
                attachment_type="image",
                original_path="damage-left-side.svg",
                resolved_path=svg_path,
                exists=True,
                filename="damage-left-side.svg",
            ),
            AttachmentRef(
                attachment_type="pdf",
                original_path="digital_estimate.pdf",
                resolved_path=pdf_path,
                exists=True,
                filename="digital_estimate.pdf",
            ),
        ],
    )

    image_agent = _build_mocked_image_agent(tmp_path, [])
    pipeline = ClaimsPipeline(
        orchestrator=AgentOrchestrator(image_agent=image_agent, pdf_agent=PDFAnalysisAgent())
    )
    res = pipeline.run(claim)

    assert res.image_outputs[0].is_synthetic_fixture is True
    assert res.pdf_outputs[0].status == "extracted"
    assert res.pdf_outputs[0].extraction_metadata["extraction_engine"] == "pypdf"
    assert res.final_analysis is not None
    assert res.final_analysis.validation_passed is True
    assert res.final_analysis.reflection_decision == "approved"
    assert res.coverage_assessment.decision == "covered"
    assert res.fraud_assessment.risk == "low"
    assert res.final_decision.final_route == "automatic"


def test_high_confidence_false_positive_image_cannot_establish_fraud_or_automatic_decision(tmp_path):
    """Régression de sécurité : une détection image à fort score sans zone/gravité vérifiée
    (cas faux positif sur véhicule sain) ne peut ni établir une fraude ni déclencher une
    décision automatique non étayée à travers ReflectionAgent, FraudAssessment et DecisionRouter.
    """
    fp_img = tmp_path / "clean_car_fp.jpg"
    fp_img.write_bytes(_make_jpeg_bytes(size=(640, 480)))

    # Reproduit exactement un faux positif à forte confiance (shattered_glass 0.94, scratch 0.56)
    image_agent = _build_mocked_image_agent(
        tmp_path,
        [
            ([120.0, 40.0, 460.0, 180.0], 0.9354, 3),  # shattered_glass
            ([260.0, 170.0, 560.0, 290.0], 0.5641, 1),  # scratch
        ],
    )

    base_policy = PolicyInfo(
        policy_id="POL-SYN-AUTO-001",
        product="auto-premium",
        effective_from=date(2026, 1, 1),
        effective_to=date(2026, 12, 31),
        coverages=["collision_damage", "theft", "glass"],
        deductible_eur=300.0,
        source_ref="policies.json#POL-SYN-AUTO-001",
    )

    # Cas 1 : image faux positif seule (sans devis)
    image_only_claim = NormalizedClaim(
        claim_id="CLM-FP-SAFE-001",
        domain="auto",
        incident=IncidentInfo(
            incident_date=date(2026, 11, 17),
            incident_type="collision",
            location="Lyon",
            description="Collision latérale sur la portière avant gauche.",
        ),
        declared_amount_eur=1850.0,
        declared_amount_source_ref="submitted#declared_amount_eur",
        source_format="synthetic_dataset",
        source_file="submitted-claim.json",
        policy=base_policy,
        attachments=[
            AttachmentRef(
                attachment_type="image",
                original_path="clean_car_fp.jpg",
                resolved_path=fp_img,
                exists=True,
                filename="clean_car_fp.jpg",
            ),
        ],
    )

    # Cas 2 : image faux positif accompagnée d'un devis numérique valide
    pdf_path = tmp_path / "valid_estimate.pdf"
    pdf_path.write_bytes(
        _make_digital_pdf(
            [
                [
                    "Reference: DEV-FP-SAFE-2",
                    "Zone: portiere avant gauche",
                    "Montant total TTC: 1850 EUR",
                    "Date du devis: 2026-11-18",
                ]
            ]
        )
    )
    image_and_pdf_claim = image_only_claim.model_copy(
        update={
            "claim_id": "CLM-FP-SAFE-002",
            "attachments": [
                *image_only_claim.attachments,
                AttachmentRef(
                    attachment_type="pdf",
                    original_path="valid_estimate.pdf",
                    resolved_path=pdf_path,
                    exists=True,
                    filename="valid_estimate.pdf",
                ),
            ],
        }
    )

    pipeline = ClaimsPipeline(
        orchestrator=AgentOrchestrator(image_agent=image_agent, pdf_agent=PDFAnalysisAgent())
    )

    for claim in (image_only_claim, image_and_pdf_claim):
        res = pipeline.run(claim)

        # Sortie image honnête : candidats non vérifiés, sans zone ni gravité inventée
        assert len(res.image_outputs) == 1
        img_out = res.image_outputs[0]
        assert img_out.detected_damage is True
        assert img_out.vehicle_zone == "zone non identifiee"
        assert img_out.severity == "unknown"
        assert (
            "Model detections are unverified candidates, not confirmed physical damage."
            in img_out.summary
        )

        # ReflectionAgent corrige la cohérence visuelle faute de zone carrosserie exploitable
        assert res.final_analysis is not None
        assert res.final_analysis.validation_passed is True
        assert res.final_analysis.reflection_decision == "corrected"
        assert any(
            c.affected_target_key == "declared_vs_visual_damage"
            for c in res.final_analysis.reflection_output.critiques
        )

        # FraudAssessment : la détection image seule n'établit jamais une fraude
        assert res.fraud_assessment.risk not in ("medium", "high")
        assert res.fraud_assessment.signals == ()

        # DecisionRouter : jamais de décision automatique non étayée ni de fraud_review
        assert res.final_decision.coverage_decision == "undetermined"
        assert res.final_decision.final_route == "human_review"
        assert res.final_decision.final_route not in ("automatic", "fraud_review")
