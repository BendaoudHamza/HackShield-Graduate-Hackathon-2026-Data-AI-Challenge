"""Normalize sample-claim, synthetic-dataset, and uploaded claim payloads into ClaimBundle."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from vericlaim.config import Settings, get_settings
from vericlaim.schemas.claim_input import (
    AttachmentRef,
    ClaimBundle,
    IncidentInfo,
    PolicyInfo,
)

SUPPORTED_EXTENSIONS = {
    ".svg",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".txt",
    ".pdf",
    ".wav",
    ".mp3",
    ".m4a",
    ".ogg",
    ".flac",
    ".webm",
}


class InvalidClaimInputError(ValueError):
    """Raised when an incoming claim fails structural or domain validation."""

    def __init__(self, message: str, *, claim_id: str = "UNKNOWN") -> None:
        super().__init__(message)
        self.claim_id = claim_id


def _normalize_coverage_list(raw_coverage: str | list[str] | None) -> list[str]:
    """Normalize French/English coverage labels to canonical codes."""
    if raw_coverage is None:
        return []
    items = [raw_coverage] if isinstance(raw_coverage, str) else list(raw_coverage)
    normalized: list[str] = []
    for item in items:
        low = item.strip().lower()
        if "collision" in low:
            normalized.append("collision_damage")
        elif "theft" in low or "vol" in low:
            normalized.append("theft")
        elif "glass" in low or "bris" in low:
            normalized.append("glass")
        elif "liability" in low or "tiers" in low:
            normalized.append("third_party_liability")
        else:
            normalized.append(low.replace(" ", "_"))
    return normalized


def _infer_declared_type(path_str: str) -> str:
    suffix = Path(path_str).suffix.lower()
    if suffix in {".svg", ".png", ".jpg", ".jpeg", ".webp"}:
        return "image"
    if suffix in {".pdf", ".txt"}:
        return "pdf"
    if suffix in {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".webm"}:
        return "audio"
    return "unknown"


def _resolve_attachments(
    raw_attachments: list[Any],
    base_dir: Path,
) -> list[AttachmentRef]:
    refs: list[AttachmentRef] = []
    for item in raw_attachments:
        if isinstance(item, str):
            resolved = (base_dir / item).resolve()
            refs.append(
                AttachmentRef(
                    declared_type=_infer_declared_type(item),
                    path=resolved,
                    label=item,
                )
            )
        elif isinstance(item, dict):
            raw_path = str(item.get("path", "")).strip()
            if not raw_path:
                continue
            declared = str(item.get("type") or _infer_declared_type(raw_path))
            resolved = (base_dir / raw_path).resolve()
            refs.append(AttachmentRef(declared_type=declared, path=resolved, label=raw_path))
    return refs


def validate_claim_domain(bundle: ClaimBundle) -> None:
    """Validate domain == 'auto' and check for unsupported attachment extensions."""
    if bundle.domain.strip().lower() != "auto":
        raise InvalidClaimInputError(
            f"Unsupported claim domain '{bundle.domain}'. Only 'auto' claims are supported.",
            claim_id=bundle.claim_id,
        )
    if not bundle.incident.date.strip():
        raise InvalidClaimInputError(
            "Missing mandatory incident.date.",
            claim_id=bundle.claim_id,
        )
    if bundle.policy is None:
        raise InvalidClaimInputError(
            "Missing policy information for claim.",
            claim_id=bundle.claim_id,
        )
    for att in bundle.attachments:
        suffix = att.path.suffix.lower()
        if suffix and suffix not in SUPPORTED_EXTENSIONS:
            raise InvalidClaimInputError(
                f"Unsupported attachment extension '{suffix}' for '{att.label or att.path.name}'.",
                claim_id=bundle.claim_id,
            )


def normalize_claim_payload(
    raw_claim: dict[str, Any],
    *,
    base_dir: Path,
    policies_by_id: dict[str, dict[str, Any]] | None = None,
    contract_path: Path | None = None,
) -> ClaimBundle:
    """Normalize either sample-claim or synthetic-dataset claim schema into ClaimBundle."""
    claim_id = str(raw_claim.get("claim_id", "")).strip()
    if not claim_id:
        raise InvalidClaimInputError("Missing mandatory 'claim_id'.", claim_id="UNKNOWN")

    domain = str(raw_claim.get("domain", "auto")).strip().lower()
    raw_incident = raw_claim.get("incident")
    if not isinstance(raw_incident, dict):
        raise InvalidClaimInputError("Missing or malformed 'incident' object.", claim_id=claim_id)

    estimated_amount = raw_claim.get(
        "estimated_amount_eur",
        raw_incident.get("estimated_amount_eur"),
    )
    if estimated_amount is None:
        raise InvalidClaimInputError(
            "Missing 'estimated_amount_eur' in claim payload.",
            claim_id=claim_id,
        )

    incident = IncidentInfo(
        date=str(raw_incident.get("date", "")).strip(),
        incident_type=str(raw_incident.get("type", "collision")).strip(),
        location=raw_incident.get("location"),
        description=str(raw_incident.get("description", "")).strip(),
    )

    policy_info: PolicyInfo | None = None
    inline_policy = raw_claim.get("policy")
    if isinstance(inline_policy, dict):
        policy_info = PolicyInfo(
            policy_id=str(inline_policy.get("policy_id", "POL-UNKNOWN")),
            product=str(inline_policy.get("product", "auto")),
            effective_from=inline_policy.get("effective_from"),
            effective_to=inline_policy.get("effective_to"),
            coverage=_normalize_coverage_list(inline_policy.get("coverage")),
            deductible_eur=float(inline_policy.get("deductible_eur", 0.0)),
        )
    elif raw_claim.get("policy_id") and policies_by_id:
        pol_id = str(raw_claim["policy_id"])
        raw_pol = policies_by_id.get(pol_id)
        if raw_pol:
            policy_info = PolicyInfo(
                policy_id=str(raw_pol.get("policy_id", pol_id)),
                product=str(raw_pol.get("product", "auto")),
                effective_from=raw_pol.get("effective_from"),
                effective_to=raw_pol.get("effective_to"),
                coverage=_normalize_coverage_list(raw_pol.get("coverage")),
                deductible_eur=float(raw_pol.get("deductible_eur", 0.0)),
            )

    attachments = _resolve_attachments(list(raw_claim.get("attachments", [])), base_dir=base_dir)
    settings = get_settings()

    bundle = ClaimBundle(
        claim_id=claim_id,
        domain=domain,
        declared_at=raw_claim.get("declared_at"),
        reported_by=str(raw_claim.get("reported_by", "policyholder")),
        estimated_amount_eur=float(estimated_amount),
        incident=incident,
        policy=policy_info,
        attachments=attachments,
        contract_path=contract_path or settings.default_contract_path,
        source_dir=base_dir,
    )
    validate_claim_domain(bundle)
    return bundle


def load_claim_file(claim_path: Path, settings: Settings | None = None) -> ClaimBundle:
    """Load a standalone claim JSON file (e.g., data/sample-claim/claim.json)."""
    cfg = settings or get_settings()
    with claim_path.open("r", encoding="utf-8") as handle:
        raw_claim = json.load(handle)

    policies_by_id: dict[str, dict[str, Any]] = {}
    policies_path = cfg.synthetic_dir / "policies.json"
    if policies_path.exists():
        with policies_path.open("r", encoding="utf-8") as ph:
            policies_by_id = {p["policy_id"]: p for p in json.load(ph)}

    return normalize_claim_payload(
        raw_claim,
        base_dir=claim_path.parent,
        policies_by_id=policies_by_id,
        contract_path=cfg.default_contract_path,
    )


def load_synthetic_dataset(dataset_dir: Path | None = None) -> list[ClaimBundle]:
    """Load all claims from data/synthetic-dataset/ joined with policies.json."""
    cfg = get_settings()
    target_dir = dataset_dir or cfg.synthetic_dir
    with (target_dir / "claims.json").open("r", encoding="utf-8") as ch:
        raw_claims = json.load(ch)
    with (target_dir / "policies.json").open("r", encoding="utf-8") as ph:
        policies_by_id = {p["policy_id"]: p for p in json.load(ph)}

    contract_path = target_dir / "contracts" / "auto-policy-synthetic.md"
    return [
        normalize_claim_payload(
            claim,
            base_dir=target_dir,
            policies_by_id=policies_by_id,
            contract_path=contract_path,
        )
        for claim in raw_claims
    ]
