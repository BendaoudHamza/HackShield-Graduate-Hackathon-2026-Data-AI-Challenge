"""S6a - Consistency agent.

Reads ONLY the ``EvidenceStore`` (never a raw file, never the claim) and cross-checks the
evidence against itself. Writes ``store.consistency``; it never decides coverage.

Checks (each yields a ``ConsistencyIssue`` with a category, a severity and evidence ids):

    code                         category       severity  reference case
    estimate_before_incident     contradiction  major     CLM-SYN-003
    amount_mismatch              contradiction  major     CLM-SYN-003, CLM-SYN-004
    damage_not_visible           contradiction  minor     CLM-SYN-002 (front photo, no damage)
    zone_mismatch                contradiction  minor     estimate zone vs photo zone
    estimate_missing             completeness   major     CLM-SYN-002
    image_missing                completeness   minor     photo file not found
    low_quality / low_confidence quality        minor     unreadable or weak extraction
    integrity_issue              quality        major     instruction-like text in a file
    incident_outside_policy_period coverage     major     out-of-period claim

``status``: ``inconsistent`` if any MAJOR contradiction, else ``ambiguous`` if there is any
other issue, else ``consistent``. An empty store is ``ambiguous`` (nothing was checked), never
``consistent``.

Severity choices worth knowing (tune in ``SEVERITY``, one place):

* Date and amount contradictions are major: they are exact comparisons of structured values.
* "Photo shows no damage" and "zone mismatch" are minor contradictions on purpose. One photo is
  weak evidence (a front view cannot show a side impact) and zone matching is a text heuristic,
  so on their own they send the claim to a human (``ambiguous``) rather than raising a
  material contradiction (clause C-04 / fraud review).
* The amount gap is measured against the estimate: ``|declared - estimate| / estimate > 20 %``.

This module also exposes ``gather_facts`` / ``Facts``: a typed, read-only view of the store that
the fraud aggregator reuses so both agents read the evidence the same way.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from vericlaim.schemas import (
    Consistency,
    ConsistencyIssue,
    ErrorState,
    Evidence,
    EvidenceStore,
)

__all__ = [
    "AMOUNT_TOLERANCE",
    "LOW_CONFIDENCE",
    "SEVERITY",
    "Facts",
    "audit",
    "fold",
    "gather_facts",
    "zones_match",
]

#: A declared amount further than this (relative to the estimate) from the estimate is a contradiction.
AMOUNT_TOLERANCE = 0.20
#: Extracted (pdf / image) evidence below this confidence is reported as a quality issue.
LOW_CONFIDENCE = 0.60

#: code -> (category, severity). Single place to tune.
SEVERITY: dict[str, tuple[str, str]] = {
    "estimate_before_incident": ("contradiction", "major"),
    "amount_mismatch": ("contradiction", "major"),
    "damage_not_visible": ("contradiction", "minor"),
    "zone_mismatch": ("contradiction", "minor"),
    "estimate_missing": ("completeness", "major"),
    "image_missing": ("completeness", "minor"),
    "low_quality": ("quality", "minor"),
    "low_confidence": ("quality", "minor"),
    "integrity_issue": ("quality", "major"),
    "incident_outside_policy_period": ("coverage", "major"),
    "no_evidence": ("completeness", "major"),
}

_QUALITY_ERROR_STATES = frozenset(
    {ErrorState.low_quality, ErrorState.extraction_failed, ErrorState.invalid_input}
)

# --------------------------------------------------------------------------- #
# Small pure helpers (also used by the fraud agent)
# --------------------------------------------------------------------------- #


def fold(text: str) -> str:
    """Lowercase, accent-free, single-spaced."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return " ".join(text.split())


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def _day(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip()[:10])
        except ValueError:
            return None
    return None


def _attr(store: EvidenceStore, evidence_id: str, *keys: str) -> Any:
    ev = store.get(evidence_id)
    if ev is None:
        return None
    for key in keys:
        if ev.attributes.get(key) is not None:
            return ev.attributes[key]
    return None


def _flag(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


_STOP_WORDS = frozenset({"de", "du", "des", "la", "le", "les", "l", "d", "et", "a", "au", "aux"})
_CANON = {
    "porte": "portiere",
    "portes": "portiere",
    "portieres": "portiere",
    "ailes": "aile",
    "choc": "chocs",
}


def _zone_tokens(zone: str) -> frozenset[str]:
    words = re.findall(r"[a-z0-9]+", fold(zone))
    return frozenset(_CANON.get(w, w) for w in words if w not in _STOP_WORDS)


def zones_match(a: str, b: str) -> bool:
    """True when one zone's words are contained in the other's (``portiere avant gauche`` matches
    ``aile avant gauche et portiere avant gauche`` once split, but never the right-hand side)."""
    ta, tb = _zone_tokens(a), _zone_tokens(b)
    return bool(ta and tb and (ta <= tb or tb <= ta))


# --------------------------------------------------------------------------- #
# Facts: typed read-only view of the store
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Facts:
    incident_type: str | None
    incident_date: date | None
    incident_date_id: str | None
    declared_amount: float | None
    declared_amount_id: str | None
    estimate_amount: float | None
    estimate_date: date | None
    estimate_zones: tuple[str, ...]
    #: Accent-free lowercase incident description ("" when not provided).
    description: str
    in_period: bool | None
    covers: bool | None
    #: Usable images that show damage / show none (conclusive, not low quality).
    damage_images: tuple[Evidence, ...]
    clear_images: tuple[Evidence, ...]
    images_attached: bool

    @property
    def estimate_missing(self) -> bool:
        return self.estimate_amount is None

    @property
    def images_usable(self) -> bool:
        return bool(self.damage_images or self.clear_images)


def gather_facts(store: EvidenceStore) -> Facts:
    """Read the store once, tolerantly: an absent or odd value becomes ``None``, never a guess."""
    itype = _attr(store, "ev-policy-coverage", "incident_type") or _attr(
        store, "ev-form-incident-type", "incident_type"
    )
    itype = itype.strip().lower() if isinstance(itype, str) and itype.strip() else None

    incident_date, incident_date_id = None, None
    for eid, keys in (("ev-form-incident-date", ("incident_date", "date")), ("ev-policy-period", ("incident_date",))):
        incident_date = _day(_attr(store, eid, *keys))
        if incident_date is not None:
            incident_date_id = eid
            break

    declared = _number(
        _attr(store, "ev-form-declared-amount", "declared_amount_eur", "amount_eur", "declared_amount")
    )

    zones_raw = _attr(store, "ev-pdf-estimate-zone", "zones")
    if not isinstance(zones_raw, list):
        zone = _attr(store, "ev-pdf-estimate-zone", "zone")
        zones_raw = [zone] if isinstance(zone, str) else []
    zones = tuple(fold(z) for z in zones_raw if isinstance(z, str) and z.strip())

    desc_ev = store.get("ev-form-description")
    description = ""
    if desc_ev is not None and desc_ev.attributes.get("description_provided") is not False:
        text = desc_ev.attributes.get("description")
        description = fold(text if isinstance(text, str) and text.strip() else desc_ev.claim)

    damage, clear = [], []
    images = store.by_prefix("ev-image-")
    for ev in images:
        a = ev.attributes
        if a.get("low_quality") or a.get("missing") or a.get("integrity_issue"):
            continue
        if ev.evidence_id.endswith("-damage") and a.get("damage") is True:
            damage.append(ev)
        elif ev.evidence_id.endswith("-clear") and a.get("damage") is False:
            clear.append(ev)

    return Facts(
        incident_type=itype,
        incident_date=incident_date,
        incident_date_id=incident_date_id,
        declared_amount=declared,
        declared_amount_id="ev-form-declared-amount" if declared is not None else None,
        estimate_amount=_number(_attr(store, "ev-pdf-estimate-amount", "amount_eur")),
        estimate_date=_day(_attr(store, "ev-pdf-estimate-date", "estimate_date")),
        estimate_zones=zones,
        description=description,
        in_period=_flag(_attr(store, "ev-policy-period", "incident_in_policy_period")),
        covers=_flag(_attr(store, "ev-policy-coverage", "coverage_includes_incident_type")),
        damage_images=tuple(damage),
        clear_images=tuple(clear),
        images_attached=bool(images),
    )


# --------------------------------------------------------------------------- #
# Checks
# --------------------------------------------------------------------------- #


def _issue(store: EvidenceStore, code: str, text: str, *evidence_ids: str | None) -> ConsistencyIssue:
    category, severity = SEVERITY[code]
    known = [i for i in dict.fromkeys(evidence_ids) if i and store.get(i) is not None]
    return ConsistencyIssue(
        category=category,  # type: ignore[arg-type]
        severity=severity,  # type: ignore[arg-type]
        message=f"{code}: {text}",
        evidence_ids=known,
    )


def _fmt(amount: float) -> str:
    return f"{amount:g}"


def _contradictions(store: EvidenceStore, f: Facts) -> list[ConsistencyIssue]:
    out: list[ConsistencyIssue] = []

    if f.estimate_date and f.incident_date and f.estimate_date < f.incident_date:
        out.append(
            _issue(
                store,
                "estimate_before_incident",
                f"le devis est date du {f.estimate_date.isoformat()}, avant la date de sinistre "
                f"declaree ({f.incident_date.isoformat()}).",
                "ev-pdf-estimate-date",
                f.incident_date_id,
            )
        )

    if f.declared_amount is not None and f.estimate_amount and f.estimate_amount > 0:
        gap = abs(f.declared_amount - f.estimate_amount) / f.estimate_amount
        if gap > AMOUNT_TOLERANCE:
            out.append(
                _issue(
                    store,
                    "amount_mismatch",
                    f"le montant declare ({_fmt(f.declared_amount)} EUR) s'ecarte de {gap:.0%} du "
                    f"total du devis ({_fmt(f.estimate_amount)} EUR).",
                    f.declared_amount_id,
                    "ev-pdf-estimate-amount",
                )
            )

    if f.incident_type == "collision" and f.clear_images and not f.damage_images:
        out.append(
            _issue(
                store,
                "damage_not_visible",
                "le formulaire declare une collision mais aucune photo exploitable ne montre de dommage.",
                "ev-form-incident-type",
                *(ev.evidence_id for ev in f.clear_images),
            )
        )

    if f.estimate_zones:
        for ev in f.damage_images:
            image_zones = ev.attributes.get("zones")
            if not isinstance(image_zones, list) or not image_zones:
                zone = ev.attributes.get("zone")
                image_zones = [zone] if isinstance(zone, str) else []
            image_zones = [z for z in image_zones if isinstance(z, str) and z.strip()]
            if image_zones and not any(zones_match(iz, ez) for iz in image_zones for ez in f.estimate_zones):
                out.append(
                    _issue(
                        store,
                        "zone_mismatch",
                        f"la zone visible sur la photo ({', '.join(image_zones)}) ne correspond a "
                        f"aucune zone du devis ({', '.join(f.estimate_zones)}).",
                        ev.evidence_id,
                        "ev-pdf-estimate-zone",
                    )
                )
    return out


def _completeness(store: EvidenceStore, f: Facts) -> list[ConsistencyIssue]:
    out: list[ConsistencyIssue] = []
    if f.estimate_missing:
        out.append(_issue(store, "estimate_missing", "aucun devis exploitable n'est disponible.", "ev-pdf-missing-estimate"))
    for ev in store.by_prefix("ev-image-"):
        a = ev.attributes
        if a.get("missing") is True and not a.get("low_quality"):
            out.append(_issue(store, "image_missing", "une photo referencee dans le dossier est introuvable.", ev.evidence_id))
    return out


def _quality(store: EvidenceStore) -> list[ConsistencyIssue]:
    out: list[ConsistencyIssue] = []
    for ev in store.evidences:
        a = ev.attributes
        if a.get("integrity_issue") is True:
            out.append(_issue(store, "integrity_issue", "un fichier contient un texte a verifier par un gestionnaire.", ev.evidence_id))
        elif a.get("low_quality") is True:
            out.append(_issue(store, "low_quality", "un fichier est illisible ou inexploitable.", ev.evidence_id))
        elif ev.source_type in ("pdf", "image") and not a.get("missing") and ev.confidence < LOW_CONFIDENCE:
            out.append(
                _issue(
                    store,
                    "low_confidence",
                    f"l'extraction a une confiance faible ({ev.confidence:.2f}).",
                    ev.evidence_id,
                )
            )
    for err in store.errors:
        if err.state in _QUALITY_ERROR_STATES:
            out.append(
                ConsistencyIssue(
                    category="quality",
                    severity="minor",
                    message=f"{err.state.value}: erreur signalee par '{err.where}'.",
                    evidence_ids=[],
                )
            )
    return out


def _coverage(store: EvidenceStore, f: Facts) -> list[ConsistencyIssue]:
    if f.in_period is False:
        return [
            _issue(
                store,
                "incident_outside_policy_period",
                "la date du sinistre se situe hors de la periode de validite de la police.",
                "ev-policy-period",
            )
        ]
    return []


def audit(store: EvidenceStore) -> None:
    """Cross-check the evidence and write ``store.consistency``. Pure function of the store."""
    if not store.evidences:
        details = [_issue(store, "no_evidence", "aucune preuve n'est disponible pour controler le dossier.")]
    else:
        f = gather_facts(store)
        details = [
            *_contradictions(store, f),
            *_completeness(store, f),
            *_quality(store),
            *_coverage(store, f),
        ]

    if any(d.category == "contradiction" and d.severity == "major" for d in details):
        status = "inconsistent"
    elif details:
        status = "ambiguous"
    else:
        status = "consistent"

    store.consistency = Consistency(status=status, issues=[d.message for d in details], details=details)