"""End-to-end agent chain on the demonstration claim."""

import json

import jsonschema

from vericlaim.agents.documents import process_estimate
from vericlaim.agents.form_agent import process_form
from vericlaim.agents.image_agent_svg import process_vector_image
from vericlaim.contracts.claim import AttachmentKind
from vericlaim.contracts.evidence import EvidenceStore
from vericlaim.ingest.loader import load_claim_folder


def test_sample_claim_agents_chain(repo_root, sample_claim_dir):
    folder = load_claim_folder(sample_claim_dir)
    taken: set[str] = set()
    evidences = list(process_form(folder, taken).evidence)
    for attachment in folder.attachments:
        if attachment.kind is AttachmentKind.IMAGE:
            evidences.extend(process_vector_image(attachment, taken).evidence)
        elif attachment.kind in (AttachmentKind.DOCUMENT, AttachmentKind.PDF):
            evidences.extend(process_estimate(attachment, taken).evidence)

    store = EvidenceStore(claim_id=folder.form.claim_id, evidences=evidences)
    ids = store.evidence_ids()

    assert "ev-form-incident-date" in ids
    assert "ev-form-estimated-amount" in ids
    assert "ev-pdf-estimate-amount" in ids
    assert "ev-pdf-estimate-date" in ids
    assert "ev-image-side-front-left-door" in ids
    assert "ev-image-front-clear" in ids
    assert "ev-image-rear-clear" in ids

    amount = store.get("ev-pdf-estimate-amount")
    assert amount is not None
    assert amount.attributes["amount_eur"] == 1850

    damage = store.get("ev-image-side-front-left-door")
    assert damage is not None
    assert damage.attributes["severity"] == "moderate"
    assert damage.attributes["zone"] == "front_left_door"

    schema = json.loads(
        (repo_root / "contracts" / "evidence-store.schema.json").read_text(
            encoding="utf-8"
        )
    )
    jsonschema.validate(store.model_dump(mode="json"), schema)
