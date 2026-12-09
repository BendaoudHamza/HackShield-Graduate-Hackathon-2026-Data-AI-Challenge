"""Deterministic async claim processing orchestrator."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any, Mapping, Optional

import httpx

from backend.agents.contract_rag import retrieve_clauses
from backend.agents.document_agent import analyze_document
from backend.agents.form_agent import analyze_form
from backend.agents.image_agent import analyze_image
from backend.reasoning.blind_arbiter import adjudicate
from backend.reasoning.consistency_and_fraud import evaluate_consistency_and_fraud
from backend.reasoning.llm_client import OllamaClient
from backend.schemas import (
    ConsistencyCheck,
    DecisionResult,
    ErrorState,
    EvidenceItem,
    EvidenceStore,
    validate_against_contract,
)

_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".svg")
_DOC_EXTS = (".pdf", ".txt")


def _resolve_attachment_path(raw_path: str, base_dir: Optional[Path]) -> str:
    if base_dir is None:
        return raw_path
    candidate = Path(raw_path)
    if candidate.is_absolute():
        return str(candidate)
    return str((base_dir / candidate).resolve())


def _extract_attachment_paths(
    claim: Mapping[str, Any],
    base_dir: Optional[Path],
) -> tuple[Optional[str], Optional[str]]:
    attachments = claim.get("attachments") or claim.get("pieces_jointes")
    if not isinstance(attachments, list):
        return None, None

    image_path: Optional[str] = None
    doc_path: Optional[str] = None
    for entry in attachments:
        if isinstance(entry, str):
            raw = entry.strip()
            lower = raw.lower()
            if image_path is None and lower.endswith(_IMAGE_EXTS):
                image_path = _resolve_attachment_path(raw, base_dir)
            elif doc_path is None and lower.endswith(_DOC_EXTS):
                doc_path = _resolve_attachment_path(raw, base_dir)
        elif isinstance(entry, Mapping):
            att_type = str(entry.get("type", "")).lower()
            raw = str(entry.get("path", "")).strip()
            if not raw:
                continue
            if image_path is None and (
                att_type == "image" or raw.lower().endswith(_IMAGE_EXTS)
            ):
                image_path = _resolve_attachment_path(raw, base_dir)
            elif doc_path is None and (
                att_type in ("pdf", "document", "estimate")
                or raw.lower().endswith(_DOC_EXTS)
            ):
                doc_path = _resolve_attachment_path(raw, base_dir)

    return image_path, doc_path


def _build_contract_query(
    form_items: list[EvidenceItem],
    has_doc: bool,
) -> str:
    attrs = form_items[0].attributes if form_items else {}
    damage_type = str(attrs.get("damage_type", ""))
    description = str(attrs.get("description", ""))
    zone = str(attrs.get("damage_zone") or "")

    if damage_type == "mechanical_failure":
        return f"{description} mechanical failure without collision excluded"
    if not has_doc:
        return f"{description} {zone} missing repair evidence human review"
    return (
        f"{description} {zone} collision damage covered "
        "policy effective dates deductible repair estimate"
    )


def _dedupe_evidences(items: list[EvidenceItem]) -> list[EvidenceItem]:
    seen: set[str] = set()
    unique: list[EvidenceItem] = []
    for item in items:
        if item.evidence_id not in seen:
            seen.add(item.evidence_id)
            unique.append(item)
    return unique


async def process_claim(
    claim: dict[str, Any],
    base_dir: Optional[Path] = None,
    llm_client: Optional[OllamaClient] = None,
    embed_client: Optional[httpx.AsyncClient] = None,
) -> tuple[Optional[EvidenceStore], DecisionResult]:
    """Run deterministic intake, concurrent specialists, EvidenceStore validation, and Blind Arbiter."""
    start = time.perf_counter()

    form_items, form_err = await analyze_form(claim)
    if form_err == "invalid_input":
        raw_id = claim.get("claim_id") if isinstance(claim, dict) else None
        claim_id = str(raw_id).strip() if isinstance(raw_id, str) and raw_id.strip() else "UNKNOWN"
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        return None, DecisionResult(
            claim_id=claim_id,
            decision="human_review",
            cited_evidence_ids=[],
            rationale="Claim rejected at intake due to missing or malformed required fields.",
            draft_letter=(
                f"Subject: Claim {claim_id} - Incomplete Submission\n\n"
                "Your claim submission is incomplete or malformed and has been routed "
                "for manual intake review."
            ),
            error_state="invalid_input",
            latency_ms=elapsed_ms,
        )

    claim_id = str(claim.get("claim_id") or claim.get("id") or claim.get("dossier_id") or claim.get("numero_dossier")).strip()
    image_path, doc_path = _extract_attachment_paths(claim, base_dir)
    query_text = _build_contract_query(form_items, has_doc=doc_path is not None)

    (img_items, img_err), (doc_items, doc_err), contract_items = await asyncio.gather(
        analyze_image(claim_id, image_path),
        analyze_document(claim_id, doc_path),
        retrieve_clauses(claim_id, query_text, top_k=3, client=embed_client),
    )

    evidences = _dedupe_evidences(
        [*form_items, *img_items, *doc_items, *contract_items]
    )
    consistency, fraud = evaluate_consistency_and_fraud(evidences)

    if (
        consistency.status == "inconsistent" or fraud.score >= 0.6
    ) and not any(
        e.source_type == "contract" and e.attributes.get("clause_id") == "C-04"
        for e in evidences
    ):
        fraud_clauses = await retrieve_clauses(
            claim_id,
            f"material contradictions fraud review {' '.join(consistency.issues)}",
            top_k=1,
            client=embed_client,
        )
        evidences = _dedupe_evidences([*evidences, *fraud_clauses])

    hard_specialist_error: Optional[ErrorState] = next(
        (
            err
            for err in (img_err, doc_err)
            if err in ("low_quality", "extraction_failed")
        ),
        None,
    )
    if hard_specialist_error is not None:
        extra_issue = f"Specialist reported {hard_specialist_error}."
        issues = list(dict.fromkeys([*consistency.issues, extra_issue]))
        next_status = "ambiguous" if consistency.status == "consistent" else consistency.status
        consistency = ConsistencyCheck(status=next_status, issues=issues)

    store = EvidenceStore(
        claim_id=claim_id,
        domain="auto",
        evidences=evidences,
        fraud=fraud,
        consistency=consistency,
    )
    validate_against_contract(store)

    result = await adjudicate(store, llm_client=llm_client)
    if (
        hard_specialist_error is not None
        and result.error_state != "citation_invalid"
        and result.decision != "fraud_review"
    ):
        result = result.model_copy(
            update={
                "decision": "human_review",
                "error_state": hard_specialist_error,
            }
        )

    total_ms = round((time.perf_counter() - start) * 1000, 2)
    return store, result.model_copy(update={"latency_ms": total_ms})
