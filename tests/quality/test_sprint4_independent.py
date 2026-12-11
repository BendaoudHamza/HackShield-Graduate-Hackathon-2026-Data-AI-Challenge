"""Independent Sprint 4 checks maintained by the integration team.

These tests do not replace or rewrite the Antigravity scientific baselines.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from backend.security.uploads import UploadValidationError, validate_and_store_upload
from backend.services.attachments import AttachmentIntegrityError, build_persisted_agent_input


class _Claims:
    def __init__(self, claim: dict):
        self.claim = claim

    async def get(self, claim_id: str):
        return self.claim if self.claim["claim_id"] == claim_id else None


class _Persistence:
    def __init__(self, claim: dict, metadata: list[dict]):
        self.claims = _Claims(claim)
        self.metadata = metadata

    async def list_attachments(self, claim_id: str):
        return list(self.metadata)


@pytest.mark.asyncio
async def test_attachment_resolution_verifies_ownership_size_and_sha256(tmp_path: Path) -> None:
    content = b"Montant total TTC: 1850\nDate du devis: 2026-11-18\n"
    stored = tmp_path / "att-safe.txt"
    stored.write_bytes(content)
    digest = hashlib.sha256(content).hexdigest()
    claim = {"claim_id": "CLM-SEC-001", "attachment_ids": ["att-safe"]}
    metadata = [{
        "claim_id": "CLM-SEC-001",
        "attachment_id": "att-safe",
        "storage_ref": stored.name,
        "filename": "devis.txt",
        "content_type": "text/plain",
        "media_type": "pdf",
        "size_bytes": len(content),
        "sha256": digest,
    }]
    persistence = _Persistence(claim, metadata)

    resolved = await build_persisted_agent_input(
        persistence,
        claim_id="CLM-SEC-001",
        domain="auto",
        form_data={"policy_id": "POL-SYN-AUTO-001"},
        run_id="run-sec-001",
        storage_root=tmp_path,
    )
    assert resolved.attachments[0].attachment_id == "att-safe"
    assert resolved.attachments[0].sha256 == digest

    stored.write_bytes(content + b"tampered")
    with pytest.raises(AttachmentIntegrityError, match="taille|SHA-256"):
        await build_persisted_agent_input(
            persistence,
            claim_id="CLM-SEC-001",
            domain="auto",
            form_data={},
            run_id="run-sec-002",
            storage_root=tmp_path,
        )

    metadata[0]["claim_id"] = "CLM-OTHER"
    with pytest.raises(AttachmentIntegrityError, match="appartient"):
        await build_persisted_agent_input(
            persistence,
            claim_id="CLM-SEC-001",
            domain="auto",
            form_data={},
            run_id="run-sec-003",
            storage_root=tmp_path,
        )


def test_clean_official_svg_is_rasterized_but_active_svg_is_rejected(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[2]
    official = (root / "data" / "sample-claim" / "damage-left-side.svg").read_bytes()
    stored = validate_and_store_upload(official, "damage-left-side.svg", tmp_path)
    assert stored.content_type == "image/png"
    assert stored.stored_path.suffix == ".png"
    assert stored.stored_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")

    active = b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"><rect width="10" height="10"/></svg>'
    with pytest.raises(UploadValidationError, match="rasterisation sécurisée"):
        validate_and_store_upload(active, "active.svg", tmp_path)
