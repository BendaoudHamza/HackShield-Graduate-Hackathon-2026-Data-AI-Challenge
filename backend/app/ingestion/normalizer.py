from copy import deepcopy
from pathlib import PurePath
from typing import Any


class ClaimNormalizationError(ValueError):
    """Raised when raw claim structures cannot be mapped safely."""


_ATTACHMENT_TYPE_BY_EXTENSION = {
    ".svg": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".png": "image",
    ".txt": "pdf",
    ".pdf": "pdf",
}


def normalize_claim(raw_claim: dict[str, Any]) -> dict[str, Any]:
    """Return a canonical-shape copy of a supported raw claim dictionary.

    The transformation is structural only. Validation remains the responsibility
    of the Claim DTO, and unmodeled raw fields are retained in this dictionary.
    """
    if not isinstance(raw_claim, dict):
        raise ClaimNormalizationError("raw_claim must be a dictionary")

    normalized = deepcopy(raw_claim)
    incident = normalized.get("incident")
    if "incident" in normalized and not isinstance(incident, dict):
        raise ClaimNormalizationError("incident must be an object")

    policy = normalized.get("policy")
    if "policy" in normalized and policy is not None and not isinstance(policy, dict):
        raise ClaimNormalizationError("policy must be an object or null")
    nested_policy_id_present = isinstance(policy, dict) and "policy_id" in policy
    root_policy_id_present = "policy_id" in normalized
    if root_policy_id_present and nested_policy_id_present:
        if normalized["policy_id"] != policy["policy_id"]:
            raise ClaimNormalizationError(
                "Conflicting policy identifiers in 'policy_id' and 'policy.policy_id'"
            )
    elif nested_policy_id_present:
        normalized["policy_id"] = policy["policy_id"]

    nested_amount_present = isinstance(incident, dict) and "estimated_amount_eur" in incident
    root_amount_present = "estimated_amount_eur" in normalized
    if root_amount_present and nested_amount_present:
        if normalized["estimated_amount_eur"] != incident["estimated_amount_eur"]:
            raise ClaimNormalizationError(
                "Conflicting estimated amounts in 'estimated_amount_eur' and "
                "'incident.estimated_amount_eur'"
            )
    elif nested_amount_present:
        normalized["estimated_amount_eur"] = incident["estimated_amount_eur"]

    if "attachments" in normalized:
        attachments = normalized["attachments"]
        if not isinstance(attachments, list):
            raise ClaimNormalizationError("attachments must be a list")
        normalized["attachments"] = [
            _normalize_attachment(attachment, index)
            for index, attachment in enumerate(attachments)
        ]

    return normalized


def _normalize_attachment(attachment: Any, index: int) -> dict[str, Any]:
    if isinstance(attachment, str):
        extension = PurePath(attachment).suffix.lower()
        attachment_type = _ATTACHMENT_TYPE_BY_EXTENSION.get(extension)
        if attachment_type is None:
            raise ClaimNormalizationError(
                f"attachments[{index}].path has an unknown extension: {attachment!r}"
            )
        return {"type": attachment_type, "path": attachment}

    if not isinstance(attachment, dict):
        raise ClaimNormalizationError(
            f"attachments[{index}] must be a path string or an attachment object"
        )
    if "type" not in attachment or "path" not in attachment:
        raise ClaimNormalizationError(
            f"attachments[{index}] must contain both 'type' and 'path'"
        )
    if not isinstance(attachment["type"], str):
        raise ClaimNormalizationError(f"attachments[{index}].type must be a string")
    if not isinstance(attachment["path"], str):
        raise ClaimNormalizationError(f"attachments[{index}].path must be a string")
    return attachment
