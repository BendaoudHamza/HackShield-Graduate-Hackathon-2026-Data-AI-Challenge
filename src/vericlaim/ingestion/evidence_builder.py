"""Convert normalized claim facts and parsed documents into a validated EvidenceStore."""

import re
import unicodedata
from pathlib import Path

from vericlaim.ingestion.estimate_parser import parse_repair_estimate
from vericlaim.schemas.claim import (
    ImageAnalysisResult,
    IngestionError,
    NormalizedClaim,
    RepairEstimateData,
)
from vericlaim.schemas.evidence import (
    ConsistencyReport,
    Evidence,
    EvidenceStore,
    FraudAssessment,
)
from vericlaim.vision.svg_analyzer import ImageAnalyzer, analyze_svg_image


def _slugify(name: str) -> str:
    decomposed = unicodedata.normalize("NFKD", name)
    ascii_text = "".join(c for c in decomposed if not unicodedata.combining(c)).lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    return slug or "item"


def build_image_evidence(analysis: ImageAnalysisResult, *, evidence_id: str) -> Evidence:
    return Evidence(
        evidence_id=evidence_id,
        source_type="image",
        source_ref=f"{analysis.source_ref}#{_slugify(analysis.zone)}",
        claim=analysis.summary,
        confidence=analysis.confidence,
        attributes={
            "zone": analysis.zone,
            "damage_detected": analysis.damage_detected,
            "severity": analysis.severity,
            "image_format": analysis.image_format,
            "visual_cues": analysis.visual_cues,
        },
    )


def build_claim_evidences(claim: NormalizedClaim) -> list[Evidence]:
    incident = claim.incident
    description_attrs: dict = {"description": incident.description}
    if incident.incident_type is not None:
        description_attrs["incident_type"] = incident.incident_type
    if incident.location is not None:
        description_attrs["location"] = incident.location

    policy = claim.policy
    policy_attrs: dict = {
        "policy_id": policy.policy_id,
        "coverages": policy.coverages,
        "deductible_eur": policy.deductible_eur,
    }
    if policy.product is not None:
        policy_attrs["product"] = policy.product
    if policy.effective_from is not None:
        policy_attrs["effective_from"] = policy.effective_from.isoformat()
    if policy.effective_to is not None:
        policy_attrs["effective_to"] = policy.effective_to.isoformat()

    base = claim.source_file
    return [
        Evidence(
            evidence_id="ev-form-incident-date",
            source_type="form",
            source_ref=f"{base}#incident/date",
            claim=f"La date du sinistre declaree est le {incident.incident_date.isoformat()}.",
            confidence=1.0,
            attributes={"incident_date": incident.incident_date.isoformat()},
        ),
        Evidence(
            evidence_id="ev-form-incident-description",
            source_type="form",
            source_ref=f"{base}#incident/description",
            claim=f"Description declaree du sinistre : {incident.description}",
            confidence=1.0,
            attributes=description_attrs,
        ),
        Evidence(
            evidence_id="ev-form-declared-amount",
            source_type="form",
            source_ref=claim.declared_amount_source_ref,
            claim=f"Le montant declare du sinistre est de {claim.declared_amount_eur:g} EUR.",
            confidence=1.0,
            attributes={"declared_amount_eur": claim.declared_amount_eur},
        ),
        Evidence(
            evidence_id="ev-policy-coverage",
            source_type="contract",
            source_ref=policy.source_ref,
            claim=(
                f"La police {policy.policy_id} couvre : {', '.join(policy.coverages)} "
                f"(franchise {policy.deductible_eur:g} EUR)."
            ),
            confidence=1.0,
            attributes=policy_attrs,
        ),
    ]


def build_estimate_evidences(estimate: RepairEstimateData) -> list[Evidence]:
    ref = estimate.source_ref
    common = {"document_format": "text"}
    return [
        Evidence(
            evidence_id="ev-pdf-estimate-reference",
            source_type="pdf",
            source_ref=f"{ref}#Reference",
            claim=f"Le devis porte la reference {estimate.reference}.",
            confidence=0.99,
            attributes={
                "reference": estimate.reference,
                **({"vehicle_model": estimate.vehicle_model} if estimate.vehicle_model else {}),
                **common,
            },
        ),
        Evidence(
            evidence_id="ev-pdf-estimate-zone",
            source_type="pdf",
            source_ref=f"{ref}#Zone",
            claim=f"Le devis concerne la zone : {estimate.damaged_zone}.",
            confidence=0.99,
            attributes={"damaged_zone": estimate.damaged_zone, **common},
        ),
        Evidence(
            evidence_id="ev-pdf-estimate-amount",
            source_type="pdf",
            source_ref=f"{ref}#Montant total TTC",
            claim=f"Le devis de reparation indique un montant de {estimate.amount_eur:g} EUR TTC.",
            confidence=0.99,
            attributes={"amount_eur": estimate.amount_eur, **common},
        ),
        Evidence(
            evidence_id="ev-pdf-estimate-date",
            source_type="pdf",
            source_ref=f"{ref}#Date du devis",
            claim=f"Le devis est date du {estimate.estimate_date.isoformat()}.",
            confidence=0.99,
            attributes={"estimate_date": estimate.estimate_date.isoformat(), **common},
        ),
    ]


def build_evidence_store(
    claim: NormalizedClaim,
    *,
    estimate: RepairEstimateData | None = None,
    strict_attachments: bool = False,
    include_images: bool = True,
    image_analyzer: ImageAnalyzer = analyze_svg_image,
) -> EvidenceStore:
    """Build an ingestion-stage EvidenceStore.

    The fraud assessment is a neutral baseline (score 0.0, no signals): fraud
    analysis is a later milestone, and missing evidence is never an accusation.
    """
    issues: list[str] = []
    evidences = build_claim_evidences(claim)

    if strict_attachments and claim.missing_attachments:
        raise IngestionError(
            "invalid_input",
            f"Referenced attachments not found: {[a.original_path for a in claim.missing_attachments]}",
            source_ref=claim.claim_id,
        )

    if estimate is None:
        estimate_attachments = claim.repair_estimate_attachments
        if estimate_attachments:
            att = estimate_attachments[0]
            if not att.exists:
                raise IngestionError(
                    "invalid_input",
                    f"Referenced repair estimate not found: {att.original_path}",
                    source_ref=claim.claim_id,
                )
            estimate = parse_repair_estimate(att.resolved_path, source_ref=att.filename)
        else:
            issues.append("No repair estimate attachment provided.")

    if estimate is not None:
        evidences.extend(build_estimate_evidences(estimate))

    if include_images:
        used_ids = {e.evidence_id for e in evidences}
        for att in claim.image_attachments:
            if not att.exists:
                continue
            analysis = image_analyzer(att.resolved_path, source_ref=att.filename)
            base_id = f"ev-image-{_slugify(Path(att.filename).stem)}"
            evidence_id, n = base_id, 1
            while evidence_id in used_ids:
                n += 1
                evidence_id = f"{base_id}-{n}"
            used_ids.add(evidence_id)
            evidences.append(build_image_evidence(analysis, evidence_id=evidence_id))
            if analysis.damage_detected is None:
                issues.append(f"Analyse visuelle ambigue pour l'image : {att.filename}")

    for att in claim.missing_attachments:
        if att.attachment_type != "pdf":
            issues.append(f"Missing referenced attachment: {att.original_path}")

    return EvidenceStore(
        claim_id=claim.claim_id,
        domain=claim.domain,
        evidences=evidences,
        fraud=FraudAssessment(score=0.0, signals=[]),
        consistency=ConsistencyReport(
            status="ambiguous" if issues else "consistent",
            issues=issues,
        ),
    )
