"""Deterministic Intake & Form/Policy Validation Agent."""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
from typing import Any

from vericlaim.config import get_settings
from vericlaim.models.schemas import (
    AttachmentSpec,
    ErrorCode,
    EvidenceItem,
    NormalizedClaimInput,
    PolicySpec,
)

COVERAGE_SYNONYMS: dict[str, str] = {
    "dommages collision": "collision_damage",
    "dommages-collision": "collision_damage",
    "collision": "collision_damage",
    "collision_damage": "collision_damage",
    "vol": "theft",
    "theft": "theft",
    "bris de glace": "glass",
    "glass": "glass",
    "responsabilite civile": "third_party_liability",
    "third_party_liability": "third_party_liability",
}


def infer_zone_from_text(text: str) -> str:
    lower = text.lower()
    if any(k in lower for k in ("gauche", "left")):
        return "left_side"
    if any(k in lower for k in ("droite", "droit", "right")):
        return "right_side"
    if any(k in lower for k in ("pare-brise", "windshield", "vitre", "glass", "kinh")):
        return "glass"
    if any(k in lower for k in ("phare", "headlight", "taillight", "feu")):
        return "lights"
    if any(k in lower for k in ("avant", "front", "bumper", "capot", "hood")):
        return "front"
    if any(k in lower for k in ("arriere", "arrière", "rear", "trunk", "coffre")):
        return "rear"
    if any(k in lower for k in ("engine", "moteur", "mechanical", "mecanique", "transmission")):
        return "mechanical"
    return "unspecified"


def classify_attachment_type(path_str: str, explicit_type: str | None = None) -> str:
    if explicit_type in {"image", "pdf", "audio"}:
        return explicit_type
    ext = Path(path_str).suffix.lower()
    if ext in {".jpg", ".jpeg", ".png", ".webp", ".svg"}:
        return "image"
    if ext in {".pdf", ".txt"}:
        return "pdf"
    if ext in {".wav", ".mp3", ".m4a", ".ogg"}:
        return "audio"
    return "unknown"


def load_policies_index(policies_path: Path | None = None) -> dict[str, dict[str, Any]]:
    target = policies_path or get_settings().default_policies_path
    if not target.exists():
        return {}
    raw = json.loads(target.read_text(encoding="utf-8"))
    return {entry["policy_id"]: entry for entry in raw if "policy_id" in entry}


def normalize_claim_payload(
    raw_claim: dict[str, Any],
    base_dir: Path,
    policies_index: dict[str, dict[str, Any]] | None = None,
) -> tuple[NormalizedClaimInput, list[ErrorCode], list[str]]:
    """Normalize either sample-claim format or synthetic-dataset format into NormalizedClaimInput."""
    errors: list[ErrorCode] = []
    notes: list[str] = []

    claim_id = str(raw_claim.get("claim_id") or "").strip()
    if not claim_id:
        claim_id = "CLM-UNKNOWN"
        errors.append(ErrorCode.INVALID_INPUT)
        notes.append("Missing required claim_id in input dossier.")

    domain = str(raw_claim.get("domain") or "auto").strip().lower()
    if domain != "auto":
        errors.append(ErrorCode.INVALID_INPUT)
        notes.append(f"Unsupported insurance domain '{domain}' (only 'auto' is supported).")

    inc = raw_claim.get("incident") or {}
    if not isinstance(inc, dict):
        inc = {}
        errors.append(ErrorCode.INVALID_INPUT)
        notes.append("Malformed incident block in claim form.")

    incident_date = inc.get("date")
    if not incident_date:
        errors.append(ErrorCode.INVALID_INPUT)
        notes.append("Missing incident date in claim form.")

    incident_desc = str(inc.get("description") or "")
    incident_type = str(inc.get("type") or "").strip().lower()
    if not incident_type:
        if any(k in incident_desc.lower() for k in ("engine", "mechanical", "panne moteur")):
            incident_type = "mechanical_failure"
        else:
            incident_type = "collision"

    est_amount = raw_claim.get("estimated_amount_eur")
    if est_amount is None:
        est_amount = inc.get("estimated_amount_eur", 0.0)
    try:
        estimated_amount_eur = float(est_amount or 0.0)
    except (TypeError, ValueError):
        estimated_amount_eur = 0.0
        errors.append(ErrorCode.INVALID_INPUT)
        notes.append("Invalid non-numeric estimated_amount_eur.")

    # Resolve policy either inline or via policies.json lookup
    policies_map = policies_index if policies_index is not None else load_policies_index()
    inline_policy = raw_claim.get("policy") if isinstance(raw_claim.get("policy"), dict) else {}
    policy_id = str(raw_claim.get("policy_id") or inline_policy.get("policy_id") or "POL-UNKNOWN")
    looked_up = policies_map.get(policy_id, {})

    raw_cov = inline_policy.get("coverage") or looked_up.get("coverage") or []
    if isinstance(raw_cov, str):
        raw_cov_list = [raw_cov]
    else:
        raw_cov_list = [str(c) for c in raw_cov]
    normalized_cov: list[str] = []
    for c in raw_cov_list:
        mapped = COVERAGE_SYNONYMS.get(c.strip().lower(), c.strip().lower())
        if mapped not in normalized_cov:
            normalized_cov.append(mapped)

    deductible = inline_policy.get("deductible_eur")
    if deductible is None:
        deductible = looked_up.get("deductible_eur", 0.0)

    policy_spec = PolicySpec(
        policy_id=policy_id,
        product=str(looked_up.get("product") or inline_policy.get("product") or "auto-standard"),
        effective_from=looked_up.get("effective_from") or inline_policy.get("effective_from"),
        effective_to=looked_up.get("effective_to") or inline_policy.get("effective_to"),
        coverage=normalized_cov,
        deductible_eur=float(deductible or 0.0),
    )

    attachments: list[AttachmentSpec] = []
    for item in raw_claim.get("attachments") or []:
        if isinstance(item, str):
            p_str = item
            explicit_t = None
        elif isinstance(item, dict):
            p_str = str(item.get("path") or "")
            explicit_t = item.get("type")
        else:
            continue
        att_type = classify_attachment_type(p_str, explicit_t)
        if att_type == "unknown":
            errors.append(ErrorCode.INVALID_INPUT)
            notes.append(f"Unsupported attachment file extension: {p_str}")
        cand = Path(p_str)
        if not cand.is_absolute():
            cand = (base_dir / cand).resolve()
        attachments.append(
            AttachmentSpec(
                type=att_type,  # type: ignore[arg-type]
                path=p_str,
                resolved_path=str(cand),
            )
        )

    norm = NormalizedClaimInput(
        claim_id=claim_id,
        domain="auto",
        declared_at=raw_claim.get("declared_at"),
        incident_date=str(incident_date) if incident_date else None,
        incident_type=incident_type,
        incident_location=inc.get("location"),
        incident_description=incident_desc,
        estimated_amount_eur=estimated_amount_eur,
        reported_by=str(raw_claim.get("reported_by") or "policyholder"),
        policy=policy_spec,
        attachments=attachments,
    )
    return norm, errors, notes


def extract_form_evidences(
    claim: NormalizedClaimInput,
) -> tuple[list[EvidenceItem], list[ErrorCode], list[str]]:
    """Produce structured form & policy evidences from NormalizedClaimInput."""
    evidences: list[EvidenceItem] = []
    errors: list[ErrorCode] = []
    notes: list[str] = []

    if claim.incident_date:
        parsed_ok = True
        try:
            inc_dt = date.fromisoformat(claim.incident_date[:10])
        except ValueError:
            parsed_ok = False
            inc_dt = None
            errors.append(ErrorCode.INVALID_INPUT)
            notes.append(f"Unparseable incident date '{claim.incident_date}'.")

        evidences.append(
            EvidenceItem(
                evidence_id="ev-form-incident-date",
                source_type="form",
                source_ref="claim#/incident/date",
                claim=f"Declared incident date is {claim.incident_date}.",
                confidence=1.0 if parsed_ok else 0.3,
                attributes={"incident_date": claim.incident_date, "valid_iso_date": parsed_ok},
            )
        )
    else:
        inc_dt = None

    declared_zone = infer_zone_from_text(claim.incident_description)
    evidences.append(
        EvidenceItem(
            evidence_id="ev-form-incident-details",
            source_type="form",
            source_ref="claim#/incident",
            claim=(
                f"Declared incident type is '{claim.incident_type}' "
                f"with estimated claim amount {claim.estimated_amount_eur:.2f} EUR: "
                f"{claim.incident_description}"
            ),
            confidence=1.0,
            attributes={
                "incident_type": claim.incident_type,
                "declared_zone": declared_zone,
                "estimated_amount_eur": claim.estimated_amount_eur,
                "description": claim.incident_description,
                "reported_by": claim.reported_by,
            },
        )
    )

    within_dates = True
    days_since_inception: int | None = None
    if inc_dt and claim.policy.effective_from:
        try:
            eff_from = date.fromisoformat(claim.policy.effective_from[:10])
            days_since_inception = (inc_dt - eff_from).days
            if inc_dt < eff_from:
                within_dates = False
        except ValueError:
            pass
    if inc_dt and claim.policy.effective_to:
        try:
            eff_to = date.fromisoformat(claim.policy.effective_to[:10])
            if inc_dt > eff_to:
                within_dates = False
        except ValueError:
            pass

    cov_str = ", ".join(claim.policy.coverage) if claim.policy.coverage else "none"
    evidences.append(
        EvidenceItem(
            evidence_id="ev-form-policy-coverage",
            source_type="form",
            source_ref=f"policy#{claim.policy.policy_id}",
            claim=(
                f"Policy {claim.policy.policy_id} ({claim.policy.product}) has active coverages "
                f"[{cov_str}], deductible {claim.policy.deductible_eur:.2f} EUR, "
                f"and incident within effective dates={within_dates}."
            ),
            confidence=1.0,
            attributes={
                "policy_id": claim.policy.policy_id,
                "product": claim.policy.product,
                "coverage": claim.policy.coverage,
                "deductible_eur": claim.policy.deductible_eur,
                "effective_from": claim.policy.effective_from,
                "effective_to": claim.policy.effective_to,
                "within_effective_dates": within_dates,
                "days_since_inception": days_since_inception,
            },
        )
    )

    # Check attachment inventory (missing files or absent modalities)
    has_image = False
    has_estimate_doc = False
    missing_files: list[str] = []
    for att in claim.attachments:
        resolved = Path(att.resolved_path) if att.resolved_path else Path(att.path)
        if not resolved.exists():
            missing_files.append(Path(att.path).name)
            errors.append(ErrorCode.INVALID_INPUT)
            notes.append(f"Referenced attachment file is missing: {att.path}")
        else:
            if att.type == "image":
                has_image = True
            elif att.type == "pdf":
                has_estimate_doc = True

    evidences.append(
        EvidenceItem(
            evidence_id="ev-form-attachments-inventory",
            source_type="form",
            source_ref="claim#/attachments",
            claim=(
                f"Dossier attachment check: has_damage_image={has_image}, "
                f"has_repair_document={has_estimate_doc}, missing_files={missing_files}."
            ),
            confidence=1.0,
            attributes={
                "has_damage_image": has_image,
                "has_repair_document": has_estimate_doc,
                "missing_files": missing_files,
                "attachment_count": len(claim.attachments),
            },
        )
    )

    return evidences, errors, notes
