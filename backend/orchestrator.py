"""Deterministic async claim processing orchestrator."""

from __future__ import annotations

import asyncio
import time
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any, Mapping, Optional

import httpx

from backend.agents.contract_rag import retrieve_clauses
from backend.agents.document_agent import analyze_document
from backend.agents.form_agent import analyze_form
from backend.agents.image_agent import analyze_image
from backend.agents.policy_agent import analyze_policy
from backend.reasoning.blind_arbiter import adjudicate
from backend.reasoning.consistency_and_fraud import (
    FRAUD_REVIEW_THRESHOLD,
    evaluate_consistency_and_fraud,
)
from backend.reasoning.llm_client import OllamaClient
from backend.schemas import (
    ConsistencyCheck,
    DecisionResult,
    ErrorState,
    EvidenceItem,
    EvidenceStore,
    validate_against_contract,
)

_REPO_ROOT = Path(__file__).resolve().parent.parent
_DATA_ROOT = (_REPO_ROOT / "data").resolve()
_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".svg")
_DOC_EXTS = (".pdf", ".txt")


def _extract_claim_id(claim: Any) -> str:
    if isinstance(claim, Mapping):
        for key in ("claim_id", "id", "dossier_id", "numero_dossier"):
            val = claim.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    return "UNKNOWN"


def _resolve_attachment_path(
    raw_path: str,
    base_dir: Optional[Path],
) -> Optional[str]:
    candidate = Path(raw_path)
    if base_dir is None:
        return raw_path
    if candidate.is_absolute():
        return None
    resolved = (base_dir / candidate).resolve()
    allowed_roots = (base_dir.resolve(), _DATA_ROOT)
    if not any(resolved.is_relative_to(root) for root in allowed_roots):
        return None
    return str(resolved)


def _extract_attachment_paths(
    claim: Mapping[str, Any],
    base_dir: Optional[Path],
) -> tuple[list[str], list[str], bool]:
    """Validate attachment formats and directory confinement upfront."""
    raw_attachments = claim.get("attachments")
    if raw_attachments is None:
        raw_attachments = claim.get("pieces_jointes")
    if raw_attachments is None:
        return [], [], True
    if not isinstance(raw_attachments, list):
        return [], [], False

    image_paths: list[str] = []
    doc_paths: list[str] = []
    for entry in raw_attachments:
        if isinstance(entry, str):
            raw = entry.strip()
        elif isinstance(entry, Mapping):
            raw = str(entry.get("path", "")).strip()
        else:
            return [], [], False

        if not raw:
            return [], [], False

        suffix = Path(raw).suffix.lower()
        if suffix not in _IMAGE_EXTS and suffix not in _DOC_EXTS:
            return [], [], False

        resolved = _resolve_attachment_path(raw, base_dir)
        if resolved is None:
            return [], [], False

        if suffix in _IMAGE_EXTS:
            image_paths.append(resolved)
        else:
            doc_paths.append(resolved)

    return image_paths, doc_paths, True


def _build_contract_query(
    form_items: list[EvidenceItem],
    *,
    has_doc: bool,
    has_img: bool,
) -> str:
    attrs = form_items[0].attributes if form_items else {}
    damage_type = str(attrs.get("damage_type", ""))
    description = str(attrs.get("description", ""))
    zone = str(attrs.get("damage_zone") or "")

    if damage_type == "mechanical_failure":
        return f"{description} mechanical failure without collision excluded"
    if not has_doc or not has_img:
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


def _invalid_input_result(
    claim_id: str,
    rationale: str,
    start: float,
) -> DecisionResult:
    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    return DecisionResult(
        claim_id=claim_id,
        decision="human_review",
        route="human_review",
        confidence=0.0,
        fraud_score=0.0,
        fraud_signals=[],
        eligible_amount_eur=None,
        needs_human_review=True,
        cited_evidence_ids=[],
        rationale=rationale,
        draft_letter=(
            f"Subject: Claim {claim_id} - Incomplete or Invalid Submission\n\n"
            f"{rationale} Your file has been routed for manual intake review."
        ),
        letter_source="template_fallback",
        error_state="invalid_input",
        latency_ms=elapsed_ms,
    )


async def process_claim(
    claim: dict[str, Any],
    base_dir: Optional[Path] = None,
    llm_client: Optional[OllamaClient] = None,
    embed_client: Optional[httpx.AsyncClient] = None,
    policies_path: Optional[Path] = None,
) -> tuple[Optional[EvidenceStore], DecisionResult]:
    """Run deterministic intake, concurrent specialists, EvidenceStore validation, and Blind Arbiter."""
    start = time.perf_counter()

    form_items, form_err = await analyze_form(claim)
    claim_id = _extract_claim_id(claim)

    if form_err == "invalid_input":
        return None, _invalid_input_result(
            claim_id,
            "Claim rejected at intake due to missing or malformed required fields.",
            start,
        )

    image_paths, doc_paths, attachments_valid = _extract_attachment_paths(
        claim, base_dir
    )
    if not attachments_valid:
        return None, _invalid_input_result(
            claim_id,
            "Claim rejected at intake due to unsupported or invalid attachment path.",
            start,
        )

    form_attrs = form_items[0].attributes
    query_text = _build_contract_query(
        form_items, has_doc=bool(doc_paths), has_img=bool(image_paths)
    )
    inline_policy = (
        claim.get("policy") if isinstance(claim.get("policy"), dict) else None
    )

    async with AsyncExitStack() as stack:
        shared_http: Optional[httpx.AsyncClient] = None
        if embed_client is None or llm_client is None:
            shared_http = await stack.enter_async_context(httpx.AsyncClient())

        active_embed = embed_client or shared_http
        active_llm = llm_client or OllamaClient(client=shared_http)

        image_coros = [
            analyze_image(claim_id, img_path, image_index=idx)
            for idx, img_path in enumerate(image_paths, start=1)
        ]
        doc_coro = analyze_document(claim_id, doc_paths[0] if doc_paths else None)
        policy_coro = analyze_policy(
            claim_id,
            form_attrs.get("policy_id"),
            form_attrs.get("incident_date"),
            form_attrs.get("damage_type"),
            policies_path=policies_path,
            inline_policy=inline_policy,
        )
        rag_coro = retrieve_clauses(
            claim_id, query_text, top_k=4, client=active_embed
        )

        gathered = await asyncio.gather(*image_coros, doc_coro, policy_coro, rag_coro)
        n_imgs = len(image_coros)
        image_results = gathered[:n_imgs]
        doc_items, doc_err = gathered[n_imgs]
        policy_items, policy_err = gathered[n_imgs + 1]
        contract_items = gathered[n_imgs + 2]

        img_items: list[EvidenceItem] = []
        specialist_errors: list[Optional[ErrorState]] = [doc_err, policy_err]
        for items, err in image_results:
            img_items.extend(items)
            specialist_errors.append(err)

        evidences = _dedupe_evidences(
            [*form_items, *img_items, *doc_items, *policy_items, *contract_items]
        )
        consistency, fraud = evaluate_consistency_and_fraud(evidences)

        if (
            consistency.status == "inconsistent" or fraud.score >= FRAUD_REVIEW_THRESHOLD
        ) and not any(
            e.source_type == "contract" and e.attributes.get("clause_id") == "C-04"
            for e in evidences
        ):
            fraud_clauses = await retrieve_clauses(
                claim_id,
                f"material contradictions fraud review {' '.join(consistency.issues)}",
                top_k=1,
                client=active_embed,
            )
            evidences = _dedupe_evidences([*evidences, *fraud_clauses])

        hard_specialist_error: Optional[ErrorState] = next(
            (
                err
                for err in specialist_errors
                if err in ("low_quality", "extraction_failed")
            ),
            None,
        )
        if hard_specialist_error is not None:
            extra_issue = f"Specialist reported {hard_specialist_error}."
            issues = list(dict.fromkeys([*consistency.issues, extra_issue]))
            next_status = (
                "ambiguous" if consistency.status == "consistent" else consistency.status
            )
            consistency = ConsistencyCheck(status=next_status, issues=issues)

        store = EvidenceStore(
            claim_id=claim_id,
            domain="auto",
            evidences=evidences,
            fraud=fraud,
            consistency=consistency,
        )
        validate_against_contract(store)

        result = await adjudicate(store, llm_client=active_llm)
        if (
            hard_specialist_error is not None
            and result.error_state != "citation_invalid"
            and result.decision != "fraud_review"
        ):
            result = result.model_copy(
                update={
                    "decision": "human_review",
                    "route": "human_review",
                    "needs_human_review": True,
                    "eligible_amount_eur": None,
                    "error_state": hard_specialist_error,
                }
            )

    total_ms = round((time.perf_counter() - start) * 1000, 2)
    return store, result.model_copy(update={"latency_ms": total_ms})
