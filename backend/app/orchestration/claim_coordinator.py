"""Run the claim workflow in a fixed order and keep independent results."""

import asyncio
import re
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any

from app.agents.attachment_classifier import AttachmentClassificationAgent
from app.agents.document_agent import DocumentAgent
from app.agents.form_agent import extract_form_evidence
from app.agents.vision_agent import VisionAgent
from app.clients.gemini import GeminiClient, GeminiClientError
from app.clients.groq_contract_client import GroqContractClient
from app.clients.groq_fraud_client import add_text_signal
from app.core.config import Settings
from app.ingestion.models import PreparedAttachment
from app.ingestion.pipeline import ingest_claim
from app.orchestration.evidence_adapter import adapt_evidence
from app.orchestration.evidence_store import CONTRACT_FILENAME, CitationInvalid, validate_decision, validate_store
from app.processing.attachment_preparation import (
    AttachmentPreparationError, PreparedContent, prepare_attachment,
)
from app.schemas.arbitration import ArbitrationEvidenceStore
from app.schemas.claim_processing import (
    AgentProcessingResult, AttachmentProcessingResult, ClaimProcessingResponse, ItemStatus, ProcessingError,
)
from app.schemas.classification import ClassificationResult, SemanticCategory
from app.schemas.consistency_audit import AuditIssue, ConsistencyAuditInput, ConsistencyAuditResult
from app.schemas.contract_reasoning import ContractReasoningResult
from app.schemas.evidence import Evidence
from app.schemas.fraud_analysis import FraudAnalysisResult
from app.schemas.output_letter import OutputLetter
from app.services.arbitration import arbitrate
from app.services.consistency_audit import audit_consistency
from app.services.contract_reasoner import ContractReasoner
from app.services.fraud_analysis import analyze_fraud
from app.services.output_letter import draft_letter

_DOCUMENTS = {SemanticCategory.REPAIR_ESTIMATE, SemanticCategory.INVOICE}
_FALLBACK_CODES = {"configuration_error", "provider_unavailable", "rate_limited", "quota_exhausted", "timeout"}
_ESTIMATE_TITLE = re.compile(r"(?:document synth[ée]tique\s*[-–]\s*)?(?:devis de r[ée]paration|repair estimate)", re.I)
_INVOICE_TITLE = re.compile(r"(?:facture(?: de r[ée]paration)?|invoice)", re.I)


async def analyze_claim(
    raw_claim: dict[str, Any], *, base_dir: Path, allowed_root: Path, settings: Settings,
    generate_letter: bool = False,
) -> ClaimProcessingResponse:
    """The file roots are chosen by the caller, which must be trusted application code."""
    started = perf_counter()
    response = ClaimProcessingResponse(status="failed", created_at=datetime.now(timezone.utc))

    def finish() -> ClaimProcessingResponse:
        if response.claim_id is None:
            response.status = "failed"
        elif response.decision is None or response.errors:
            response.status = "partial"
        else:
            response.status = "success"
        response.processing_ms = (perf_counter() - started) * 1000
        return response

    ingestion = await asyncio.to_thread(ingest_claim, raw_claim, base_dir, allowed_root)
    for error in ingestion.errors:
        response.errors.append(ProcessingError(**asdict(error)))
        if error.recoverable:
            response.attachments.append(AttachmentProcessingResult(source_ref=error.source_ref, status="failed"))
    if ingestion.claim is None:
        return finish()
    claim = ingestion.claim
    response.claim_id = claim.claim_id
    try:
        response.evidence.extend(extract_form_evidence(claim))
    except Exception:
        _error(response, "form", "form_extraction_failed", "Form evidence could not be extracted.")
        _record_agent(response, "form", "failed")
    else:
        _record_agent(response, "form", "success", evidence=response.evidence)

    categories: dict[str, SemanticCategory] = {}
    if ingestion.attachments:
        gemini = None
        try:
            gemini = GeminiClient(settings)
        except GeminiClientError as exc:
            gemini_code = exc.code
        except Exception:
            gemini_code = "configuration_error"
        else:
            gemini_code = None
        try:
            classifier = AttachmentClassificationAgent(gemini) if gemini is not None else None
            document = DocumentAgent(gemini)
            vision = VisionAgent()
            processed: dict[str, AttachmentProcessingResult] = {}
            for attachment in ingestion.attachments:
                previous = processed.get(attachment.source_ref)
                if previous is not None:
                    response.attachments.append(previous.model_copy(deep=True))
                    continue
                await _process_attachment(
                    attachment, classifier, gemini_code, document, vision, response, categories,
                )
                processed[attachment.source_ref] = response.attachments[-1]
        finally:
            if gemini is not None:
                try:
                    await asyncio.to_thread(gemini.close)
                except Exception:
                    _error(response, "gemini", "client_cleanup_failed", "The provider connection could not be closed.")

    try:
        evidence = adapt_evidence(claim, response.evidence, document_categories=categories)
    except ValueError:
        _error(response, "evidence_adaptation", "invalid_evidence", "Extracted evidence could not be assembled.", recoverable=False)
        return finish()

    reasoner = None
    groq_enabled = bool(settings.groq_api_key.get_secret_value().strip())
    try:
        reasoner = await asyncio.to_thread(ContractReasoner.from_dataset, settings.data_dir / "synthetic-dataset")
        contract = reasoner.reason(evidence)
        if groq_enabled and contract.citations:
            contract = await asyncio.to_thread(GroqContractClient(settings).explain, evidence, contract)
        response.contract_reasoning = ContractReasoningResult.model_validate(contract.model_dump())
    except Exception:
        _error(response, "contract", "contract_reasoning_failed", "Contract reasoning could not be completed.")
        _record_agent(response, "contract", "failed")
    else:
        _record_agent(response, "contract", "success")

    try:
        fraud = analyze_fraud(evidence)
        if groq_enabled:
            await asyncio.to_thread(add_text_signal, evidence, fraud, settings)
        response.fraud = FraudAnalysisResult.model_validate(fraud.model_dump())
    except Exception:
        _error(response, "fraud", "fraud_analysis_failed", "Fraud analysis could not be completed.")
        _record_agent(response, "fraud", "failed")
    else:
        _record_agent(response, "fraud", "success")

    contract, fraud = response.contract_reasoning, response.fraud
    if reasoner is None or contract is None or fraud is None:
        return finish()

    try:
        grounded = _contract_evidence(reasoner, contract)
        evidence = adapt_evidence(claim, [*response.evidence, *grounded], document_categories=categories)
    except ValueError:
        _error(response, "evidence_adaptation", "invalid_contract_evidence", "Contract evidence could not be assembled.", recoverable=False)
        return finish()

    try:
        audit_input = ConsistencyAuditInput(evidence_store=evidence, contract_reasoning=contract, fraud_analysis=fraud)
        audit = await asyncio.to_thread(audit_consistency, audit_input, settings)
        if _extraction_incomplete(response):
            issue = AuditIssue(
                code="extraction_incomplete", severity="ambiguity",
                description="Some declared claim material could not be analyzed.",
            )
            audit.issue_details.append(issue)
            audit.consistency.issues.append(issue.description)
            if audit.consistency.status == "consistent":
                audit.consistency.status = "ambiguous"
            audit.requires_review = True
        response.consistency = ConsistencyAuditResult.model_validate(audit.model_dump())
    except Exception:
        _error(response, "consistency", "consistency_audit_failed", "Consistency auditing could not be completed.")
        _record_agent(response, "consistency", "failed")
        return finish()
    _record_agent(response, "consistency", "success")

    try:
        store = ArbitrationEvidenceStore.from_steps(evidence, contract, fraud, response.consistency)
        response.evidence_store = validate_store(store, settings.contracts_dir / "evidence-store.schema.json", reasoner.index)
    except CitationInvalid:
        _error(response, "citation_validation", "citation_invalid", "Upstream citations could not be verified.", recoverable=False)
        return finish()
    except ValueError:
        _error(response, "evidence_store", "invalid_evidence_store", "The EvidenceStore failed validation.", recoverable=False)
        return finish()

    try:
        decision = await asyncio.to_thread(arbitrate, store, settings)
        response.decision = validate_decision(decision, store)
    except CitationInvalid:
        _error(response, "citation_validation", "citation_invalid", "Decision citations could not be verified.", recoverable=False)
        _record_agent(response, "arbitration", "failed")
        return finish()
    except Exception:
        _error(response, "arbitration", "arbitration_failed", "A valid arbitration decision could not be produced.")
        _record_agent(response, "arbitration", "failed")
        return finish()
    _record_agent(response, "arbitration", "success")

    if generate_letter:
        try:
            letter = await asyncio.to_thread(draft_letter, response.decision, settings)
            response.letter = OutputLetter.model_validate(letter.model_dump())
        except Exception:
            _error(response, "letter", "letter_generation_failed", "A draft letter could not be generated.")
            _record_agent(response, "letter", "failed")
        else:
            _record_agent(response, "letter", "success")
    return finish()


async def _process_attachment(
    attachment: PreparedAttachment, classifier: AttachmentClassificationAgent | None,
    gemini_code: str | None, document: DocumentAgent, vision: VisionAgent,
    response: ClaimProcessingResponse, categories: dict[str, SemanticCategory],
) -> None:
    ref = attachment.source_ref
    result = AttachmentProcessingResult(source_ref=ref, technical_format=attachment.classification.file_format, status="failed")
    response.attachments.append(result)
    try:
        content = await asyncio.to_thread(prepare_attachment, attachment)
    except AttachmentPreparationError as exc:
        _error(response, "preparation", exc.code, "Attachment content could not be prepared.", ref)
        return
    except Exception:
        _error(response, "preparation", "attachment_preparation_failed", "Attachment content could not be prepared.", ref)
        return

    classification = None
    if classifier is not None:
        try:
            classification = await asyncio.to_thread(classifier.classify, attachment, prepared_content=content)
        except Exception:
            gemini_code = "classification_failed"
        else:
            if classification.source_ref != ref:
                gemini_code = "source_reference_mismatch"
                classification = None
            elif classification.status == "failed":
                gemini_code = classification.error_code or "classification_failed"
                classification = None
    if classification is None:
        _error(response, "semantic_classification", gemini_code or "classification_failed", "Semantic classification could not be completed.", ref)
        if gemini_code in _FALLBACK_CODES:
            classification = _local_classification(content)
        result.classification_method = "local" if classification is not None else None
    else:
        result.classification_method = "gemini"
    _record_agent(
        response, "semantic_classification",
        "failed" if classification is None else "partial" if result.classification_method == "local" else "success", ref,
    )
    if classification is None:
        return

    result.category = classification.category
    if classification.category not in _DOCUMENTS and classification.category != SemanticCategory.VEHICLE_PHOTO:
        result.status = "skipped"
        if classification.category == SemanticCategory.OTHER:
            result.routing = "skipped"
        else:
            _error(response, "routing", "unsupported_attachment_category", "Attachment requires a supported semantic category.", ref)
        return

    evidence: list[Evidence] = []
    if classification.category in _DOCUMENTS:
        result.routing = "document"
        try:
            extracted = await asyncio.to_thread(document.extract, attachment, classification, prepared_content=content)
            evidence = extracted.evidence
            result.status = extracted.status
            categories[ref] = classification.category
            for error in extracted.errors:
                _error(response, error.stage, error.code, error.message, ref)
        except Exception:
            _error(response, "document", "document_extraction_failed", "Document evidence could not be extracted.", ref)
    else:
        result.routing = "vision"
        try:
            vision_result = await vision.analyze(attachment, classification, prepared_content=content)
            evidence = vision_result.evidence
            result.status = vision_result.status
            if result.status == "success":
                result.detection_count = len(evidence)
            for error in vision_result.errors:
                _error(response, error.stage, error.code, error.message, ref)
        except Exception:
            _error(response, "vision", "vision_processing_failed", "Image evidence could not be extracted.", ref)
    response.evidence.extend(evidence)
    result.evidence_ids = [item.evidence_id for item in evidence]
    _record_agent(response, result.routing, result.status, ref, evidence)


def _local_classification(content: PreparedContent) -> ClassificationResult | None:
    if content.source_format != "txt" or not content.text_content:
        return None
    title = next((line.strip() for line in content.text_content.splitlines() if line.strip()), "")
    if _ESTIMATE_TITLE.fullmatch(title):
        category = SemanticCategory.REPAIR_ESTIMATE
    elif _INVOICE_TITLE.fullmatch(title):
        category = SemanticCategory.INVOICE
    else:
        return None
    return ClassificationResult(
        source_ref=content.source_ref, status="success", category=category,
        confidence=1.0, reason="The document explicitly identifies its category in its title.",
    )


def _contract_evidence(reasoner: ContractReasoner, contract: ContractReasoningResult) -> list[Evidence]:
    evidence = []
    policy = reasoner.policies.get(contract.policy_id) if contract.policy_id else None
    if policy is not None:
        evidence.append(Evidence(
            evidence_id="ev-contract-policy", source_type="contract",
            source_ref=f"policies.json#{policy.policy_id}", claim=f"The policy catalog contains {policy.policy_id}.",
            confidence=1.0, attributes=policy.model_dump(mode="json"),
        ))
    for citation in contract.citations:
        clause = reasoner.index.clauses.get(citation.clause_id)
        if clause is not None:
            evidence.append(Evidence(
                evidence_id=f"ev-contract-{clause.clause_id.lower()}", source_type="contract",
                source_ref=f"{CONTRACT_FILENAME}#{clause.clause_id}", claim=clause.text, confidence=1.0,
                attributes={"clause_id": clause.clause_id, "title": clause.title},
            ))
    return evidence


def _extraction_incomplete(response: ClaimProcessingResponse) -> bool:
    return any(item.agent == "form" and item.status == "failed" for item in response.agents) or any(
        item.status in {"partial", "failed"} or item.routing == "review" for item in response.attachments
    )


def _error(
    response: ClaimProcessingResponse, stage: str, code: str, message: str,
    source_ref: str | None = None, *, recoverable: bool = True,
) -> None:
    response.errors.append(ProcessingError(
        stage=stage, code=code, message=message, source_ref=source_ref, recoverable=recoverable,
    ))


def _record_agent(
    response: ClaimProcessingResponse, agent: str, status: ItemStatus, source_ref: str | None = None,
    evidence: list[Evidence] | None = None,
) -> None:
    response.agents.append(AgentProcessingResult(
        agent=agent, status=status, source_ref=source_ref,
        evidence_ids=[item.evidence_id for item in evidence or []],
    ))
