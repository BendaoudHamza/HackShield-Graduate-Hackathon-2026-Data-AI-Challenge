"""Deterministic async claim processing orchestrator."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Mapping
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any

import httpx

from backend.agents.contract_rag import retrieve_clauses
from backend.agents.document_agent import analyze_document
from backend.agents.form_agent import analyze_form
from backend.agents.image_agent import analyze_image
from backend.agents.policy_agent import analyze_policy
from backend.config import DOCUMENT_EXTENSIONS, IMAGE_EXTENSIONS, is_offline_mode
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
    FraudAssessment,
    build_invalid_input_result,
    validate_against_contract,
)
from backend.storage import VeriClaimStorage
from backend.utils import extract_claim_id

_REPO_ROOT = Path(__file__).resolve().parent.parent
_DATA_ROOT = (_REPO_ROOT / "data").resolve()


def _resolve_attachment_path(
    raw_path: str,
    base_dir: Path | None,
) -> str | None:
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


def _extract_raw_attachment(entry: Any) -> str | None:
    if isinstance(entry, str):
        return entry.strip() or None
    if isinstance(entry, Mapping):
        return str(entry.get("path", "")).strip() or None
    return None


def _extract_attachment_paths(
    claim: Mapping[str, Any],
    base_dir: Path | None,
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
        raw = _extract_raw_attachment(entry)
        if not raw:
            return [], [], False

        suffix = Path(raw).suffix.lower()
        if suffix not in IMAGE_EXTENSIONS and suffix not in DOCUMENT_EXTENSIONS:
            return [], [], False

        resolved = _resolve_attachment_path(raw, base_dir)
        if resolved is None:
            return [], [], False

        if suffix in IMAGE_EXTENSIONS:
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


async def _apply_duplicate_hash_checks(
    storage: VeriClaimStorage | None,
    claim_id: str,
    img_items: list[EvidenceItem],
    consistency: ConsistencyCheck,
    fraud: FraudAssessment,
) -> tuple[ConsistencyCheck, FraudAssessment, list[tuple[str, str]]]:
    """Check cross-claim perceptual image hashes without blocking the event loop."""
    if storage is None:
        return consistency, fraud, []

    registered_hashes: list[tuple[str, str]] = []
    dup_signals = list(fraud.signals)
    dup_issues = list(consistency.issues)
    dup_score = fraud.score
    has_duplicate = False

    for img in img_items:
        raw_dhash = img.attributes.get("dhash")
        if not isinstance(raw_dhash, str) or not raw_dhash.strip():
            continue
        src_ref = img.source_ref or img.evidence_id
        clean_hash = raw_dhash.strip().lower()
        registered_hashes.append((src_ref, clean_hash))
        matches = await asyncio.to_thread(
            storage.find_duplicate_image_hashes, claim_id, clean_hash, 5
        )
        if matches:
            has_duplicate = True
            best = matches[0]
            img.attributes["duplicate_code"] = "duplicate_image_across_claims"
            img.attributes["duplicate_image_matches"] = matches
            dup_signals.append(
                f"[duplicate_image_across_claims] Image '{src_ref}' matches prior "
                f"claim {best['claim_id']} (dhash Hamming distance={best['hamming_distance']}, C-04)."
            )
            dup_issues.append(
                f"Perceptual duplicate image matched against claim {best['claim_id']} "
                f"(Hamming={best['hamming_distance']})."
            )
            boost = 0.60 if best["hamming_distance"] == 0 else 0.45
            dup_score = max(dup_score + boost, FRAUD_REVIEW_THRESHOLD)

    if has_duplicate:
        fraud = FraudAssessment(
            score=round(min(dup_score, 1.0), 4),
            signals=list(dict.fromkeys(dup_signals)),
        )
        consistency = ConsistencyCheck(
            status="inconsistent",
            issues=list(dict.fromkeys(dup_issues)),
        )
    return consistency, fraud, registered_hashes


async def process_claim(
    claim: dict[str, Any],
    base_dir: Path | None = None,
    llm_client: OllamaClient | None = None,
    embed_client: httpx.AsyncClient | None = None,
    policies_path: Path | None = None,
    storage: VeriClaimStorage | None = None,
    offline: bool = False,
    allow_inline_policy: bool = True,
) -> tuple[EvidenceStore | None, DecisionResult]:
    """Run deterministic intake, concurrent specialists, EvidenceStore validation, and Blind Arbiter."""
    start = time.perf_counter()
    is_offline = offline or is_offline_mode()

    form_items, form_err = await analyze_form(claim)
    claim_id = extract_claim_id(claim)

    if form_err == "invalid_input":
        return None, build_invalid_input_result(
            claim_id,
            "Claim rejected at intake due to missing or malformed required fields.",
            latency_ms=round((time.perf_counter() - start) * 1000, 2),
        )

    image_paths, doc_paths, attachments_valid = _extract_attachment_paths(
        claim, base_dir
    )
    if not attachments_valid:
        return None, build_invalid_input_result(
            claim_id,
            "Claim rejected at intake due to unsupported or invalid attachment path.",
            latency_ms=round((time.perf_counter() - start) * 1000, 2),
        )

    form_attrs = form_items[0].attributes
    query_text = _build_contract_query(
        form_items, has_doc=bool(doc_paths), has_img=bool(image_paths)
    )
    inline_policy = (
        claim.get("policy")
        if allow_inline_policy and isinstance(claim.get("policy"), dict)
        else None
    )

    async with AsyncExitStack() as stack:
        shared_http: httpx.AsyncClient | None = None
        if not is_offline and (embed_client is None or llm_client is None):
            shared_http = await stack.enter_async_context(httpx.AsyncClient())

        active_embed = None if is_offline else (embed_client or shared_http)
        active_llm = (
            OllamaClient(offline=True)
            if is_offline
            else (llm_client or OllamaClient(client=shared_http))
        )

        image_coros = [
            analyze_image(claim_id, img_path, image_index=idx)
            for idx, img_path in enumerate(image_paths, start=1)
        ]
        doc_coros = [
            analyze_document(claim_id, d_path, doc_index=idx)
            for idx, d_path in enumerate(doc_paths, start=1)
        ]
        policy_coro = analyze_policy(
            claim_id,
            form_attrs.get("policy_id"),
            form_attrs.get("incident_date"),
            form_attrs.get("damage_type"),
            policies_path=policies_path,
            inline_policy=inline_policy,
            allow_inline_policy=allow_inline_policy,
        )
        rag_coro = retrieve_clauses(
            claim_id, query_text, top_k=4, client=active_embed, offline=is_offline
        )

        gathered = await asyncio.gather(
            *image_coros, *doc_coros, policy_coro, rag_coro
        )
        n_imgs = len(image_coros)
        n_docs = len(doc_coros)
        image_results = gathered[:n_imgs]
        doc_results = gathered[n_imgs : n_imgs + n_docs]
        policy_items, policy_err = gathered[n_imgs + n_docs]
        contract_items = gathered[n_imgs + n_docs + 1]

        img_items: list[EvidenceItem] = []
        doc_items: list[EvidenceItem] = []
        specialist_errors: list[ErrorState | None] = [policy_err]
        for items, err in image_results:
            img_items.extend(items)
            specialist_errors.append(err)
        for items, err in doc_results:
            doc_items.extend(items)
            specialist_errors.append(err)

        evidences = _dedupe_evidences(
            [*form_items, *img_items, *doc_items, *policy_items, *contract_items]
        )
        consistency, fraud = evaluate_consistency_and_fraud(evidences)
        consistency, fraud, registered_hashes = await _apply_duplicate_hash_checks(
            storage, claim_id, img_items, consistency, fraud
        )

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
                offline=is_offline,
            )
            evidences = _dedupe_evidences([*evidences, *fraud_clauses])

        hard_specialist_error: ErrorState | None = next(
            (
                err_type
                for err_type in ("invalid_input", "low_quality", "extraction_failed")
                if err_type in specialist_errors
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

        result = await adjudicate(
            store,
            llm_client=active_llm,
            offline=is_offline,
            specialist_error=hard_specialist_error,
        )

        if storage is not None:
            for src_ref, dhash_val in registered_hashes:
                await asyncio.to_thread(
                    storage.save_image_hash, claim_id, src_ref, dhash_val
                )

    total_ms = round((time.perf_counter() - start) * 1000, 2)
    return store, result.model_copy(update={"latency_ms": total_ms})
