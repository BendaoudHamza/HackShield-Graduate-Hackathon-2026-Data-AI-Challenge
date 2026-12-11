"""Shared vocabularies used across the pipeline.

The kit uses two label vocabularies (expected-results.json vs RESULTS_EXPECTATIONS.md).
We normalise on the expected-results.json one; see docs/DECISIONS.md (D-02).
"""

from __future__ import annotations

from typing import Literal

CoverageDecision = Literal["covered", "not_covered", "undetermined"]
Route = Literal["automatic", "human_review", "fraud_review"]
FraudRisk = Literal["low", "medium", "high", "unknown"]

# Error states required by ARCHITECTURE.md.
ErrorState = Literal[
    "invalid_input",
    "low_quality",
    "extraction_failed",
    "citation_invalid",
    "needs_human_review",
]

SourceType = Literal["form", "image", "pdf", "audio", "contract"]

# How a piece of evidence was produced. Shown to reviewers so nobody mistakes
# an SVG annotation read for computer vision (docs/DECISIONS.md D-05).
ExtractionMethod = Literal[
    "form_field",
    "policy_record",
    "text_parse",
    "pdf_text",
    "ocr",
    "svg_annotation",
    "vision_model",
    "retrieval",
    "rule",
    "llm",
]

# File type detected from content (magic bytes / parsing), not from the claimed type.
DetectedType = Literal["svg", "raster", "pdf_text", "pdf_scanned", "text", "unknown"]

StageStatus = Literal["ok", "degraded", "failed", "skipped"]

EVIDENCE_ID_PATTERN = r"^ev-[a-z0-9-]+$"
CLAUSE_ID_PATTERN = r"^C-\d{2}$"
