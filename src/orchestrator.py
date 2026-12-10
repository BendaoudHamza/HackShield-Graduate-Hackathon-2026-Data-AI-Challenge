"""Entry point for loading and validating an automobile claim."""

import argparse
import json
import mimetypes
import sys
import time
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from litellm.exceptions import APIError
from litellm.llms.vertex_ai.common_utils import VertexAIError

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
) -> Path:
    """Assess a collected evidence set and write its EvidenceStore file."""
    assessment = aggregator.aggregate(claim, evidences)
    return aggregator.build_evidence_store_file(assessment)


def load_synthetic_attachments(
    references: object,
    dataset_dir: Path,
    project_root: Path,
) -> tuple[list[ClaimAttachment], list[tuple[dict, Path, bytes]]]:
    """Load attachment files referenced by one synthetic claim record."""
    if not isinstance(references, list):
        raise ValueError("Each synthetic claim must have an attachments list.")

    attachments = []
    loaded = []
    for reference in references:
        if not isinstance(reference, str) or not reference:
            raise ValueError("Synthetic attachment paths must be non-empty strings.")

        path = (dataset_dir / reference).resolve()
        try:
            path.relative_to(project_root.resolve())
        except ValueError as error:
            raise ValueError(
                f"Synthetic attachment path escapes the project: {reference}"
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
    """Analyze independent text sources concurrently and keep valid results."""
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
                    f"Text analysis failed for {job.source_ref}: {details}",
                    file=sys.stderr,
                )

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
        for job, future in zip(jobs, futures, strict=True):
            result = resolve_analysis_result(job, future)
            if result is not None:
                _, validated_evidences = result
                evidences.extend(validated_evidences)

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
    args = parser.parse_args()
    return args


def main() -> None:
    """Load a claim, run available analyzers, and print their evidence."""
    project_root = Path(__file__).resolve().parents[1]

    # Load arguments
    args = _parse_cmd_args(project_root)
    load_dotenv(project_root / ".env")

    dataset_dir = args.dataset_path.resolve()

    # TODO: ADD FLAGS FOR THOSE FILES ALSO SO THEY CAN PROVIDED EITHER WITH FLAG OR DEFAULT
    with (dataset_dir / "claims.json").open(encoding="utf-8") as claims_file:
        claims_data = json.load(claims_file)

    with (dataset_dir / "policies.json").open(
        encoding="utf-8"
    ) as policies_file:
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

    # ------------------------------- Loop over claims
    for claim_index, synthetic_claim in enumerate(claims_data):
        if not isinstance(synthetic_claim, dict):
            raise ValueError("Each synthetic claim must be a JSON object.")

        claim_id = synthetic_claim.get("claim_id")
        if not isinstance(claim_id, str) or not claim_id:
            raise ValueError("Each synthetic claim must have a claim_id.")

        policy_id = synthetic_claim.get("policy_id")
        if not isinstance(policy_id, str) or not policy_id:
            raise ValueError(
                f"Synthetic claim {claim_id!r} must have a policy_id."
            )
        
        # Extract policy text from policies file based on policy_id in claim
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
                f"No policy found for policy_id {policy_id!r} "
                f"on claim {claim_id!r}."
            )

        claim_attachments, loaded_attachments = load_synthetic_attachments(
            synthetic_claim.get("attachments"), dataset_dir, project_root
        )
        claim = build_claim_from_synthetic_record(
            synthetic_claim, policy, claim_attachments
        )

        # DEBUG:
        print(claim_id)

        if text_analyzer is None:
            continue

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
                    continue
                mime_type, _ = mimetypes.guess_type(path.name)
                if mime_type not in SUPPORTED_IMAGE_TYPES:
                    print(
                        f"Skipping image {source_ref}: unsupported image format.",
                        file=sys.stderr,
                    )
                    continue
                image_jobs.append(
                    AnalysisJob("image", attachment.type, source_ref, path)
                )
                continue

            if path.suffix.lower() not in TEXT_FILE_SUFFIXES:
                continue

            try:
                attachment_text = content.decode("utf-8")
            except UnicodeDecodeError as error:
                print(
                    f"Skipping attachment {source_ref}: text is not valid "
                    f"UTF-8 ({error}).",
                    file=sys.stderr,
                )
                continue
            analysis_jobs.append(
                AnalysisJob(
                    "text", attachment.type, source_ref, attachment_text
                )
            )

        form_ref = f"claims.json#{claim_id}"
        analysis_jobs.append(
            AnalysisJob(
                modality="text",
                source_type="form",
                source_ref=form_ref,
                payload=json.dumps(synthetic_claim, ensure_ascii=False, indent=2),
            )
        )
        # Analyze evidences as jobs on parallel
        collected_evidences = analyze_text_jobs(text_analyzer, analysis_jobs)
        if image_analyzer is not None:
            collected_evidences.extend(
                analyze_image_jobs(image_analyzer, image_jobs)
            )

        # Start aggregator to calculate the fraud and consistency and build evidence-store.json file
        if aggregator is not None:
            try:
                output_path = aggregate_and_write_evidence_store(
                    aggregator, claim, collected_evidences
                )
            except ( APIError, OSError, RuntimeError, ValueError, VertexAIError ) as error:
                status_code = getattr(error, "status_code", None)
                details = f"{status_code} {error}" if status_code else str(error)
                print(
                    "Evidence aggregation failed; EvidenceStore was not "
                    f"written: {details}",
                    file=sys.stderr,
                )
            else:
                print(f"EvidenceStore written: {output_path}")
                if judger is not None:
                    try:
                        decision_path = judger.judge_file(output_path, claim_id)
                    except (
                        APIError, OSError, RuntimeError, ValueError, VertexAIError) as error:
                        status_code = getattr(error, "status_code", None)
                        details = (
                            f"{status_code} {error}"
                            if status_code
                            else str(error)
                        )
                        print(
                            f"Claim arbitration failed: {details}",
                            file=sys.stderr,
                        )
                    else:
                        print(f"Claim decision written: {decision_path}")

        if claim_index < len(claims_data) - 1:
            time.sleep(3)




if __name__ == "__main__":
    main()


# add judger which judge the evidence-store
# add rag for policies against 'auto-poicy-synthetic file
# later accumulate the results to write them at once since claims > 1 
