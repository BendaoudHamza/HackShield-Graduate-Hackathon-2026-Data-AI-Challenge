"""Entry point for loading and validating an automobile claim."""

import argparse
import json
import sys
from concurrent.futures import Future
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from litellm.exceptions import APIError
from litellm.llms.vertex_ai.common_utils import VertexAIError

from src.llm.aggregator import EvidenceAggregator
from src.llm.text_provider import TextAnalyzer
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
    evidences: list[Evidence],
) -> Path:
    """Assess a collected evidence set and write its EvidenceStore file."""
    aggregator.evidences = evidences
    assessment = aggregator.aggregate()
    return aggregator.build_evidence_store_file(assessment)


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

    claim_data, loaded_attachments = load_claim_inputs(DEFAULT_MANIFEST)
    claim = Claim.model_validate(claim_data)

    dataset_dir = args.dataset_path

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

    # The synthetic policy is a contract source, so analyze it once for each
    # claim that references it and retain the policy ID as the source anchor.
    try:
        text_analyzer: TextAnalyzer | None = TextAnalyzer()
    except ValueError as error:
        text_analyzer = None
        print(f"Text analyzer unavailable: {error}", file=sys.stderr)

    aggregator: EvidenceAggregator | None = None
    if text_analyzer is not None:
        try:
            aggregator = EvidenceAggregator(claim, [])
        except (OSError, ValueError) as error:
            print(f"Evidence aggregator unavailable: {error}", file=sys.stderr)

    # ------------------------------- Loop over claims
    for synthetic_claim in claims_data:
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

        # DEBUG:
        print(claim_id)

        if text_analyzer is None:
            continue

        policy_ref = policy_id
        policy_text = json.dumps(policy, ensure_ascii=False, indent=2)
        collected_evidences: list[Evidence] = []
        try:
            candidate = text_analyzer.analyze(
                policy_text,
                policy_ref,
                source_type="contract",
            )
            evidence = (
                validate_evidence_candidate(candidate, "contract", policy_ref)
                if candidate is not None
                else None
            )
        except (APIError, OSError, UnicodeError, ValueError, VertexAIError) as error:
            status_code = getattr(error, "status_code", None)
            details = f"{status_code} {error}" if status_code else str(error)
            print(
                f"Contract analysis failed for {policy_ref}: {details}",
                file=sys.stderr,
            )
        else:
            if evidence is not None:
                collected_evidences.append(evidence)

        for attachment, (loaded_metadata, path, content) in zip(
            claim.attachments, loaded_attachments, strict=True
        ):
            # Check supported text types, (later add suport for pdf and so on if still time)
            if path.suffix.lower() not in TEXT_FILE_SUFFIXES:
                continue

            source_ref = loaded_metadata["path"]
            try:
                attachment_text = content.decode("utf-8")
                candidate = text_analyzer.analyze(
                    attachment_text,
                    source_ref,
                    source_type=attachment.type,
                )
                # to make sure the generated evidence formates match the pydantic model for evidences
                attachment_evidence = (
                    validate_evidence_candidate(
                        candidate, attachment.type, source_ref
                    )
                    if candidate is not None
                    else None
                )
            except ( APIError, OSError, UnicodeError, ValueError, VertexAIError ) as error:
                status_code = getattr(error, "status_code", None)
                details = f"{status_code} {error}" if status_code else str(error)
                print(
                    f"Text analysis failed for {source_ref}: {details}",
                    file=sys.stderr,
                )
                continue

            if attachment_evidence is not None:
                collected_evidences.append(attachment_evidence)

        # Get evidence for the claim form itself
        form_ref = "claim.json"
        form_text = json.dumps(claim_data, ensure_ascii=False, indent=2)
        try:
            form_candidate = text_analyzer.analyze(
                form_text,
                form_ref,
                source_type="form",
            )
            form_evidence = (
                validate_evidence_candidate(form_candidate, "form", form_ref)
                if form_candidate is not None
                else None
            )
        except (APIError, OSError, UnicodeError, ValueError, VertexAIError ) as error:
            status_code = getattr(error, "status_code", None)
            details = f"{status_code} {error}" if status_code else str(error)
            print(
                f"Form analysis failed for {form_ref}: {details}",
                file=sys.stderr,
            )
        else:
            if form_evidence is not None:
                collected_evidences.append(form_evidence)

        # print(f"\nCollected evidence for {claim_id}:")
        # print(
        #     json.dumps(
        #         [evidence.model_dump(mode="json") for evidence in collected_evidences],
        #         ensure_ascii=False,
        #         indent=2,
        #     )
        # )

        # Start aggregator to calculate the fraud and consistency and build evidence-store.json file

        if aggregator is not None:
            try:
                output_path = aggregate_and_write_evidence_store(
                    aggregator, collected_evidences
                )
            except (
                APIError, OSError, RuntimeError, ValueError, VertexAIError ) as error:
                status_code = getattr(error, "status_code", None)
                details = f"{status_code} {error}" if status_code else str(error)
                print(
                    "Evidence aggregation failed; EvidenceStore was not "
                    f"written: {details}",
                    file=sys.stderr,
                )
            else:
                print(f"EvidenceStore written: {output_path}")
        sys.exit(0)

    # analysis_jobs: list[AnalysisJob] = []
    # for attachment, (loaded_metadata, path, content) in zip(
    #     attachments, loaded_attachments, strict=True
    # ):
    #     source_ref = loaded_metadata["path"]
    #     if attachment.type == "image":
    #         if not ENABLE_IMAGE_ANALYSIS:
    #             print(
    #                 f"Skipping image {source_ref}: image analysis is "
    #                 "temporarily disabled.",
    #                 file=sys.stderr,
    #             )
    #             continue
    #         mime_type, _ = mimetypes.guess_type(path.name)
    #         if mime_type not in SUPPORTED_IMAGE_TYPES:
    #             print(
    #                 f"Skipping image {source_ref}: unsupported image format.",
    #                 file=sys.stderr,
    #             )
    #             continue
    #         analysis_jobs.append(
    #             AnalysisJob("image", attachment.type, source_ref, path)
    #         )
    #     elif path.suffix.lower() in TEXT_FILE_SUFFIXES:
    #         try:
    #             text = content.decode("utf-8")
    #         except UnicodeDecodeError as error:
    #             print(
    #                 f"Skipping attachment {source_ref}: text is not valid "
    #                 f"UTF-8 ({error}).",
    #                 file=sys.stderr,
    #             )
    #             continue
    #         analysis_jobs.append(
    #             AnalysisJob("text", attachment.type, source_ref, text)
    #         )
    #     else:
    #         print(
    #             f"Skipping attachment {source_ref}: no text extractor is "
    #             "configured for this file format.",
    #             file=sys.stderr,
    #         )

    # policy_text = json.dumps(
    #     claim.policy.model_dump(mode="json"),
    #     ensure_ascii=False,
    #     indent=2,
    # )
    # coverage_ref = claim.policy.coverage.strip().lower().replace(" ", "-")
    # policy_source_ref = f"{claim.policy.policy_id}#{coverage_ref}"
    # analysis_jobs.append(
    #     AnalysisJob("text", "contract", policy_source_ref, policy_text)
    # )

    # text_analyzer: TextAnalyzer | None = None
    # if any(job.modality == "text" for job in analysis_jobs):
    #     try:
    #         text_analyzer = TextAnalyzer()
    #     except ValueError as error:
    #         print(f"Text analyzer unavailable: {error}", file=sys.stderr)

    # image_analyzer: ImageAnalyzer | None = None
    # if any(job.modality == "image" for job in analysis_jobs):
    #     try:
    #         image_analyzer = ImageAnalyzer()
    #     except ValueError as error:
    #         print(f"Image analyzer unavailable: {error}", file=sys.stderr)

    # analysis_jobs = [
    #     job
    #     for job in analysis_jobs
    #     if (job.modality == "text" and text_analyzer is not None)
    #     or (job.modality == "image" and image_analyzer is not None)
    # ]
    # if not analysis_jobs:
    #     print("No claim sources can be analyzed with the configured API keys.")
    #     return

    # with ThreadPoolExecutor(max_workers=min(4, len(analysis_jobs))) as executor:
    #     collected_evidences: list[Evidence] = []
    #     analysis_succeeded = False
    #     futures = []
    #     for job in analysis_jobs:
    #         if job.modality == "text":
    #             if not isinstance(job.payload, str) or text_analyzer is None:
    #                 raise TypeError(
    #                     "Text analysis requires text and an analyzer."
    #                 )
    #             future = executor.submit(
    #                 text_analyzer.analyze,
    #                 job.payload,
    #                 job.source_ref,
    #                 source_type=job.source_type,
    #             )
    #         else:
    #             if not isinstance(job.payload, Path) or image_analyzer is None:
    #                 raise TypeError(
    #                     "Image analysis requires a path and an analyzer."
    #                 )
    #             future = executor.submit(
    #                 image_analyzer.analyze,
    #                 job.payload,
    #                 job.source_ref,
    #                 source_type=job.source_type,
    #             )
    #         futures.append(future)

    #     for job, future in zip(analysis_jobs, futures, strict=True):
    #         result = resolve_analysis_result(job, future)
    #         if result is None:
    #             continue
    #         candidates, evidences = result
    #         analysis_succeeded = True
    #         collected_evidences.extend(evidences)

    #         print(
    #             f"\n{job.modality.capitalize()} analyzer response: "
    #             f"{job.source_ref}"
    #         )
    #         print(
    #             json.dumps(
    #                 [candidate.model_dump() for candidate in candidates],
    #                 ensure_ascii=False,
    #                 indent=2,
    #             )
    #         )
    #         print("Evidence after orchestrator validation:")
    #         print(
    #             json.dumps(
    #                 [evidence.model_dump() for evidence in evidences],
    #                 ensure_ascii=False,
    #                 indent=2,
    #             )
    #         )

    # if not analysis_succeeded:
    #     print(
    #         "Evidence aggregation skipped because all analyzer jobs failed.",
    #         file=sys.stderr,
    #     )
    #     return

    # try:
    #     aggregator = EvidenceAggregator(
    #         claim,
    #         collected_evidences,
    #     )
    #     assessment = aggregator.aggregate()
    # except (
    #     APIError,
    #     OSError,
    #     RuntimeError,
    #     ValueError,
    #     VertexAIError,
    # ) as error:
    #     status_code = getattr(error, "status_code", None)
    #     details = f"{status_code} {error}" if status_code else str(error)
    #     print(
    #         f"Evidence aggregation failed; no EvidenceStore was written: "
    #         f"{details}",
    #         file=sys.stderr,
    #     )
    #     return

    # print("\nEvidence aggregation response:")
    # print(
    #     json.dumps(
    #         assessment.model_dump(mode="json"),
    #         ensure_ascii=False,
    #         indent=2,
    #     )
    # )
    # output_path = aggregator.build_evidence_store_file(assessment)

    # schema_path = args.evidence_store_schema
    # with schema_path.open(encoding="utf-8") as schema_file:
    #     schema = json.load(schema_file)
    # with output_path.open(encoding="utf-8") as store_file:
    #     store_data = json.load(store_file)
    # jsonschema.validate(instance=store_data, schema=schema)
    # print(f"EvidenceStore written and schema-validated: {output_path}")


if __name__ == "__main__":
    main()
