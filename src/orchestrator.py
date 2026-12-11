"""Entry point for loading and validating an automobile claim."""

import argparse
import json
import mimetypes
import sys
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from litellm.exceptions import APIError
from litellm.llms.vertex_ai.common_utils import VertexAIError
from pydantic import ValidationError

from src.llm.aggregator import EvidenceAggregator
from src.llm.judger import ClaimJudger
from src.llm.text_provider import TextAnalyzer
from src.llm.visual_provider import (
    SUPPORTED_IMAGE_TYPES,
    ImageAnalyzer,
)
from src.schemas import (
    Claim,
    ClaimAttachment,
    Evidence,
    EvidenceCandidate,
    SourceType,
)

TEXT_FILE_SUFFIXES = {".txt", ".json", ".md", ".csv"}
ENABLE_IMAGE_ANALYSIS = True


@dataclass(frozen=True)
class AnalysisJob:
    modality: Literal["text", "image"]
    source_type: SourceType
    source_ref: str
    payload: str | Path


@dataclass(frozen=True)
class ClaimIssue:
    code: str
    message: str
    source_ref: str | None = None


class ClaimProcessingError(Exception):
    def __init__(self, issues: list[ClaimIssue]) -> None:
        self.issues = issues
        super().__init__("; ".join(issue.message for issue in issues))


# TODO:
# ERRORS:
# invalid_input: incomplete folder or type of file not supported ;
# low_quality: image, audio or unusable document ;
# extraction_failed: partial or check extraction ;
# citation_invalid: missing evidence absent from the EvidenceStore ;
# needs_human_review: ambiguity, risk rise or insufficient confidence.

# TODO: Add ArbiterAnalyzer after EvidenceStore generation is stable.
# TODO: ALSO SIMPLIFY THE MAIN INTO SEPERATE SMALL FUNCTIONS


def validate_evidence_candidates(
    candidates: list[EvidenceCandidate],
    source_type: SourceType,
    source_ref: str,
) -> list[Evidence]:
    """Validate analyzer-provided IDs, types, and source references."""
    if not source_ref:
        raise ValueError("A source reference is required.")

    evidences = []
    evidence_ids = set()
    for candidate in candidates:
        if candidate.source_type != source_type:
            raise ValueError(
                f"Evidence source type {candidate.source_type!r} does not "
                f"match the provided source type {source_type!r}."
            )
        valid_id_prefixes = (
            ("ev-contract-", "ev-policy-")
            if source_type == "contract"
            else (f"ev-{source_type}-",)
        )
        if not candidate.evidence_id.startswith(valid_id_prefixes):
            raise ValueError(
                f"Evidence ID {candidate.evidence_id!r} does not match "
                f"source type {source_type!r}."
            )
        if candidate.evidence_id in evidence_ids:
            raise ValueError(
                f"Duplicate evidence ID {candidate.evidence_id!r}."
            )
        if not (
            candidate.source_ref == source_ref
            or candidate.source_ref.startswith(f"{source_ref}#")
        ):
            raise ValueError(
                f"Evidence source {candidate.source_ref!r} does not match "
                f"the provided source {source_ref!r}."
            )

        evidence_ids.add(candidate.evidence_id)
        evidences.append(
            Evidence(
                evidence_id=candidate.evidence_id,
                source_type=candidate.source_type,
                source_ref=candidate.source_ref,
                claim=candidate.claim,
                confidence=candidate.confidence,
                attributes=candidate.attributes,
            )
        )

    return evidences


def validate_evidence_candidate(
    candidate: EvidenceCandidate,
    source_type: SourceType,
    source_ref: str,
) -> Evidence:
    """Validate one analyzer-provided candidate and its source anchor."""
    return validate_evidence_candidates(
        [candidate], source_type, source_ref
    )[0]


def aggregate_and_write_evidence_store(
    aggregator: EvidenceAggregator,
    claim: Claim,
    evidences: list[Evidence],
    output_path: Path | None = None,
) -> Path:
    """Assess a collected evidence set and write its EvidenceStore file."""
    assessment = aggregator.aggregate(claim, evidences)
    return aggregator.build_evidence_store_file(assessment, output_path)


def load_synthetic_attachments(
    references: object,
    attachment_dir: Path,
    allowed_root: Path,
) -> tuple[list[ClaimAttachment], list[tuple[dict, Path, bytes]]]:
    """Load attachment files referenced by one synthetic claim record."""
    if not isinstance(references, list):
        raise ValueError("Each synthetic claim must have an attachments list.")

    attachments = []
    loaded = []
    for reference in references:
        if not isinstance(reference, str) or not reference:
            raise ValueError("Synthetic attachment paths must be non-empty strings.")

        path = (attachment_dir / reference).resolve()
        try:
            path.relative_to(allowed_root.resolve())
        except ValueError as error:
            raise ValueError(
                f"Synthetic attachment path escapes its allowed root: {reference}"
            ) from error

        suffix = path.suffix.lower()
        if suffix in {".png", ".jpg", ".jpeg", ".svg", ".webp"}:
            source_type: SourceType = "image"
        elif suffix == ".json":
            source_type = "form"
        elif suffix in TEXT_FILE_SUFFIXES or suffix == ".pdf":
            source_type = "pdf"
        else:
            raise ValueError(
                f"Unsupported synthetic attachment type: {reference}"
            )

        attachments.append(ClaimAttachment(type=source_type, path=reference))
        loaded.append(({"path": path.name}, path, path.read_bytes()))

    return attachments, loaded


def build_claim_from_synthetic_record(
    synthetic_claim: dict,
    policy: dict,
    attachments: list[ClaimAttachment],
) -> Claim:
    """Map one synthetic dataset row into the claim model used downstream."""
    incident_data = synthetic_claim.get("incident")
    if not isinstance(incident_data, dict):
        raise ValueError("Each synthetic claim must have an incident object.")

    incident = {
        **incident_data,
        "location": incident_data.get("location"),
        "estimated_amount_eur": synthetic_claim.get("estimated_amount_eur"),
    }
    return Claim.model_validate(
        {
            "claim_id": synthetic_claim.get("claim_id"),
            "domain": "auto",
            "declared_at": synthetic_claim.get("declared_at"),
            "incident": incident,
            "policy": policy,
            "attachments": [attachment.model_dump() for attachment in attachments],
        }
    )


def analyze_text_jobs(
    analyzer: TextAnalyzer,
    jobs: list[AnalysisJob],
) -> list[Evidence]:
    """Analyze text sources concurrently; fail the claim if any source fails."""
    if not jobs:
        return []

    with ThreadPoolExecutor(max_workers=min(4, len(jobs))) as executor:
        pending = [
            (
                job,
                executor.submit(
                    analyzer.analyze,
                    job.payload,
                    job.source_ref,
                    source_type=job.source_type,
                ),
            )
            for job in jobs
        ]

        evidences = []
        issues = []
        for job, future in pending:
            try:
                candidate = future.result()
                if candidate is None:
                    continue
                evidences.append(
                    validate_evidence_candidate(
                        candidate, job.source_type, job.source_ref
                    )
                )
            except Exception as error:
                status_code = getattr(error, "status_code", None)
                details = f"{status_code} {error}" if status_code else str(error)
                issues.append(
                    ClaimIssue("extraction_failed", details, job.source_ref)
                )

    if issues:
        raise ClaimProcessingError(issues)
    return evidences


def analyze_image_jobs(
    analyzer: ImageAnalyzer,
    jobs: list[AnalysisJob],
) -> list[Evidence]:
    """Analyze image attachments concurrently and keep valid results."""
    if not jobs:
        return []

    with ThreadPoolExecutor(max_workers=min(4, len(jobs))) as executor:
        futures = []
        for job in jobs:
            if not isinstance(job.payload, Path):
                raise TypeError("Image analysis requires a filesystem path.")
            futures.append(
                executor.submit(
                    analyzer.analyze,
                    job.payload,
                    job.source_ref,
                    source_type=job.source_type,
                )
            )

        evidences = []
        issues = []
        for job, future in zip(jobs, futures, strict=True):
            result = resolve_analysis_result(job, future)
            if result is not None:
                if isinstance(result, ClaimIssue):
                    issues.append(result)
                else:
                    _, validated_evidences = result
                    evidences.extend(validated_evidences)

    if issues:
        raise ClaimProcessingError(issues)
    return evidences


def resolve_analysis_result(
    job: AnalysisJob,
    future: Future[list[EvidenceCandidate]],
) -> tuple[list[EvidenceCandidate], list[Evidence]] | ClaimIssue:
    """Return validated results or the source's extraction error."""
    try:
        candidates = future.result()
        evidences = validate_evidence_candidates(
            candidates, job.source_type, job.source_ref
        )
    except Exception as error:
        status_code = getattr(error, "status_code", None)
        details = f"{status_code} {error}" if status_code else str(error)
        return ClaimIssue("extraction_failed", details, job.source_ref)

    return candidates, evidences


def _parse_cmd_args(project_root: Path) -> argparse.Namespace:
    """"""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--evidence-store-schema",
        "--evidence_store_schema",
        dest="evidence_store_schema",
        type=Path,
        default=project_root / "contracts" / "evidence-store.schema.json",
        help="Path to the EvidenceStore JSON Schema "
        "(default: contracts/evidence-store.schema.json).",
    )
    parser.add_argument(
        "--dataset-path",
        "--dataset_path",
        dest="dataset_path",
        type=Path,
        default=project_root / "data" / "synthetic-dataset",
        help="Path to the synthetic dataset directory "
        "(default: data/synthetic-dataset).",
    )
    parser.add_argument(
        "--output-dir",
        "--output_dir",
        type=Path,
        default=project_root / "data" / "output",
        help="Directory for EvidenceStore, decision, and error files "
        "(default: data/output).",
    )
    parser.add_argument(
        "--claim-id",
        type=str,
        required=True,
        help="Process only the claim with this ID.",
    )
    args = parser.parse_args()
    return args


def write_claim_error(
    error_path: Path,
    claim_index: int,
    claim_id: str | None,
    issues: list[ClaimIssue],
    previous_errors: list[dict],
) -> None:
    """Upsert a failed claim record and persist the error list."""
    previous_errors[:] = [
        error for error in previous_errors if error.get("claim_id") != claim_id
    ]
    error_record = {
        "claim_id": claim_id,
        "claim_index": claim_index,
        "status": "error",
        "errors": [
            {
                "code": issue.code,
                "source_ref": issue.source_ref,
                "message": issue.message,
            }
            for issue in issues
        ],
    }
    previous_errors.append(error_record)
    error_path.parent.mkdir(parents=True, exist_ok=True)
    error_path.write_text(
        json.dumps(previous_errors, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def relative_error_message(message: str, project_root: Path) -> str:
    """Hide machine-specific parents while keeping paths under the project."""
    root = str(project_root.resolve())
    return (
        message.replace(f"{root}/", f"{project_root.name}/")
        .replace(f"{root}\\", f"{project_root.name}/")
        .replace(root, project_root.name)
    )


def process_claim(
    synthetic_claim: object,
    policies_data: list,
    attachment_dir: Path,
    allowed_attachment_root: Path,
    output_dir: Path,
    text_analyzer: TextAnalyzer | None,
    image_analyzer: ImageAnalyzer | None,
    aggregator: EvidenceAggregator | None,
    judger: ClaimJudger | None,
) -> None:
    """Run all processing stages for one claim; raise on claim-level failure."""
    if not isinstance(synthetic_claim, dict):
        raise ValueError("Each synthetic claim must be a JSON object.")

    claim_id = synthetic_claim.get("claim_id")
    if not isinstance(claim_id, str) or not claim_id:
        raise ValueError("Each synthetic claim must have a claim_id.")

    policy_id = synthetic_claim.get("policy_id")
    if not isinstance(policy_id, str) or not policy_id:
        raise ValueError(f"Synthetic claim {claim_id!r} must have a policy_id.")

    policy = next(
        (
            item
            for item in policies_data
            if isinstance(item, dict) and item.get("policy_id") == policy_id
        ),
        None,
    )
    if policy is None:
        raise ValueError(
            f"No policy found for policy_id {policy_id!r} on claim {claim_id!r}."
        )

    claim_attachments, loaded_attachments = load_synthetic_attachments(
        synthetic_claim.get("attachments"),
        attachment_dir,
        allowed_attachment_root,
    )
    claim = build_claim_from_synthetic_record(
        synthetic_claim, policy, claim_attachments
    )
    print(claim_id)

    if text_analyzer is None:
        raise ClaimProcessingError(
            [ClaimIssue("extraction_failed", "Text analyzer is unavailable.")]
        )
    if aggregator is None:
        raise ClaimProcessingError(
            [ClaimIssue("aggregation_failed", "Evidence aggregator is unavailable.")]
        )
    if judger is None:
        raise ClaimProcessingError(
            [ClaimIssue("adjudication_failed", "Claim judger is unavailable.")]
        )

    analysis_jobs = [
        AnalysisJob(
            modality="text",
            source_type="contract",
            source_ref=policy_id,
            payload=json.dumps(policy, ensure_ascii=False, indent=2),
        )
    ]
    image_jobs = []
    for attachment, (loaded_metadata, path, content) in zip(
        claim.attachments, loaded_attachments, strict=True
    ):
        source_ref = loaded_metadata["path"]
        if attachment.type == "image":
            if image_analyzer is None:
                raise ClaimProcessingError(
                    [ClaimIssue(
                        "extraction_failed",
                        "Image analyzer is unavailable.",
                        source_ref,
                    )]
                )
            mime_type, _ = mimetypes.guess_type(path.name)
            if mime_type not in SUPPORTED_IMAGE_TYPES:
                raise ClaimProcessingError(
                    [ClaimIssue(
                        "low_quality", "Unsupported image format.", source_ref
                    )]
                )
            image_jobs.append(
                AnalysisJob("image", attachment.type, source_ref, path)
            )
            continue

        if path.suffix.lower() == ".pdf":
            raise ClaimProcessingError(
                [ClaimIssue(
                    "extraction_failed",
                    "PDF text extraction is not supported.",
                    source_ref,
                )]
            )
        if path.suffix.lower() not in TEXT_FILE_SUFFIXES:
            raise ValueError(f"Unsupported attachment type: {source_ref}")

        try:
            attachment_text = content.decode("utf-8")
        except UnicodeDecodeError as error:
            raise ClaimProcessingError(
                [ClaimIssue("low_quality", str(error), source_ref)]
            ) from error
        analysis_jobs.append(
            AnalysisJob("text", attachment.type, source_ref, attachment_text)
        )

    analysis_jobs.append(
        AnalysisJob(
            modality="text",
            source_type="form",
            source_ref=f"claims.json#{claim_id}",
            payload=json.dumps(synthetic_claim, ensure_ascii=False, indent=2),
        )
    )
    collected_evidences = analyze_text_jobs(text_analyzer, analysis_jobs)
    if image_analyzer is not None:
        collected_evidences.extend(analyze_image_jobs(image_analyzer, image_jobs))

    try:
        output_path = aggregate_and_write_evidence_store(
            aggregator,
            claim,
            collected_evidences,
            output_dir / "evidence-store.json",
        )
    except (APIError, OSError, RuntimeError, ValueError, VertexAIError) as error:
        raise ClaimProcessingError(
            [ClaimIssue("aggregation_failed", str(error))]
        ) from error
    try:
        judger.judge_file(
            output_path,
            claim_id,
            output_dir / "decision.json",
        )
    except (APIError, OSError, RuntimeError, ValueError, VertexAIError) as error:
        code = (
            "citation_invalid"
            if "cited clauses that were not retrieved" in str(error)
            else "adjudication_failed"
        )
        raise ClaimProcessingError([ClaimIssue(code, str(error))]) from error


def main() -> None:
    """Load a claim, run available analyzers, and print their evidence."""
    project_root = Path(__file__).resolve().parents[1]

    # Load arguments
    args = _parse_cmd_args(project_root)
    load_dotenv(project_root / ".env")

    default_dataset_dir = (project_root / "data" / "synthetic-dataset").resolve()
    dataset_dir = args.dataset_path.resolve()
    claims_path = dataset_dir / "claims.json"
    policies_path = dataset_dir / "policies.json"
    attachment_dir = dataset_dir
    allowed_attachment_root = (
        project_root if dataset_dir == default_dataset_dir else dataset_dir
    )
    output_dir = args.output_dir.resolve()

    with claims_path.open(encoding="utf-8") as claims_file:
        claims_data = json.load(claims_file)

    with policies_path.open(encoding="utf-8") as policies_file:
        policies_data = json.load(policies_file)

    # Checks may differ if its one claim, ill check later
    if not isinstance(policies_data, list):
        raise ValueError("Synthetic policies file must contain a JSON array.")

    if not isinstance(claims_data, list):
        raise ValueError("Synthetic claims file must contain a JSON array.")

    # Reuse analyzers and policy index across all claims in the dataset.
    try:
        text_analyzer: TextAnalyzer | None = TextAnalyzer()
    except ValueError as error:
        text_analyzer = None
        print(f"Text analyzer unavailable: {error}", file=sys.stderr)

    image_analyzer: ImageAnalyzer | None = None
    if ENABLE_IMAGE_ANALYSIS:
        try:
            image_analyzer = ImageAnalyzer()
        except ValueError as error:
            print(f"Image analyzer unavailable: {error}", file=sys.stderr)

    aggregator: EvidenceAggregator | None = None
    if text_analyzer is not None:
        try:
            aggregator = EvidenceAggregator()
        except (OSError, ValueError) as error:
            print(f"Evidence aggregator unavailable: {error}", file=sys.stderr)

    judger: ClaimJudger | None = None
    if aggregator is not None:
        try:
            judger = ClaimJudger(policy_index=aggregator.policy_index)
        except ValueError as error:
            print(f"Claim judger unavailable: {error}", file=sys.stderr)

    error_path = output_dir / "errors.json"
    indexed_claims = [
        (index, claim)
        for index, claim in enumerate(claims_data)
        if isinstance(claim, dict) and claim.get("claim_id") == args.claim_id
    ]
    if len(indexed_claims) != 1:
        raise ValueError(f"Expected one claim with ID {args.claim_id!r}.")

    error_path.parent.mkdir(parents=True, exist_ok=True)
    if error_path.exists():
        claim_errors = json.loads(error_path.read_text(encoding="utf-8"))
        if not isinstance(claim_errors, list) or not all(
            isinstance(error, dict) for error in claim_errors
        ):
            raise ValueError("Error file must contain a JSON array.")
    else:
        claim_errors = []
    claim_errors = [
        error for error in claim_errors if error.get("claim_id") != args.claim_id
    ]

    for claim_index, synthetic_claim in indexed_claims:
        raw_claim_id = (
            synthetic_claim.get("claim_id")
            if isinstance(synthetic_claim, dict)
            else None
        )
        claim_id = (
            raw_claim_id
            if isinstance(raw_claim_id, str) and raw_claim_id
            else None
        )
        try:
            process_claim(
                synthetic_claim,
                policies_data,
                attachment_dir,
                allowed_attachment_root,
                output_dir,
                text_analyzer,
                image_analyzer,
                aggregator,
                judger,
            )
        except ClaimProcessingError as error:
            issues = error.issues
        except (OSError, ValueError, ValidationError) as error:
            issues = [ClaimIssue("invalid_input", str(error))]
        except Exception as error:
            issues = [
                ClaimIssue("processing_failed", f"{type(error).__name__}: {error}")
            ]
        else:
            error_path.write_text(
                json.dumps(claim_errors, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            continue

        issues = [
            ClaimIssue(
                issue.code,
                relative_error_message(issue.message, project_root),
                (
                    relative_error_message(issue.source_ref, project_root)
                    if issue.source_ref
                    else None
                ),
            )
            for issue in issues
        ]
        write_claim_error(
            error_path, claim_index, claim_id, issues, claim_errors
        )
        for issue in issues:
            source = f" ({issue.source_ref})" if issue.source_ref else ""
            print(
                f"Claim {claim_id or f'#{claim_index + 1}'} skipped: "
                f"{issue.code}{source}: {issue.message}",
                file=sys.stderr,
            )
if __name__ == "__main__":
    main()

