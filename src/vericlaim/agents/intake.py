"""Intake validation and zero-shot-style TF-IDF prototype domain classifier."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from vericlaim.schemas import ClaimInput, ErrorState, PolicyInput

_DOMAIN_PROTOTYPES: dict[str, str] = {
    "auto": (
        "automobile vehicle car bumper door fender windshield tire collision parking "
        "accident mechanical failure engine headlight mirror repair garage auto estimate "
        "damage incident overnight policyholder auto-standard auto-premium auto-basic"
    ),
    "home": (
        "home house apartment roof pipe water leak flood fire kitchen ceiling wall "
        "plumbing burglary residence homeowner"
    ),
    "health": (
        "hospital medical doctor clinic surgery prescription dental pharmacy illness "
        "diagnosis patient health insurance treatment"
    ),
    "liability": (
        "bodily injury legal claim negligence public liability premises pedestrian "
        "professional indemnity defamation"
    ),
}

_VECTORIZER = TfidfVectorizer(ngram_range=(1, 2), lowercase=True)
_PROTO_LABELS = list(_DOMAIN_PROTOTYPES.keys())
_PROTO_MATRIX = _VECTORIZER.fit_transform([_DOMAIN_PROTOTYPES[k] for k in _PROTO_LABELS])


@dataclass
class IntakeReport:
    valid: bool
    predicted_domain: str
    domain_confidence: float
    errors: list[ErrorState]
    issues: list[str]


def classify_claim_domain(claim: ClaimInput, policy: PolicyInput | None = None) -> tuple[str, float]:
    """Classify claim domain using deterministic TF-IDF cosine similarity against domain prototypes."""
    text = " ".join(
        [
            claim.domain,
            claim.incident.type,
            claim.incident.description,
            claim.incident.location or "",
            policy.product if policy else "",
            " ".join(a.path for a in claim.normalized_attachments()),
        ]
    )
    vec = _VECTORIZER.transform([text])
    sims = cosine_similarity(vec, _PROTO_MATRIX)[0]
    best_idx = int(sims.argmax())
    best_domain = _PROTO_LABELS[best_idx]
    best_score = float(sims[best_idx])
    auto_idx = _PROTO_LABELS.index("auto")
    auto_score = float(sims[auto_idx])

    # Explicit non-auto domain override when declared explicitly
    declared_dom = claim.domain.strip().lower()
    if declared_dom in {"home", "health", "liability"}:
        return declared_dom, max(0.85, best_score)
    if declared_dom == "auto" and (best_domain == "auto" or (best_score - auto_score) < 0.12):
        return "auto", round(min(0.99, max(0.65, auto_score + 0.55)), 4)
    return best_domain, round(min(0.99, max(0.5, best_score + 0.45)), 4)


def validate_intake(
    claim: ClaimInput,
    policy: PolicyInput | None,
    base_dir: Path | None = None,
) -> IntakeReport:
    """Validate incoming claim schema semantics, domain, dates, amounts, and policy linkage."""
    issues: list[str] = []
    errors: list[ErrorState] = []

    predicted_domain, domain_conf = classify_claim_domain(claim, policy=policy)

    if claim.domain.strip().lower() != "auto" or predicted_domain != "auto":
        errors.append(ErrorState.INVALID_INPUT)
        issues.append(
            f"Unsupported claim domain '{claim.domain}' (classified as '{predicted_domain}', conf={domain_conf:.2f}); only 'auto' is supported."
        )

    try:
        date.fromisoformat(claim.incident.date)
    except ValueError:
        errors.append(ErrorState.INVALID_INPUT)
        issues.append(f"Invalid incident ISO date: '{claim.incident.date}'.")

    amount = claim.resolved_declared_amount()
    if amount is not None and amount < 0:
        errors.append(ErrorState.INVALID_INPUT)
        issues.append(f"Declared estimated amount must be non-negative (got {amount}).")

    if not claim.incident.description.strip():
        errors.append(ErrorState.INVALID_INPUT)
        issues.append("Incident description cannot be empty.")

    if policy is None:
        errors.append(ErrorState.INVALID_INPUT)
        issues.append(f"Referenced policy '{claim.policy_id}' could not be resolved.")

    if base_dir is not None:
        for att in claim.normalized_attachments():
            p = Path(att.path)
            resolved = p if p.is_absolute() else (base_dir / p)
            if not resolved.exists():
                # Missing attachment is recorded as extraction_failed/human_review rather than crashing intake
                issues.append(f"Attachment missing on disk: '{att.path}'.")

    valid = ErrorState.INVALID_INPUT not in errors
    return IntakeReport(
        valid=valid,
        predicted_domain=predicted_domain,
        domain_confidence=domain_conf,
        errors=list(dict.fromkeys(errors)),
        issues=issues,
    )
