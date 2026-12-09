"""Load the sample claim manifest and all files referenced by it."""

import json
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = REPOSITORY_ROOT / "data" / "sample-claim" / "claim.json"


def load_claim_inputs(
    manifest_path: Path,
) -> tuple[dict, list[tuple[dict, Path, bytes]]]:
    """Read a claim manifest and its referenced attachments.

    Rejects invalid JSON or manifest structure, missing required claim fields,
    malformed attachment entries, paths outside the manifest directory, and
    files that cannot be read. Attachment bytes are returned unchanged; their
    content is not interpreted or checked against the declared type.
    """
    manifest_path = manifest_path.resolve()
    claim_directory = manifest_path.parent

    with manifest_path.open(encoding="utf-8") as manifest_file:
        claim = json.load(manifest_file)

    if not isinstance(claim, dict):
        raise ValueError("Claim manifest must contain a JSON object.")

    claim_id = claim.get("claim_id")
    attachments = claim.get("attachments")
    if not isinstance(claim_id, str) or not claim_id:
        raise ValueError("Claim manifest must contain a non-empty claim_id.")
    if not isinstance(attachments, list):
        raise ValueError("Claim manifest must contain an attachments list.")

    loaded_attachments = []
    for index, attachment in enumerate(attachments):
        if not isinstance(attachment, dict):
            raise ValueError(f"Attachment {index} must be a JSON object.")

        attachment_type = attachment.get("type")
        relative_path = attachment.get("path")
        if not isinstance(attachment_type, str) or not isinstance(relative_path, str):
            raise ValueError(
                f"Attachment {index} must have string type and path fields."
            )

        attachment_path = (claim_directory / relative_path).resolve()
        try:
            attachment_path.relative_to(claim_directory)
        except ValueError as error:
            raise ValueError(
                f"Attachment path escapes the claim directory: {relative_path}"
            ) from error

        content = attachment_path.read_bytes()
        loaded_attachments.append((attachment, attachment_path, content))

    return claim, loaded_attachments


def main() -> int:
    try:
        claim, attachments = load_claim_inputs(DEFAULT_MANIFEST)
    except (OSError, json.JSONDecodeError, ValueError) as error:
        print(f"Input loading failed: {error}", file=sys.stderr)
        return 1

    print(
        f"Claim manifest read successfully: {DEFAULT_MANIFEST.relative_to(REPOSITORY_ROOT)}"
    )
    print(f"Claim ID: {claim['claim_id']}")
    print("Attachments read successfully:")
    for attachment, path, content in attachments:
        print(f"  - {attachment['type']}: {path.name} ({len(content)} bytes)")
    print(f"All inputs read successfully ({len(attachments)} attachments).")
    return 0


if __name__ == "__main__":
    main()
