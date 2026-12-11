"""Task 04: orchestrator and EvidenceStore assembly.

Run from the command line: ``python -m vericlaim.pipeline data/synthetic-dataset/claims.json``.
"""

from vericlaim.pipeline.orchestrator import (
    IMAGE_AGENT_SKIPPED,
    Extractor,
    Orchestrator,
    default_extractors,
    process_claim,
    process_file,
)
from vericlaim.pipeline.output import OutputError, OutputPaths, save_decision, save_result, save_results
from vericlaim.pipeline.store import (
    CONSISTENCY_NOT_ASSESSED,
    FRAUD_NOT_ASSESSED,
    PROVISIONAL_FRAUD_SCORE,
    is_provisional,
)

__all__ = [
    "CONSISTENCY_NOT_ASSESSED",
    "FRAUD_NOT_ASSESSED",
    "IMAGE_AGENT_SKIPPED",
    "PROVISIONAL_FRAUD_SCORE",
    "Extractor",
    "Orchestrator",
    "OutputError",
    "OutputPaths",
    "default_extractors",
    "is_provisional",
    "process_claim",
    "process_file",
    "save_decision",
    "save_result",
    "save_results",
]
