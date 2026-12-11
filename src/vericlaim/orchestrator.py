"""Deterministic Orchestrator: pure Python control flow, error handling, and safety guards."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from .arbiter import decide_serialized, review_decision, run_blind_arbiter, validate_citations
from .config import Settings, get_settings
from .contract import evaluate_contract, load_contract_clauses
from .extractors import run_all_extractors
from .fraud import analyze_fraud_and_consistency
from .routing import classify
from .policy_retrieval import rank_clauses
from .schemas import (ClaimInput, DecisionOutput, EvidenceItem, EvidenceStore, GroundedReason,
                      PolicyInput, ReviewItem, StageStatus, TraceEvent)
from .comparison import MISSING_IMAGE_EVIDENCE_ID

IMAGE_SUFFIXES = {".svg", ".jpg", ".jpeg", ".png", ".webp"}


def record_audit_checks(checklist: list[ReviewItem], evidences: list[EvidenceItem]) -> None:
    """Reuse the first audit ID for a finding, including checks from independent stages."""
    canonical = {ev.claim: ev.evidence_id for ev in evidences if ev.source_type == "audit"}
    created = 0
    for item in checklist:
        if item.action in canonical:
            ref = canonical[item.action]
            if ref not in item.evidence_ids:
                item.evidence_ids.append(ref)
            continue
        created += 1
        ref = f"ev-check-{created}"
        evidences.append(EvidenceItem(evidence_id=ref, source_type="audit", source_ref="pipeline",
                                      claim=item.action, confidence=1.0, attributes={"sources": item.evidence_ids}))
        canonical[item.action] = ref
        item.evidence_ids = [*item.evidence_ids, ref]


def early_review(claim_id, classification, status, action, trace, start, error):
    item = EvidenceItem(evidence_id="ev-validation-input", source_type="audit", claim=action,
                        source_ref=trace[-1].step, confidence=1)
    checklist = [ReviewItem(status=status, action=action, evidence_ids=[item.evidence_id])]
    store = EvidenceStore(claim_id=claim_id, classification=classification,
                          domain=classification.domain if classification else "auto",
                          evidences=[item], checklist=checklist,
                          consistency={"status": "ambiguous", "issues": [action]},
                          fraud={"score": 0, "risk_level": "unknown"})
    decision = review_decision(store, action, [item.evidence_id])
    trace.append(TraceEvent(step="handoff", status=status, elapsed_ms=0))
    return DecisionOutput(**decision.model_dump(), claim_id=claim_id, evidence_ids=[item.evidence_id],
                          fraud_score=0, fraud_risk="unknown", status=status, checklist=checklist, trace=trace,
                          reasoning=[GroundedReason(statement=action, evidence_ids=[item.evidence_id])],
                          latency_ms=round((time.perf_counter()-start)*1000, 2), error_state=error), store


def process_claim(
    claim_data: dict[str, Any],
    policy_data: dict[str, Any],
    base_dir: Path,
    contract_md_path: Path,
    settings: Settings | None = None,
    source_name: str = "claim.json",
    require_image: bool = False,
) -> tuple[DecisionOutput, EvidenceStore]:
    """End-to-end deterministic VeriClaim pipeline."""
    start = time.perf_counter()
    cfg = settings or get_settings()
    trace: list[TraceEvent] = []
    checklist: list[ReviewItem] = []
    checkpoint = start

    def mark(step, status=StageStatus.OK, event=None, attempt=None):
        nonlocal checkpoint
        now = time.perf_counter()
        trace.append(TraceEvent(step=step, status=status, elapsed_ms=round((now-checkpoint)*1000, 3),
                                event=event, attempt=attempt))
        checkpoint = now

    def request(status, action, refs=()):
        checklist.append(ReviewItem(status=status, action=action, evidence_ids=list(refs)))

    # 1. Input validation
    try:
        claim = ClaimInput.model_validate(claim_data)
        policy = PolicyInput.model_validate(policy_data)
        if claim.policy_id and claim.policy_id != policy.policy_id:
            raise ValueError("La police fournie ne correspond pas au dossier.")
    except (ValidationError, ValueError) as exc:
        claim_id = claim_data.get("claim_id") if isinstance(claim_data, dict) else None
        claim_id = claim_id if isinstance(claim_id, str) and claim_id.strip() else "UNKNOWN"
        if isinstance(exc, ValidationError):
            reason = ", ".join(".".join(map(str, err["loc"])) or "police/dossier" for err in exc.errors())
        else:
            reason = str(exc)
        failed = "MISSING_DOCUMENT" if not isinstance(claim_data, dict) or not claim_data.get("incident") else "EXTRACTION_FAILED"
        mark("ingestion", failed)
        return early_review(claim_id, None, failed, f"Verifier le dossier ou la police : {reason}.",
                            trace, start, "invalid_input")

    claim_id = claim.claim_id
    claim_data = claim.model_dump(exclude_none=True)
    policy_data = policy.model_dump()

    mark("ingestion")
    classification = classify(claim.incident, offline=cfg.offline)
    if classification.domain == "out_of_domain":
        mark("routing", "OUT_OF_DOMAIN")
        return early_review(claim_id, classification, "OUT_OF_DOMAIN",
                            "Orienter le dossier vers la branche d'assurance competente.",
                            trace, start, "needs_human_review")
    elif (classification.method == "unavailable" or classification.label != claim.incident.type.lower()
          or (classification.score is not None and classification.score < 0.65)):
        request("DEGRADED_LOW_CONFIDENCE", "Confirmer le type de sinistre.", ["ev-form-incident-description"])
    mark("routing", checklist[-1].status if checklist else StageStatus.OK)

    # 2. Specialist extractors (Form + Document + Image)
    extraction = run_all_extractors(claim_data, base_dir=base_dir, settings=cfg, source_name=source_name)
    is_collision = claim.incident.type.lower() == "collision"
    missing_image_ref = None
    if is_collision and not extraction.has_image_attachment:
        # Record the absent photo as an observed fact. No default or sample image is ever substituted.
        missing_image_ref = MISSING_IMAGE_EVIDENCE_ID
        extraction.evidences.append(EvidenceItem(
            evidence_id=missing_image_ref, source_type="audit", source_ref="attachments#image",
            claim="Aucune photo des dommages n'a ete fournie (piece image manquante).", confidence=1.0))

    # 3. Contract reasoner (clauses & policy)
    before = len(checklist)
    for issue in extraction.errors:
        request("EXTRACTION_FAILED", issue)
    for issue in extraction.low_quality:
        request("DEGRADED_LOW_CONFIDENCE", issue, [e.evidence_id for e in extraction.evidences
                if (e.source_type == "image" and (e.attributes.get("severity") == "unknown" or e.confidence < 0.65))
                or (e.source_type == "audio" and (e.attributes.get("transcription_method") == "unavailable" or e.confidence < 0.65))])
    if extraction.missing_files or (not extraction.has_estimate_document and is_collision
                                    and not extraction.errors):
        missing = [Path(name).name for name in extraction.missing_files]
        if is_collision and not extraction.has_estimate_document and not extraction.errors:
            missing.append("devis de reparation exploitable")
        if missing_image_ref and not any(Path(name).suffix.lower() in IMAGE_SUFFIXES
                                         for name in extraction.missing_files):
            missing.append("photo des dommages")
        request("MISSING_DOCUMENT", f"Obtenir les justificatifs manquants : {', '.join(dict.fromkeys(missing))}.",
                [missing_image_ref] if missing_image_ref else [])
    elif require_image and missing_image_ref:
        request("MISSING_DOCUMENT", "Obtenir une photo des dommages pour verifier la collision.",
                [missing_image_ref])
    mark("extraction", checklist[before].status if len(checklist) > before else StageStatus.OK)
    before = len(checklist)
    clauses, retrieval = {}, []
    try:
        clauses = load_contract_clauses(contract_md_path)
        retrieval = rank_clauses(f"{claim.incident.type} {claim.incident.description}", clauses, cfg.offline)
    except Exception:  # The optional encoders can raise provider-specific errors.
        request("EXTRACTION_FAILED", "Verifier le contrat et la configuration de recherche des clauses.")
    if not clauses and len(checklist) == before:
        request("MISSING_DOCUMENT", "Fournir un contrat avec des clauses exploitables.")
    contract_evidences = evaluate_contract(
        policy=policy_data,
        evidences=extraction.evidences,
        clauses=clauses,
        has_estimate_document=extraction.has_estimate_document,
        missing_files=extraction.missing_files,
    )
    all_evidences = extraction.evidences + contract_evidences
    mark("policy", checklist[before].status if len(checklist) > before else StageStatus.OK)

    # 4. Fraud & Consistency auditor
    fraud, consistency, extra_clause_evidences = analyze_fraud_and_consistency(
        evidences=all_evidences,
        clauses=clauses,
        has_estimate_document=extraction.has_estimate_document,
        missing_files=extraction.missing_files,
    )
    all_evidences.extend(extra_clause_evidences)

    for item in fraud.scorecard:
        request("CONFLICT_DETECTED", item.reason, [item.evidence_id, *item.sources])
    if not checklist and consistency.issues:
        for issue in consistency.issues:
            request("DEGRADED_LOW_CONFIDENCE", issue, ["ev-policy-summary", "ev-form-incident-description"])
    if checklist and consistency.status == "consistent":
        consistency.status = "ambiguous"
        consistency.issues.extend(item.action for item in checklist)
    if checklist and not fraud.scorecard:
        fraud.risk_level, fraud.score, fraud.base_points, fraud.total_points = "unknown", 0, 0, 0
    # Record observed failures as facts so review reasons can cite missing or invalid inputs.
    # A checklist item that already cites an audit fact with the same finding (e.g. ev-fraud-amount)
    # reuses that canonical ID instead of duplicating the text under a separate ev-check-N entry.
    record_audit_checks(checklist, all_evidences)
    mark("fraud_consistency", "CONFLICT_DETECTED" if fraud.scorecard else StageStatus.OK)

    # 5. Build validated EvidenceStore (strict boundary before Arbiter)
    evidence_store = EvidenceStore(
        claim_id=claim_id,
        domain=classification.domain, retrieval=retrieval, checklist=checklist,
        classification=classification,
        evidences=all_evidences,
        fraud=fraud,
        consistency=consistency,
    )

    # 6. Call Blind Arbiter (ONLY receives EvidenceStore, never raw files)
    serialized = evidence_store.model_dump_json()
    admissible = decide_serialized(serialized)
    mode = "gemini" if cfg.has_gemini_key and not cfg.offline else "fallback_deterministic"
    evidence = {ev.evidence_id: ev for ev in all_evidences}
    normalized_citations = set()
    citations_ok = False
    provider_failed = False
    for attempt in range(1, 4):
        try:
            arbiter_decision, mode = run_blind_arbiter(serialized, settings=cfg)
        except Exception as exc:
            # Provider exceptions can contain credentials or document text.
            provider_failed = True
            mark("arbitration", "EXTRACTION_FAILED", type(exc).__name__, attempt)
            break
        normalized_citations = set(arbiter_decision.citations)
        for ref in arbiter_decision.citations:
            ev = evidence.get(ref)
            if ev and ev.attributes.get("clause_id"):
                normalized_citations.add(ev.attributes["clause_id"])
        citations_ok, _ = validate_citations(list(normalized_citations), evidence_store)
        if mode == "gemini":
            inline = re.findall(r"\b(?:ev-[a-z0-9-]+|C-\d+)\b",
                                arbiter_decision.explanation + " " + arbiter_decision.letter_draft)
            citations_ok &= set(inline) <= evidence_store.valid_citation_ids()
            citations_ok &= all(ev.evidence_id in normalized_citations for ev in all_evidences
                                if ev.attributes.get("clause_id") in normalized_citations)
        if citations_ok:
            mark("arbitration", attempt=attempt)
            break
        mark("arbitration", "EXTRACTION_FAILED", "CITATION_HALLUCINATION_BLOCKED", attempt)
        if mode != "gemini":
            break
    # Rules own payout, customer text and explanations. A model may request review.
    final = admissible
    error_state = None
    if provider_failed:
        request("EXTRACTION_FAILED", "Verifier la decision, le service d'arbitrage a echoue.")
        final = review_decision(evidence_store, checklist[-1].action, admissible.citations,
                                fraud_review=admissible.route == "fraud_review")
        error_state = "extraction_failed"
    elif extraction.errors:
        final = review_decision(evidence_store, " ".join(extraction.errors), admissible.citations,
                                fraud_review=admissible.route == "fraud_review")
        error_state = "extraction_failed"
    elif not citations_ok:
        final = review_decision(evidence_store, "Verifier les citations du modele avant toute decision.",
                                admissible.citations, fraud_review=admissible.route == "fraud_review")
        error_state = "citation_invalid"
    elif admissible.needs_human_review:
        error_state = "needs_human_review"
    elif arbiter_decision.needs_human_review or arbiter_decision.route != "automatic":
        final = review_decision(evidence_store, "L'arbitre demande une verification humaine.",
                                admissible.citations, fraud_review=arbiter_decision.route == "fraud_review")
        error_state = "needs_human_review"
    elif (arbiter_decision.decision != admissible.decision
          or not set(admissible.citations).issubset(normalized_citations)
          or arbiter_decision.eligible_amount_eur != admissible.eligible_amount_eur):
        final = review_decision(evidence_store, "Conclusion, montant ou citations insuffisamment justifies.",
                                admissible.citations)
        error_state = "low_quality"

    evidence_ids = [
        e.evidence_id for e in evidence_store.evidences
        if e.evidence_id in final.citations or e.attributes.get("clause_id") in final.citations
    ]
    if final.needs_human_review and (not checklist or error_state in {"low_quality", "citation_invalid"}):
        status = "EXTRACTION_FAILED" if error_state == "citation_invalid" else "DEGRADED_LOW_CONFIDENCE"
        request(status, final.explanation, evidence_ids)
    evidence_store.checklist = checklist
    final.citations = list(dict.fromkeys([*final.citations, *evidence_ids]))
    if final.needs_human_review:
        # Attach the observed handoff reason even when arbitration itself failed.
        for i, item in enumerate(checklist, 1):
            if not item.evidence_ids:
                ref = f"ev-handoff-{i}"
                evidence_store.evidences.append(EvidenceItem(evidence_id=ref, source_type="audit",
                    source_ref="handoff", claim=item.action, confidence=1))
                item.evidence_ids = [ref]
            evidence_ids.extend(item.evidence_ids)
        evidence_ids = list(dict.fromkeys(evidence_ids))
        final.citations = list(dict.fromkeys([*final.citations, *evidence_ids]))
    reason = [GroundedReason(statement=item.action, evidence_ids=item.evidence_ids) for item in checklist]
    if not reason and evidence_ids:
        reason = [GroundedReason(statement=final.explanation, evidence_ids=evidence_ids)]
    status = checklist[0].status if checklist else StageStatus.OK
    mark("handoff", status)
    return DecisionOutput(
        trace=trace, status=status, checklist=checklist, reasoning=reason,
        **final.model_dump(),
        evidence_ids=evidence_ids,
        claim_id=claim_id, fraud_score=fraud.score, fraud_risk=fraud.risk_level,
        fraud_signals=fraud.signals, error_state=error_state, mode=mode,
        latency_ms=round((time.perf_counter() - start) * 1000, 2),
    ), evidence_store
