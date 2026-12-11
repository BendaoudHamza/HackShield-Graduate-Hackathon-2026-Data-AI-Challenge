"""Fraud signals computed from structured evidence.

Each signal is a pure function over the evidence store and policy facts. A signal
never concludes fraud: it reports whether it fired, with what strength, which evidence
identifiers it rests on, and a human-readable explanation. The aggregator turns the
weighted signals into a review score.
"""

from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict, Field

from vericlaim.agents.common import fold_text
from vericlaim.agents.zones import zones_in_text
from vericlaim.contracts.claim import Policy
from vericlaim.contracts.evidence import EvidenceStore


class FraudSignal(BaseModel):
    """One weighted, explainable fraud indicator."""

    model_config = ConfigDict(extra="forbid")

    signal_id: str
    triggered: bool
    strength: float = Field(ge=0.0, le=1.0)
    weight: float = Field(ge=0.0, le=1.0)
    evidence_ids: list[str] = Field(default_factory=list)
    explanation: str

    @property
    def contribution(self) -> float:
        return round(self.weight * self.strength, 4) if self.triggered else 0.0


AMOUNT_WEIGHT = 0.35
SEVERITY_WEIGHT = 0.20
CIRCUMSTANCES_WEIGHT = 0.15
BACKDATING_WEIGHT = 0.20
REPORT_DELAY_WEIGHT = 0.10
ZONE_WEIGHT = 0.20

_AMOUNT_MISMATCH_THRESHOLD = 0.30

_SEVERITY_MINOR = ("leger", "minor", "petit")
_SEVERITY_MAJOR = ("grave", "major", "important", "severe", "lourd")


def _not_triggered(signal_id: str, weight: float, explanation: str) -> FraudSignal:
    return FraudSignal(
        signal_id=signal_id,
        triggered=False,
        strength=0.0,
        weight=weight,
        explanation=explanation,
    )


def signal_amount_mismatch(store: EvidenceStore) -> FraudSignal:
    """Declared amount vs repair estimate, relative difference above 30 %."""
    claim_id = "ev-form-estimated-amount"
    estimate_id = "ev-pdf-estimate-amount"
    claim_amount = store.attribute(claim_id, "amount_eur")
    estimate_amount = store.attribute(estimate_id, "amount_eur")
    signal_id = "amount_mismatch"
    if not isinstance(claim_amount, (int, float)) or not isinstance(
        estimate_amount, (int, float)
    ):
        return _not_triggered(
            signal_id,
            AMOUNT_WEIGHT,
            "Montants absents: ecart non evaluable.",
        )
    largest = max(claim_amount, estimate_amount)
    if largest <= 0:
        return _not_triggered(
            signal_id, AMOUNT_WEIGHT, "Montants nuls: ecart non evaluable."
        )
    ratio = abs(claim_amount - estimate_amount) / largest
    if ratio <= _AMOUNT_MISMATCH_THRESHOLD:
        return _not_triggered(
            signal_id,
            AMOUNT_WEIGHT,
            "Le montant declare et le devis sont coherents.",
        )
    return FraudSignal(
        signal_id=signal_id,
        triggered=True,
        strength=round(min(1.0, ratio), 4),
        weight=AMOUNT_WEIGHT,
        evidence_ids=[claim_id, estimate_id],
        explanation=(
            f"Le montant declare ({claim_amount:.0f} EUR) differe du devis "
            f"({estimate_amount:.0f} EUR) de {ratio:.0%}."
        ),
    )


def declared_severity(description: str) -> str | None:
    """Severity keyword declared in the incident description, if any."""
    folded = fold_text(description)
    if any(marker in folded for marker in _SEVERITY_MAJOR):
        return "major"
    if any(marker in folded for marker in _SEVERITY_MINOR):
        return "minor"
    return None


def amount_band(amount: float) -> str:
    """Repair-cost magnitude band, used to test the declared severity."""
    if amount < 1000:
        return "minor"
    if amount < 5000:
        return "moderate"
    if amount < 15000:
        return "major"
    return "severe"


def signal_severity_amount_mismatch(store: EvidenceStore) -> FraudSignal:
    """Declared damage severity vs the magnitude of the repair estimate."""
    signal_id = "severity_amount_mismatch"
    description_id = "ev-form-incident-description"
    estimate_id = "ev-pdf-estimate-amount"
    description = store.attribute(description_id, "description")
    amount = store.attribute(estimate_id, "amount_eur")
    if not isinstance(description, str) or not isinstance(amount, (int, float)):
        return _not_triggered(
            signal_id,
            SEVERITY_WEIGHT,
            "Description ou montant absents: coherence non evaluable.",
        )
    severity = declared_severity(description)
    band = amount_band(float(amount))
    if severity is None:
        return _not_triggered(
            signal_id,
            SEVERITY_WEIGHT,
            "Aucune gravite declaree dans la description.",
        )
    if severity == band:
        return _not_triggered(
            signal_id,
            SEVERITY_WEIGHT,
            "La gravite declaree est coherente avec le montant du devis.",
        )
    return FraudSignal(
        signal_id=signal_id,
        triggered=True,
        strength=0.8,
        weight=SEVERITY_WEIGHT,
        evidence_ids=[description_id, estimate_id],
        explanation=(
            f"La gravite declaree ({severity}) ne correspond pas a l'ordre de "
            f"grandeur du devis ({band})."
        ),
    )


_CIRCUMSTANCE_MARKERS = (
    "alleged",
    "overnight",
    "unverified",
    "not verified",
    "no witness",
    "sans temoin",
    "sans témoin",
    "nuit",
    "tardive",
)


def signal_unverified_circumstances(store: EvidenceStore) -> FraudSignal:
    """Circumstances that are hard to verify (alleged, overnight, no witness)."""
    signal_id = "unverified_circumstances"
    description_id = "ev-form-incident-description"
    description = store.attribute(description_id, "description")
    folded = fold_text(str(description)) if description else ""
    matches = [marker for marker in _CIRCUMSTANCE_MARKERS if marker in folded]
    if not matches:
        return _not_triggered(
            signal_id,
            CIRCUMSTANCES_WEIGHT,
            "Aucune circonstance difficile a verifier n'est mentionnee.",
        )
    return FraudSignal(
        signal_id=signal_id,
        triggered=True,
        strength=round(min(1.0, 0.5 * len(matches)), 4),
        weight=CIRCUMSTANCES_WEIGHT,
        evidence_ids=[description_id],
        explanation=(
            "Circonstances peu verifiables mentionnees: "
            + ", ".join(matches)
            + "."
        ),
    )


def _date_attribute(
    store: EvidenceStore, evidence_id: str, name: str
) -> dt.date | None:
    value = store.attribute(evidence_id, name)
    if isinstance(value, str):
        try:
            return dt.date.fromisoformat(value)
        except ValueError:
            return None
    return None


def _datetime_attribute(
    store: EvidenceStore, evidence_id: str, name: str
) -> dt.datetime | None:
    value = store.attribute(evidence_id, name)
    if isinstance(value, str):
        try:
            return dt.datetime.fromisoformat(value)
        except ValueError:
            return None
    return None


def signal_backdating(store: EvidenceStore, policy: Policy | None) -> FraudSignal:
    """Incident close to the policy's start date (possible policy purchase after loss)."""
    signal_id = "backdating"
    incident_id = "ev-form-incident-date"
    incident = _date_attribute(store, incident_id, "incident_date")
    if policy is None or incident is None:
        return _not_triggered(
            signal_id,
            BACKDATING_WEIGHT,
            "Police ou date du sinistre absente: non evaluable.",
        )
    days = (incident - policy.effective_from).days
    if days < 0 or days >= 7:
        return _not_triggered(
            signal_id,
            BACKDATING_WEIGHT,
            "Le sinistre n'est pas proche de la date d'effet de la police.",
        )
    return FraudSignal(
        signal_id=signal_id,
        triggered=True,
        strength=round(1.0 - days / 7.0, 4),
        weight=BACKDATING_WEIGHT,
        evidence_ids=[incident_id, "ev-policy-effective-dates"],
        explanation=(
            f"Le sinistre survient {days} jour(s) apres la date d'effet de la "
            "police."
        ),
    )


def signal_report_delay(store: EvidenceStore) -> FraudSignal:
    """Late declaration relative to the incident date."""
    signal_id = "report_delay"
    incident_id = "ev-form-incident-date"
    declared_id = "ev-form-declared-at"
    incident = _date_attribute(store, incident_id, "incident_date")
    declared = _datetime_attribute(store, declared_id, "declared_at")
    if incident is None or declared is None:
        return _not_triggered(
            signal_id,
            REPORT_DELAY_WEIGHT,
            "Date de declaration absente: non evaluable.",
        )
    days = (declared.date() - incident).days
    if days <= 14:
        return _not_triggered(
            signal_id,
            REPORT_DELAY_WEIGHT,
            "La declaration est intervenue dans un delai normal.",
        )
    return FraudSignal(
        signal_id=signal_id,
        triggered=True,
        strength=round(min(1.0, (days - 14) / 30.0), 4),
        weight=REPORT_DELAY_WEIGHT,
        evidence_ids=[incident_id, declared_id],
        explanation=(
            f"Le sinistre a ete declare {days} jours apres les faits."
        ),
    )


def _image_zones(store: EvidenceStore) -> tuple[set[str], list[str]]:
    zones: set[str] = set()
    identifiers: list[str] = []
    for entry in store.evidences:
        if entry.source_type.value != "image":
            continue
        zone = entry.attributes.get("zone")
        if isinstance(zone, str) and zone and zone != "unknown":
            zones.add(zone)
            identifiers.append(entry.evidence_id)
    return zones, identifiers


def signal_zone_mismatch(store: EvidenceStore) -> FraudSignal:
    """Declared damage zone vs zones detected on the damage photos."""
    signal_id = "zone_mismatch"
    image_zones, image_ids = _image_zones(store)
    if not image_zones:
        return _not_triggered(
            signal_id,
            ZONE_WEIGHT,
            "Aucune zone detectee sur les photos: comparaison impossible.",
        )

    estimate_id = "ev-pdf-estimate-zone"
    estimate_zone = store.attribute(estimate_id, "zone")
    declared = zones_in_text(str(estimate_zone)) if estimate_zone else set()
    declared_ids = [estimate_id] if declared else []

    if not declared:
        description_id = "ev-form-incident-description"
        description = store.attribute(description_id, "description")
        declared = zones_in_text(str(description)) if description else set()
        declared_ids = [description_id] if declared else []

    if not declared:
        return _not_triggered(
            signal_id,
            ZONE_WEIGHT,
            "Aucune zone declaree a comparer aux photos.",
        )
    if declared & image_zones:
        return _not_triggered(
            signal_id,
            ZONE_WEIGHT,
            "Les zones declarees correspondent aux zones detectees.",
        )
    return FraudSignal(
        signal_id=signal_id,
        triggered=True,
        strength=1.0,
        weight=ZONE_WEIGHT,
        evidence_ids=[*declared_ids, *image_ids],
        explanation=(
            "Les zones declarees ("
            + ", ".join(sorted(declared))
            + ") ne correspondent pas aux zones detectees sur les photos ("
            + ", ".join(sorted(image_zones))
            + ")."
        ),
    )

