"""Entry point for loading and validating an automobile claim."""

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

from src.llm.aggregator import EvidenceAggregator
from src.llm.text_provider import TextAnalyzer
from src.llm.visual_provider import SUPPORTED_IMAGE_TYPES, ImageAnalyzer
from src.read_claim_inputs import DEFAULT_MANIFEST, load_claim_inputs
from src.schemas import Claim, Evidence, EvidenceCandidate, SourceType

TEXT_FILE_SUFFIXES = {".txt", ".json", ".md", ".csv"}
ENABLE_IMAGE_ANALYSIS = False


@dataclass(frozen=True)
class AnalysisJob:
    modality: Literal["text", "image"]
    source_type: SourceType
    source_ref: str
    payload: str | Path


# TODO: SPAWM THE TWO SPECIFIC MOALITIES MODELS EACH ONE INVISTIGATE ITS TARGET
# - COMBINE THEIR EVIDENCES INTO THE ENGINE DECISION,
# - IF SOMETHING IS BLUR OR UNCLEAR: THE ENGINE DECIDE TO RUN SECOND PASS ON THE SPECIFIC TARGET
# - AFTER THE ENGINE IS SURE ITS CONSTRUCT THE EXPECTED FORMATE RESPONSE.
# NOTE: ANOTHER DESIGN IS TO RUN VISUAL ANALYIS AND THEN FEED IT TO THE TEXT CLAIM ANALYIS
#   OR THE REVERSE BUT THAT MAY RESULT IN A BAD OR BIAS RESPONSES SINCE FEEDING AN CLAIM
#   TO THE MODEL MAKE IT HARD FOR HIM TO GO AGAINST IT.
# TODO: ADD LOCAL PROVIDER FALLBACK LATER
# TODO:Minimum Error States
# invalid_input: incomplete folder or type of file not supported ;
# low_quality: image, audio or unusable document ;
# extraction_failed: partial or check extraction ;
# citation_invalid: missing evidence absent from the EvidenceStore ;
# needs_human_review: ambiguity, risk rise or insufficient confidence.

# TODO:
# ERRORS:
# invalid_input: incomplete folder or type of file not supported ;
# low_quality: image, audio or unusable document ;
# extraction_failed: partial or check extraction ;
# citation_invalid: missing evidence absent from the EvidenceStore ;
# needs_human_review: ambiguity, risk rise or insufficient confidence.

# TODO: Add ArbiterAnalyzer after EvidenceStore generation is stable.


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
        if not candidate.evidence_id.startswith(f"ev-{source_type}-"):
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


def resolve_analysis_result(
    job: AnalysisJob,
    future: Future[list[EvidenceCandidate]],
) -> tuple[list[EvidenceCandidate], list[Evidence]] | None:
    """Return one job's results, reporting expected provider/validation errors."""
    try:
        candidates = future.result()
        evidences = validate_evidence_candidates(
            candidates, job.source_type, job.source_ref
        )
    except (
        APIError,
        OSError,
        UnicodeError,
        ValueError,
        VertexAIError,
    ) as error:
        status_code = getattr(error, "status_code", None)
        details = f"{status_code} {error}" if status_code else str(error)
        print(
            f"{job.modality.capitalize()} analysis failed for "
            f"{job.source_ref}: {details}",
            file=sys.stderr,
        )
        return None

    return candidates, evidences


def main() -> None:
    """Load a claim, run available analyzers, and print their evidence."""
    project_root = Path(__file__).resolve().parents[1]
    load_dotenv(project_root / ".env")

    claim_data, loaded_attachments = load_claim_inputs(DEFAULT_MANIFEST)
    claim = Claim.model_validate(claim_data)

    attachments = claim.attachments

    analysis_jobs: list[AnalysisJob] = []
    for attachment, (loaded_metadata, path, content) in zip(
        attachments, loaded_attachments, strict=True
    ):
        source_ref = loaded_metadata["path"]
        if attachment.type == "image":
            if not ENABLE_IMAGE_ANALYSIS:
                print(
                    f"Skipping image {source_ref}: image analysis is "
                    "temporarily disabled.",
                    file=sys.stderr,
                )
                continue
            mime_type, _ = mimetypes.guess_type(path.name)
            if mime_type not in SUPPORTED_IMAGE_TYPES:
                print(
                    f"Skipping image {source_ref}: unsupported image format.",
                    file=sys.stderr,
                )
                continue
            analysis_jobs.append(
                AnalysisJob("image", attachment.type, source_ref, path)
            )
        elif path.suffix.lower() in TEXT_FILE_SUFFIXES:
            try:
                text = content.decode("utf-8")
            except UnicodeDecodeError as error:
                print(
                    f"Skipping attachment {source_ref}: text is not valid "
                    f"UTF-8 ({error}).",
                    file=sys.stderr,
                )
                continue
            analysis_jobs.append(
                AnalysisJob("text", attachment.type, source_ref, text)
            )
        else:
            print(
                f"Skipping attachment {source_ref}: no text extractor is "
                "configured for this file format.",
                file=sys.stderr,
            )

    if not analysis_jobs:
        print("No supported attachments to analyze.")
        return

    text_analyzer: TextAnalyzer | None = None
    if any(job.modality == "text" for job in analysis_jobs):
        try:
            text_analyzer = TextAnalyzer()
        except ValueError as error:
            print(f"Text analyzer unavailable: {error}", file=sys.stderr)

    image_analyzer: ImageAnalyzer | None = None
    if any(job.modality == "image" for job in analysis_jobs):
        try:
            image_analyzer = ImageAnalyzer()
        except ValueError as error:
            print(f"Image analyzer unavailable: {error}", file=sys.stderr)

    analysis_jobs = [
        job
        for job in analysis_jobs
        if (job.modality == "text" and text_analyzer is not None)
        or (job.modality == "image" and image_analyzer is not None)
    ]
    if not analysis_jobs:
        print("No attachments can be analyzed with the configured API keys.")
        return

    with ThreadPoolExecutor(max_workers=min(4, len(analysis_jobs))) as executor:
        collected_evidences: list[Evidence] = []
        analysis_succeeded = False
        futures = []
        for job in analysis_jobs:
            if job.modality == "text":
                if not isinstance(job.payload, str) or text_analyzer is None:
                    raise TypeError(
                        "Text analysis requires text and an analyzer."
                    )
                future = executor.submit(
                    text_analyzer.analyze,
                    job.payload,
                    job.source_ref,
                    source_type=job.source_type,
                )
            else:
                if not isinstance(job.payload, Path) or image_analyzer is None:
                    raise TypeError(
                        "Image analysis requires a path and an analyzer."
                    )
                future = executor.submit(
                    image_analyzer.analyze,
                    job.payload,
                    job.source_ref,
                    source_type=job.source_type,
                )
            futures.append(future)

        for job, future in zip(analysis_jobs, futures, strict=True):
            result = resolve_analysis_result(job, future)
            if result is None:
                continue
            candidates, evidences = result
            analysis_succeeded = True
            collected_evidences.extend(evidences)

            print(
                f"\n{job.modality.capitalize()} analyzer response: "
                f"{job.source_ref}"
            )
            print(
                json.dumps(
                    [candidate.model_dump() for candidate in candidates],
                    ensure_ascii=False,
                    indent=2,
                )
            )
            print("Evidence after orchestrator validation:")
            print(
                json.dumps(
                    [evidence.model_dump() for evidence in evidences],
                    ensure_ascii=False,
                    indent=2,
                )
            )

    if not analysis_succeeded:
        print(
            "Evidence aggregation skipped because all analyzer jobs failed.",
            file=sys.stderr,
        )
        return

    try:
        aggregator = EvidenceAggregator(
            claim,
            collected_evidences,
        )
        assessment = aggregator.aggregate()
    except (APIError, OSError, RuntimeError, ValueError, VertexAIError) as error:
        status_code = getattr(error, "status_code", None)
        details = f"{status_code} {error}" if status_code else str(error)
        print(
            f"Evidence aggregation failed; no EvidenceStore was written: "
            f"{details}",
            file=sys.stderr,
        )
        return

    print("\nEvidence aggregation response:")
    print(
        json.dumps(
            assessment.model_dump(mode="json"),
            ensure_ascii=False,
            indent=2,
        )
    )
    output_path = aggregator.build_evidence_store_file(assessment)
    print(f"EvidenceStore written to: {output_path}")


if __name__ == "__main__":
    main()
