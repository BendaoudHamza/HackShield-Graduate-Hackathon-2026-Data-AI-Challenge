"""Helpers shared by end-to-end agent tests."""

import json
from pathlib import Path

from vericlaim.agents.documents import process_estimate
from vericlaim.agents.form_agent import process_form
from vericlaim.agents.image_agent_svg import process_vector_image
from vericlaim.contracts.claim import AttachmentKind, ClaimFolder
from vericlaim.contracts.evidence import EvidenceStore
from vericlaim.ingest.loader import parse_claim_form, resolve_attachment
from vericlaim.ingest.policy import PolicyBook


def build_store(folder: ClaimFolder) -> EvidenceStore:
    """Run every specialist on a claim folder and assemble the evidence store."""
    taken: set[str] = set()
    evidences = list(process_form(folder, taken).evidence)
    for attachment in folder.attachments:
        if attachment.kind is AttachmentKind.IMAGE:
            evidences.extend(process_vector_image(attachment, taken).evidence)
        elif attachment.kind in (AttachmentKind.DOCUMENT, AttachmentKind.PDF):
            evidences.extend(process_estimate(attachment, taken).evidence)
    return EvidenceStore(claim_id=folder.form.claim_id, evidences=evidences)


def synthetic_folder(synthetic_dir: Path, claim_id: str) -> ClaimFolder:
    """Load one case from the synthetic dataset (claims.json is an array, not a folder)."""
    payload = json.loads(
        (synthetic_dir / "claims.json").read_text(encoding="utf-8")
    )
    claim = next(item for item in payload if item["claim_id"] == claim_id)
    form = parse_claim_form(claim)
    book = PolicyBook.from_json(synthetic_dir / "policies.json")
    attachments = [
        resolve_attachment(synthetic_dir, ref.path, ref.type)
        for ref in form.attachments
    ]
    return ClaimFolder(
        root=synthetic_dir,
        form=form,
        attachments=attachments,
        policy=book.get(form.effective_policy_id),
    )


def synthetic_store(synthetic_dir: Path, claim_id: str) -> EvidenceStore:
    """Evidence store for one synthetic case."""
    return build_store(synthetic_folder(synthetic_dir, claim_id))
