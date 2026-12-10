"""Claim intake: normalise, validate, check attachments and evidence gaps, return an IntakeResult.

Flow: raw claim -> ``Claim`` (normalised by the Task 01 model, strict amounts)
-> field checks -> policy lookup -> attachment checks -> required evidence -> status.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from vericlaim.config import DATA_DIR
from vericlaim.intake.attachments import check_attachment
from vericlaim.intake.loader import ClaimFileError, display_path, load_claim_file
from vericlaim.models.claim import Claim, Policy
from vericlaim.models.intake import (
    AttachmentCheck,
    AttachmentKind,
    AttachmentStatus,
    IntakeIssue,
    IntakeResult,
    IntakeStatus,
    IssueCode,
    RequiredItem,
)

# PDF section 8-A step 5 (clause C-03): a collision claim needs a description,
# at least one damage photo and a repair estimate. No rule is documented for
# other incident types, so they only need a description.
REQUIRED_EVIDENCE: dict[str, tuple[RequiredItem, ...]] = {
    "collision": (RequiredItem.DESCRIPTION, RequiredItem.DAMAGE_PHOTO, RequiredItem.REPAIR_ESTIMATE),
}
BASE_REQUIREMENTS: tuple[RequiredItem, ...] = (RequiredItem.DESCRIPTION,)
# When the claim does not state its type, apply the strictest documented rule set.
UNTYPED_REQUIREMENTS = REQUIRED_EVIDENCE["collision"]

# Which attachment kind satisfies which required item. Intake does not read
# documents, so any usable document counts as the repair estimate; the document
# agent confirms it later.
SATISFIED_BY: dict[RequiredItem, AttachmentKind] = {
    RequiredItem.DAMAGE_PHOTO: AttachmentKind.IMAGE,
    RequiredItem.REPAIR_ESTIMATE: AttachmentKind.DOCUMENT,
}

_ATTACHMENT_ISSUES: dict[AttachmentStatus, tuple[IssueCode, IntakeStatus]] = {
    AttachmentStatus.UNSAFE_PATH: (IssueCode.UNSAFE_PATH, IntakeStatus.INVALID_INPUT),
    AttachmentStatus.UNSUPPORTED_TYPE: (IssueCode.UNSUPPORTED_TYPE, IntakeStatus.INVALID_INPUT),
    AttachmentStatus.EMPTY: (IssueCode.ATTACHMENT_EMPTY, IntakeStatus.LOW_QUALITY),
    AttachmentStatus.UNREADABLE: (IssueCode.ATTACHMENT_UNREADABLE, IntakeStatus.LOW_QUALITY),
    AttachmentStatus.CONTENT_MISMATCH: (IssueCode.CONTENT_MISMATCH, IntakeStatus.LOW_QUALITY),
    AttachmentStatus.MISSING: (IssueCode.ATTACHMENT_MISSING, IntakeStatus.VALID_WITH_GAPS),
}
_SEVERITY = [IntakeStatus.VALID, IntakeStatus.VALID_WITH_GAPS, IntakeStatus.LOW_QUALITY, IntakeStatus.INVALID_INPUT]


def _invalid(raw: Any, claim_id: str | None, source_ref: str, errors: list[IntakeIssue], **extra: Any) -> IntakeResult:
    return IntakeResult(claim_id=claim_id, source_ref=source_ref, status=IntakeStatus.INVALID_INPUT,
                        errors=errors, raw=raw, **extra)


def _normalise(raw: dict[str, Any]) -> tuple[Claim | None, list[IntakeIssue]]:
    """Normalise with the Task 01 model (which rejects "1850" or true as an amount)."""
    try:
        return Claim.model_validate(raw), []
    except ValidationError as exc:
        return None, [
            IntakeIssue(code=IssueCode.INVALID_FIELD, message=err["msg"],
                        location=".".join(map(str, err["loc"])) or None)
            for err in exc.errors()
        ]


def _field_errors(claim: Claim) -> list[IntakeIssue]:
    errors = []
    for location, value in (("claim_id", claim.claim_id), ("policy_id", claim.policy_id)):
        if not value.strip():
            errors.append(IntakeIssue(code=IssueCode.INVALID_FIELD, message="must not be blank", location=location))
    if claim.domain != "auto":
        errors.append(IntakeIssue(code=IssueCode.INVALID_FIELD, location="domain",
                                  message=f"unsupported domain '{claim.domain}' (only 'auto')"))
    return errors


def _resolve_policy(claim: Claim, policies: Mapping[str, Policy]) -> tuple[Policy | None, list[IntakeIssue], list[IntakeIssue]]:
    """Return (registry policy, errors, warnings)."""
    policy = policies.get(claim.policy_id)
    if policy is None:
        if claim.policy is None:
            return None, [IntakeIssue(code=IssueCode.UNKNOWN_POLICY, location="policy_id",
                                      message=f"policy {claim.policy_id} not found")], []
        return None, [], [IntakeIssue(code=IssueCode.POLICY_NOT_IN_REGISTRY, location="policy",
                                      message=f"policy {claim.policy_id} is not in the registry; only the claim's "
                                              "embedded policy block is available (no effective dates)")]
    warnings = []
    embedded = claim.policy
    if embedded and embedded.deductible_eur is not None and embedded.deductible_eur != policy.deductible_eur:
        warnings.append(IntakeIssue(code=IssueCode.POLICY_MISMATCH, location="policy.deductible_eur",
                                    message=f"claim states deductible {embedded.deductible_eur:g} EUR, "
                                            f"registry says {policy.deductible_eur:g} EUR"))
    return policy, [], warnings


def _requirements(claim: Claim) -> tuple[tuple[RequiredItem, ...], list[IntakeIssue]]:
    incident_type = claim.incident.type
    if incident_type is None:
        return UNTYPED_REQUIREMENTS, [IntakeIssue(
            code=IssueCode.INCIDENT_TYPE_MISSING, location="incident.type",
            message="incident type not stated; collision evidence requirements applied")]
    if incident_type in REQUIRED_EVIDENCE:
        return REQUIRED_EVIDENCE[incident_type], []
    return BASE_REQUIREMENTS, [IntakeIssue(
        code=IssueCode.NO_EVIDENCE_RULES, location="incident.type",
        message=f"no documented evidence requirements for '{incident_type}'; only a description is required")]


def required_items(claim: Claim) -> tuple[RequiredItem, ...]:
    """The items this claim must provide, by incident type (the rule intake applies)."""
    return _requirements(claim)[0]


def _missing_items(claim: Claim, required: tuple[RequiredItem, ...], checks: list[AttachmentCheck]) -> list[RequiredItem]:
    usable_kinds = {c.kind for c in checks if c.usable}
    missing = []
    for item in required:
        present = bool(claim.incident.description.strip()) if item == RequiredItem.DESCRIPTION \
            else SATISFIED_BY[item] in usable_kinds
        if not present:
            missing.append(item)
    return missing


def intake_claim(
    raw: Any,
    *,
    policies: Mapping[str, Policy],
    base_dir: str | Path,
    allowed_root: str | Path = DATA_DIR,
    source_ref: str = "<memory>",
) -> IntakeResult:
    """Run intake on one raw claim (either repo layout). Never raises for bad claim data.

    ``base_dir`` is the directory relative attachment paths are resolved against
    (normally the claim file's directory); attachments must stay inside ``allowed_root``.
    """
    if not isinstance(raw, dict):
        return _invalid(raw, None, source_ref, [IntakeIssue(
            code=IssueCode.INVALID_STRUCTURE, message=f"a claim must be a JSON object, not {type(raw).__name__}")])
    raw_id = raw.get("claim_id") if isinstance(raw.get("claim_id"), str) else None

    claim, errors = _normalise(raw)
    if claim is None:
        return _invalid(raw, raw_id, source_ref, errors)
    errors = _field_errors(claim)
    policy, policy_errors, warnings = _resolve_policy(claim, policies)
    errors += policy_errors

    base_dir, allowed_root = Path(base_dir), Path(allowed_root)
    checks = [check_attachment(a, base_dir=base_dir, allowed_root=allowed_root) for a in claim.attachments]
    status = IntakeStatus.VALID
    for check in checks:
        if check.usable:
            continue
        code, attachment_status = _ATTACHMENT_ISSUES[check.status]
        issue = IntakeIssue(code=code, message=check.message or check.status.value, location=check.path)
        (errors if attachment_status == IntakeStatus.INVALID_INPUT else warnings).append(issue)
        status = max(status, attachment_status, key=_SEVERITY.index)

    required, requirement_warnings = _requirements(claim)
    warnings += requirement_warnings
    missing = _missing_items(claim, required, checks)
    if missing:
        warnings.append(IntakeIssue(code=IssueCode.MISSING_EVIDENCE,
                                    message="missing required evidence: " + ", ".join(missing)))
        status = max(status, IntakeStatus.VALID_WITH_GAPS, key=_SEVERITY.index)

    extra = dict(claim=claim, policy=policy, attachments=checks, missing=missing, warnings=warnings)
    if errors:
        return _invalid(raw, claim.claim_id, source_ref, errors, **extra)
    return IntakeResult(claim_id=claim.claim_id, source_ref=source_ref, status=status, raw=raw, **extra)


def intake_file(
    path: str | Path,
    *,
    policies: Mapping[str, Policy],
    allowed_root: str | Path = DATA_DIR,
) -> list[IntakeResult]:
    """Run intake on every claim in a file. A malformed file yields one invalid_input result."""
    try:
        raw_claims = load_claim_file(path)
    except ClaimFileError as exc:
        return [IntakeResult(claim_id=None, source_ref=display_path(Path(path)), status=IntakeStatus.INVALID_INPUT,
                             errors=[IntakeIssue(code=IssueCode.MALFORMED_FILE, message=str(exc))])]
    return [
        intake_claim(rc.data, policies=policies, base_dir=rc.base_dir, allowed_root=allowed_root,
                     source_ref=rc.source_ref)
        for rc in raw_claims
    ]
