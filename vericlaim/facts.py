"""Pure facts and findings derived from an EvidenceStore (no file or network access).

Shared by the consistency auditor, the fraud aggregator and the blind arbiter, so all three
read the same values from the same evidences. Evidences are selected by `source_type` and
attribute keys, not by hard-coded ids, so a second document or extra images still work.
"""

import re
from dataclasses import dataclass, field
from datetime import date, datetime

from vericlaim.models import Evidence, EvidenceStore, FraudRisk, FraudSignal

# Incident types whose damage is on the bodywork, so a body-panel repair estimate is relevant.
BODY_DAMAGE_INCIDENT_TYPES = frozenset({"collision", "vandalism", "hail", "glass", "glass_breakage"})
MECHANICAL_INCIDENT_TYPES = frozenset({"mechanical_failure", "breakdown", "engine_failure"})
# C-03: incident types that need a photo showing damage and a repair estimate amount.
EVIDENCE_REQUIRED_TYPES = frozenset({"collision"})
# Contract exclusions: incident type -> clause that excludes it.
EXCLUDED_INCIDENT_TYPES = {"mechanical_failure": "C-02", "breakdown": "C-02", "engine_failure": "C-02"}

AMOUNT_GAP_RATIO = 1.5
# Several repair estimates disagree when the largest amount is more than 10% above the smallest.
ESTIMATE_AGREEMENT_RATIO = 1.10
LATE_DECLARATION_DAYS = 30
EARLY_INCIDENT_DAYS = 30
FRAUD_HIGH = 0.50
FRAUD_MEDIUM = 0.25


@dataclass(frozen=True)
class ImageFact:
    """What one image evidence says about visible damage.

    SVG fallback evidence carries `damaged` and a car `zone`; YOLO evidence carries
    `damage_detected`, `n_regions` and no car zone (a photo position is not a car part), so each
    photo counts as one damage area for the zone count.
    """

    evidence_id: str
    damaged: bool | None
    severity: str | None
    zone: str | None
    confidence: float
    n_regions: int | None = None


@dataclass(frozen=True)
class EstimateFact:
    """Repair-estimate fields; each value keeps the id of the evidence it came from."""

    amount: float | None = None
    amount_id: str | None = None
    issued: date | None = None
    issued_id: str | None = None
    zone: str | None = None
    zone_id: str | None = None
    category: str | None = None

    @property
    def present(self) -> bool:
        """True if any estimate field was extracted."""
        return any(v is not None for v in (self.amount, self.issued, self.zone))


@dataclass
class ClaimFacts:
    """Typed view of the evidences the decision rules need."""

    claim_id: str
    incident_date: date | None = None
    incident_date_id: str | None = None
    incident_type: str | None = None
    incident_type_id: str | None = None
    declared_amount: float | None = None
    declared_amount_id: str | None = None
    declared_at: datetime | None = None
    declared_at_id: str | None = None
    description_present: bool = False
    description_id: str | None = None
    severity_words: list[str] = field(default_factory=list)
    severity_hint: str | None = None
    estimate: EstimateFact = field(default_factory=EstimateFact)
    # Every estimate document's amount and date (evidence id, value); `estimate` is the first one.
    estimate_amounts: list[tuple[str, float]] = field(default_factory=list)
    estimate_dates: list[tuple[str, date]] = field(default_factory=list)
    images: list[ImageFact] = field(default_factory=list)
    policy_from: date | None = None
    policy_to: date | None = None
    period_id: str | None = None
    coverage: list[str] | None = None
    coverage_key: str | None = None
    coverage_id: str | None = None
    deductible: float | None = None
    deductible_id: str | None = None
    clause_evidence_ids: dict[str, str] = field(default_factory=dict)

    @property
    def incident_type_norm(self) -> str:
        """Lowercased incident type ('' if unknown)."""
        return (self.incident_type or "").strip().lower()

    @property
    def damaged_images(self) -> list[ImageFact]:
        """Images whose analysis reports visible damage."""
        return [i for i in self.images if i.damaged]


def _to_date(value: object) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _to_datetime(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _to_float(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _first(evs: list[Evidence], source_type: str, key: str) -> Evidence | None:
    return next((e for e in evs if e.source_type == source_type and key in e.attributes), None)


def extract_facts(store: EvidenceStore) -> ClaimFacts:
    """Read the decision-relevant values from the store's evidence attributes."""
    evs = store.evidences
    f = ClaimFacts(claim_id=store.claim_id)

    if ev := _first(evs, "form", "incident_date"):
        f.incident_date, f.incident_date_id = _to_date(ev.attributes["incident_date"]), ev.evidence_id
    if ev := _first(evs, "form", "incident_type"):
        f.incident_type, f.incident_type_id = ev.attributes["incident_type"], ev.evidence_id
    if ev := _first(evs, "form", "declared_amount_eur"):
        f.declared_amount = _to_float(ev.attributes["declared_amount_eur"])
        f.declared_amount_id = ev.evidence_id
    if ev := _first(evs, "form", "declared_at"):
        f.declared_at, f.declared_at_id = _to_datetime(ev.attributes["declared_at"]), ev.evidence_id
    if ev := _first(evs, "form", "severity_words"):
        f.description_id = ev.evidence_id
        f.description_present = bool(ev.attributes.get("present", True))
        f.severity_words = list(ev.attributes.get("severity_words") or [])
        f.severity_hint = ev.attributes.get("severity_hint")

    amount_ev = _first(evs, "pdf", "estimate_amount_eur")
    date_ev = _first(evs, "pdf", "estimate_date")
    zone_ev = _first(evs, "pdf", "estimate_zone")
    f.estimate = EstimateFact(
        amount=_to_float(amount_ev.attributes["estimate_amount_eur"]) if amount_ev else None,
        amount_id=amount_ev.evidence_id if amount_ev else None,
        issued=_to_date(date_ev.attributes["estimate_date"]) if date_ev else None,
        issued_id=date_ev.evidence_id if date_ev else None,
        zone=zone_ev.attributes["estimate_zone"] if zone_ev else None,
        zone_id=zone_ev.evidence_id if zone_ev else None,
        category=zone_ev.attributes.get("damage_category") if zone_ev else None,
    )
    for e in evs:
        if e.source_type != "pdf":
            continue
        if (amount := _to_float(e.attributes.get("estimate_amount_eur"))) is not None:
            f.estimate_amounts.append((e.evidence_id, amount))
        if (issued := _to_date(e.attributes.get("estimate_date"))) is not None:
            f.estimate_dates.append((e.evidence_id, issued))

    f.images = [
        ImageFact(
            evidence_id=e.evidence_id,
            damaged=e.attributes.get("damaged", e.attributes.get("damage_detected")),
            severity=e.attributes.get("severity"),
            zone=e.attributes.get("zone"),
            confidence=e.confidence,
            n_regions=e.attributes.get("n_regions"),
        )
        for e in evs
        if e.source_type == "image"
    ]

    if ev := _first(evs, "contract", "effective_from"):
        f.period_id = ev.evidence_id
        f.policy_from = _to_date(ev.attributes.get("effective_from"))
        f.policy_to = _to_date(ev.attributes.get("effective_to"))
    if ev := _first(evs, "contract", "coverage"):
        f.coverage_id = ev.evidence_id
        cov = ev.attributes.get("coverage")
        f.coverage = list(cov) if isinstance(cov, list) else None
        f.coverage_key = ev.attributes.get("coverage_key")
    if ev := _first(evs, "contract", "deductible_eur"):
        f.deductible, f.deductible_id = _to_float(ev.attributes["deductible_eur"]), ev.evidence_id
    for e in evs:
        clause_id = e.attributes.get("clause_id") if e.source_type == "contract" else None
        if isinstance(clause_id, str):
            f.clause_evidence_ids[clause_id] = e.evidence_id
    return f


def estimate_relevance(f: ClaimFacts) -> tuple[bool, str | None]:
    """Decide whether the repair estimate relates to the declared incident.

    Relevance rule (design section 7): amount and date comparisons only run when the estimate
    describes the same kind of damage as the claim. The estimate is "not applicable" when:
    - the incident is a mechanical failure and the estimate is not for mechanical (engine) work, or
    - the estimate covers body panels while the incident type is not a body-damage type.
    CLM-SYN-004 (engine failure, estimate for a front wing and door) is therefore flagged as
    not applicable instead of producing date or amount contradictions, so it stays low risk.
    Returns (applicable, reason); with no estimate or no known incident type it is applicable.
    """
    est, itype = f.estimate, f.incident_type_norm
    if not est.present or not itype:
        return True, None
    if itype in MECHANICAL_INCIDENT_TYPES and est.category != "mechanical":
        zone = f"'{est.zone}'" if est.zone else "an unspecified zone"
        return False, f"the estimate covers {zone}, which is not mechanical work for a '{itype}' incident"
    if est.category == "body" and itype not in BODY_DAMAGE_INCIDENT_TYPES:
        return False, f"the estimate covers body panels ('{est.zone}') but the incident type is '{itype}'"
    return True, None


def missing_required_evidence(f: ClaimFacts) -> list[str]:
    """C-03 gaps: a description always; for a collision, a damage photo and a repair estimate amount."""
    missing: list[str] = []
    if not f.description_present:
        missing.append("incident description")
    if f.incident_type_norm in EVIDENCE_REQUIRED_TYPES:
        if not f.damaged_images:
            missing.append("an image showing damage")
        applicable, _ = estimate_relevance(f)
        if f.estimate.amount is None or not applicable:
            missing.append("a repair estimate amount")
    return missing


def risk_label(score: float, evidence_missing: bool) -> FraudRisk:
    """<0.25 low, 0.25-0.50 medium, >=0.50 high; 'unknown' when required evidence is missing."""
    if evidence_missing:
        return "unknown"
    if score >= FRAUD_HIGH:
        return "high"
    return "medium" if score >= FRAUD_MEDIUM else "low"


@dataclass(frozen=True)
class Finding:
    """A rule-based observation used by both the consistency auditor and the fraud aggregator."""

    code: str
    evidence_ids: tuple[str, ...]
    description: str


def _ids(*ids: str | None) -> tuple[str, ...]:
    return tuple(i for i in ids if i)


def _estimates_disagree(f: ClaimFacts) -> Finding | None:
    """Several estimates whose amounts differ by more than 10% or whose dates differ.

    Cites every estimate amount and date evidence. One estimate (the usual case) never fires.
    """
    amounts = [a for _, a in f.estimate_amounts]
    dates = sorted({d for _, d in f.estimate_dates})
    amounts_differ = len(amounts) > 1 and max(amounts) > ESTIMATE_AGREEMENT_RATIO * min(amounts)
    dates_differ = len(dates) > 1
    if not (amounts_differ or dates_differ):
        return None
    parts = []
    if amounts_differ:
        listed = ", ".join(f"{a:g} EUR ({i})" for i, a in f.estimate_amounts)
        parts.append(f"amounts {listed} differ by more than {ESTIMATE_AGREEMENT_RATIO - 1:.0%}")
    if dates_differ:
        listed = ", ".join(f"{d.isoformat()} ({i})" for i, d in f.estimate_dates)
        parts.append(f"dates {listed} differ")
    ids = _ids(*(i for i, _ in f.estimate_amounts), *(i for i, _ in f.estimate_dates))
    n_docs = max(len(f.estimate_amounts), len(f.estimate_dates))
    return Finding(
        "estimates_disagree",
        tuple(dict.fromkeys(ids)),
        f"The {n_docs} repair estimates disagree: {'; '.join(parts)}.",
    )


def detect_findings(f: ClaimFacts) -> list[Finding]:
    """Run every cross-source check once; callers map codes to severities and weights."""
    out: list[Finding] = []
    est = f.estimate
    applicable, reason = estimate_relevance(f)
    if not applicable:
        out.append(
            Finding(
                "estimate_not_applicable",
                _ids(est.zone_id or est.amount_id, f.incident_type_id),
                f"Repair estimate not applicable: {reason}; date and amount comparisons are skipped.",
            )
        )
    else:
        if est.issued and f.incident_date and est.issued < f.incident_date:
            out.append(
                Finding(
                    "estimate_before_incident",
                    _ids(est.issued_id, f.incident_date_id),
                    f"The repair estimate is dated {est.issued.isoformat()}, before the declared incident "
                    f"date {f.incident_date.isoformat()}.",
                )
            )
        if est.amount and f.declared_amount is not None and f.declared_amount > AMOUNT_GAP_RATIO * est.amount:
            ratio = f.declared_amount / est.amount
            out.append(
                Finding(
                    "amount_gap",
                    _ids(f.declared_amount_id, est.amount_id),
                    f"The declared amount ({f.declared_amount:g} EUR) is {ratio:.1f}x the repair estimate "
                    f"total ({est.amount:g} EUR), above the {AMOUNT_GAP_RATIO:g}x threshold.",
                )
            )
        if disagreement := _estimates_disagree(f):
            out.append(disagreement)

    damaged = f.damaged_images
    severe_images = [i for i in damaged if i.severity in {"severe", "major"}]
    damaged_zones = {i.zone or i.evidence_id for i in damaged}
    if f.severity_hint == "major" and f.images and len(damaged_zones) <= 1 and not severe_images:
        if not damaged:
            shown = "no visible damage"
        elif damaged[0].zone:
            shown = f"a single moderate damage zone ({damaged[0].zone})"
        else:
            regions = damaged[0].n_regions or 1
            shown = (
                f"a single photo with {regions} detected region{'s' if regions > 1 else ''} "
                f"of {damaged[0].severity or 'unknown'} severity"
            )
        out.append(
            Finding(
                "severity_mismatch",
                _ids(f.description_id, *(i.evidence_id for i in (damaged or f.images))),
                f"The description uses severity words ({', '.join(f.severity_words)}) while the images "
                f"show {shown}.",
            )
        )
    if f.incident_type_norm == "collision" and f.images and not damaged:
        out.append(
            Finding(
                "collision_no_visible_damage",
                _ids(f.incident_type_id, *(i.evidence_id for i in f.images)),
                "A collision is declared but none of the submitted images shows visible damage.",
            )
        )
    if f.policy_from and f.incident_date:
        days = (f.incident_date - f.policy_from).days
        if 0 <= days <= EARLY_INCIDENT_DAYS:
            out.append(
                Finding(
                    "early_incident",
                    _ids(f.incident_date_id, f.period_id),
                    f"The incident occurred {days} day(s) after the policy start "
                    f"({f.policy_from.isoformat()}).",
                )
            )
    if f.declared_at and f.incident_date:
        delay = (f.declared_at.date() - f.incident_date).days
        if delay > LATE_DECLARATION_DAYS:
            out.append(
                Finding(
                    "late_declaration",
                    _ids(f.declared_at_id, f.incident_date_id),
                    f"The claim was declared {delay} days after the incident "
                    f"(more than {LATE_DECLARATION_DAYS} days).",
                )
            )
        elif delay < 0:
            out.append(
                Finding(
                    "declared_before_incident",
                    _ids(f.declared_at_id, f.incident_date_id),
                    f"The declaration date {f.declared_at.date().isoformat()} is before the incident date "
                    f"{f.incident_date.isoformat()}.",
                )
            )
    return out


SIGNAL_RE = re.compile(
    r"^(?P<name>[a-z_]+) \(\+(?P<weight>\d+(?:\.\d+)?)\) \[(?P<ids>[^\]]*)\]: (?P<desc>.*)$"
)


def format_signal(signal: FraudSignal) -> str:
    """Serialize a signal into the schema's string form: 'name (+w) [ids]: description'."""
    return f"{signal.name} (+{signal.weight:.2f}) [{', '.join(signal.evidence_ids)}]: {signal.description}"


def parse_signal(text: str) -> FraudSignal:
    """Inverse of `format_signal`; unparseable strings become an unweighted 'unparsed' signal."""
    m = SIGNAL_RE.match(text)
    if not m:
        return FraudSignal(name="unparsed", weight=0.0, evidence_ids=[], description=text)
    ids = [i.strip() for i in m.group("ids").split(",") if i.strip()]
    return FraudSignal(
        name=m.group("name"), weight=float(m.group("weight")), evidence_ids=ids, description=m.group("desc")
    )


ISSUE_IDS_RE = re.compile(r"\bev-[a-z0-9-]+")


def issue_evidence_ids(issue: str) -> list[str]:
    """Evidence ids named in a consistency issue string."""
    return list(dict.fromkeys(ISSUE_IDS_RE.findall(issue)))
