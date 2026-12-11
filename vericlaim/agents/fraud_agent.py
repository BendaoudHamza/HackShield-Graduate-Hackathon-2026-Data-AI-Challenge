"""S6b - Fraud signal aggregator.

Reads ONLY the ``EvidenceStore`` and writes ``store.fraud``. The result is an explainable
hint for a human reviewer, never a verdict: every signal has a code, a weight, a neutral
one-line reason and the evidence ids it rests on. Weights are our own starting values
(not learned, not validated against real fraud data).

Signals and starting weights
----------------------------
    estimate_before_incident  0.35  estimate dated before the declared incident date
    amount_mismatch           0.35  declared / estimate total > 1.5
    severity_mismatch         0.20  description says "major", photo shows minor / moderate damage
    overnight_unwitnessed     0.10  description wording: overnight, no witness mentioned
    high_amount               0.10  declared amount above ``HIGH_AMOUNT_EUR``
    damage_not_visible        0.15  collision declared, no usable photo shows damage

Score
-----
    score = 1 - (1 - BASE_RISK) * prod(1 - w_i)         BASE_RISK = 0.05

Independent weak signals add up slowly and can never reach 1.0. The risk level is derived from
the score by the shared thresholds in ``schemas`` (low < 0.30 <= medium < 0.60 <= high).

Two rules that override the score
---------------------------------
1. Missing evidence is NOT fraud (clause C-03, case CLM-SYN-002). Signals are only ever built
   from evidence that exists, so a missing file cannot create one. When the estimate is
   missing, or photos were attached but none is usable, ``evidence_insufficient`` is set and
   ``risk_level`` is ``unknown`` (the score still reflects the evidence that is present).
2. An excluded claim is decided by the contract before any fraud review (case CLM-SYN-004).
   Its signals are kept for transparency but flagged ``informational=True`` and do not enter
   the score: the score stays at ``BASE_RISK`` (0.05), so the risk is always ``low``.
   Exclusion is read from ``ev-contract-coverage-assessment`` (``status == "excluded"``) when
   the contract agent has run; otherwise it is derived from the policy evidence with the same
   rules the contract agent uses. Exclusion wins over "insufficient evidence": the arbiter
   rejects an excluded claim before it looks at missing documents.

Wording: reasons are neutral and descriptive ("le devis est date du ..."). No accusation
vocabulary anywhere (checked by ``tests/test_fraud.py``).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from vericlaim.agents.consistency_agent import Facts, gather_facts
from vericlaim.schemas import EvidenceStore, FraudAssessment, Signal

__all__ = [
    "AMOUNT_RATIO_THRESHOLD",
    "BASE_RISK",
    "HIGH_AMOUNT_EUR",
    "SIGNAL_WEIGHTS",
    "aggregate",
    "combine",
]

BASE_RISK = 0.05
AMOUNT_RATIO_THRESHOLD = 1.5
HIGH_AMOUNT_EUR = 5000.0

#: Starting weights (BUILD_GUIDE S6b). Order = order of the signals in the output.
SIGNAL_WEIGHTS: dict[str, float] = {
    "estimate_before_incident": 0.35,
    "amount_mismatch": 0.35,
    "severity_mismatch": 0.20,
    "overnight_unwitnessed": 0.10,
    "high_amount": 0.10,
    "damage_not_visible": 0.15,
}

_SEVERITY_RANK = {"none": 0, "minor": 1, "moderate": 2, "major": 3}

# --------------------------------------------------------------------------- #
# Description wording (accent-free, lowercase input; see consistency_agent.fold)
# --------------------------------------------------------------------------- #

_MAJOR = re.compile(r"\b(major|majeur\w*|severe\w*|grave\w*|lourd\w*|heavy|total loss|perte totale|epave)\b")
_OVERNIGHT = re.compile(r"\b(overnight|during the night|at night|nuit|nocturne)\b")
_WITNESS = re.compile(r"\b(witness(?:es)?|temoins?)\b")
_NEGATION = re.compile(r"\b(no|not|without|non|pas|sans|aucun\w*|ni|never|jamais)\b")


def _mentions(pattern: re.Pattern[str], text: str) -> bool:
    """True when ``pattern`` occurs and is not negated within the 3 preceding words."""
    for m in pattern.finditer(text):
        before = text[: m.start()].split()[-3:]
        if not _NEGATION.search(" ".join(before)):
            return True
    return False


# --------------------------------------------------------------------------- #
# Exclusion / insufficiency
# --------------------------------------------------------------------------- #


def _is_excluded(store: EvidenceStore, f: Facts) -> bool:
    """Is the claim excluded by the contract (so fraud signals are informational only)?"""
    assessment = store.get("ev-contract-coverage-assessment")
    if assessment is not None and isinstance(assessment.attributes.get("status"), str):
        return assessment.attributes["status"] == "excluded"
    # Contract agent has not run: same exclusion rules, from the policy evidence.
    if f.in_period is False:
        return True
    if f.incident_type == "mechanical_failure":
        return f.covers is not True
    return f.incident_type is not None and f.covers is False


def _evidence_insufficient(f: Facts) -> bool:
    return f.estimate_missing or (f.images_attached and not f.images_usable)


# --------------------------------------------------------------------------- #
# Signal detection
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class _Hit:
    code: str
    reason: str
    evidence_ids: tuple[str, ...]


def _known(store: EvidenceStore, *ids: str | None) -> tuple[str, ...]:
    return tuple(i for i in dict.fromkeys(ids) if i and store.get(i) is not None)


def _detect(store: EvidenceStore, f: Facts) -> dict[str, _Hit]:
    hits: dict[str, _Hit] = {}

    if f.estimate_date and f.incident_date and f.estimate_date < f.incident_date:
        hits["estimate_before_incident"] = _Hit(
            "estimate_before_incident",
            f"Le devis est date du {f.estimate_date.isoformat()}, avant la date de sinistre "
            f"declaree ({f.incident_date.isoformat()}).",
            _known(store, "ev-pdf-estimate-date", f.incident_date_id),
        )

    if f.declared_amount is not None and f.estimate_amount and f.estimate_amount > 0:
        ratio = f.declared_amount / f.estimate_amount
        if ratio > AMOUNT_RATIO_THRESHOLD:
            hits["amount_mismatch"] = _Hit(
                "amount_mismatch",
                f"Le montant declare ({f.declared_amount:g} EUR) correspond a {ratio:.1f} fois le "
                f"total du devis ({f.estimate_amount:g} EUR).",
                _known(store, f.declared_amount_id, "ev-pdf-estimate-amount"),
            )

    if f.description and _mentions(_MAJOR, f.description) and f.damage_images:
        known = [_SEVERITY_RANK[s] for ev in f.damage_images if (s := ev.attributes.get("severity")) in _SEVERITY_RANK]
        if known and max(known) in (_SEVERITY_RANK["minor"], _SEVERITY_RANK["moderate"]):
            hits["severity_mismatch"] = _Hit(
                "severity_mismatch",
                "La description evoque des dommages importants alors que la photo montre des "
                "dommages d'ampleur limitee.",
                _known(store, "ev-form-description", *(ev.evidence_id for ev in f.damage_images)),
            )

    if f.description and _mentions(_OVERNIGHT, f.description) and not _mentions(_WITNESS, f.description):
        hits["overnight_unwitnessed"] = _Hit(
            "overnight_unwitnessed",
            "La description indique un sinistre survenu de nuit, sans mention de temoin.",
            _known(store, "ev-form-description"),
        )

    if f.declared_amount is not None and f.declared_amount > HIGH_AMOUNT_EUR:
        hits["high_amount"] = _Hit(
            "high_amount",
            f"Le montant declare ({f.declared_amount:g} EUR) depasse le seuil de revue "
            f"({HIGH_AMOUNT_EUR:g} EUR).",
            _known(store, f.declared_amount_id),
        )

    if f.incident_type == "collision" and f.clear_images and not f.damage_images:
        hits["damage_not_visible"] = _Hit(
            "damage_not_visible",
            "Une collision est declaree mais aucune photo exploitable ne montre de dommage visible.",
            _known(store, "ev-form-incident-type", *(ev.evidence_id for ev in f.clear_images)),
        )
    return hits


# --------------------------------------------------------------------------- #
# Aggregation
# --------------------------------------------------------------------------- #


def combine(weights: list[float]) -> float:
    """``1 - (1 - BASE_RISK) * prod(1 - w_i)``."""
    return 1.0 - (1.0 - BASE_RISK) * math.prod(1.0 - w for w in weights)


def aggregate(store: EvidenceStore) -> None:
    """Compute the explainable signals and write ``store.fraud``. Pure function of the store."""
    f = gather_facts(store)
    excluded = _is_excluded(store, f)
    hits = _detect(store, f)

    details = [
        Signal(
            code=code,
            weight=SIGNAL_WEIGHTS[code],
            evidence_ids=list(hit.evidence_ids),
            informational=excluded,
            reason=hit.reason,
        )
        for code, hit in ((c, hits[c]) for c in SIGNAL_WEIGHTS if c in hits)
    ]
    counted = [] if excluded else [s.weight for s in details]

    store.fraud = FraudAssessment(
        score=round(combine(counted), 4),
        signals=[s.code for s in details],
        signal_details=details,
        evidence_insufficient=(not store.evidences) or (not excluded and _evidence_insufficient(f)),
    )