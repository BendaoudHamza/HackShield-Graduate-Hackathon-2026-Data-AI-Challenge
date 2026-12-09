"""Versioned review indicators. Scores describe review priority."""

import hashlib
import json
import os
import re
import unicodedata
from datetime import datetime
from decimal import Decimal
from itertools import combinations, product
from typing import Self

from pydantic import Field, field_validator, model_validator

from ..models import EvidenceStore, FraudSignal, Model, Score

# Correlated findings compete for the same group contribution.
INDICATORS = {
    "amount_mismatch": ("cost", 0.55, "Request an itemized reconciliation of the two amounts."),
    "date_mismatch": ("timeline", 0.50, "Verify the event date against the original dated records."),
    "record_precedes_incident": (
        "timeline",
        0.15,
        "Check whether this repair record belongs to the current loss.",
    ),
    "vehicle_identity": (
        "identity",
        0.65,
        "Check both vehicle identifiers against the registration record.",
    ),
    "damage_location": ("damage", 0.40, "Confirm which vehicle areas each source describes."),
    "narrative_visual": ("damage", 0.40, "Review the declaration alongside the cited visual observation."),
    "repair_visual": ("damage", 0.40, "Request supporting images for the disputed repair item."),
    "voice_written": ("statement", 0.45, "Ask for clarification of the cited statements."),
    "potential_duplicate": (
        "history",
        0.75,
        "Verify whether the claims concern one loss and check payment records.",
    ),
    "unusual_frequency": ("history", 0.40, "Review the sequence of losses and supporting records."),
}


class Settings(Model):
    version: str = "risk-1.0"
    weights: dict[str, Score] = Field(default_factory=lambda: {k: v[1] for k, v in INDICATORS.items()})
    elevated: Score = 0.35
    high: Score = 0.70
    absolute_eur: Decimal = Field(default=Decimal(1500), gt=0)
    relative_gap: Score = 0.30
    frequency_prior: int = Field(default=3, ge=1)
    narrative_similarity: Score = 0.92
    window_days: int = Field(default=90, ge=1)

    @field_validator("weights", mode="before")
    @classmethod
    def override_weights(cls, weights):
        if isinstance(weights, dict):
            return {**{k: v[1] for k, v in INDICATORS.items()}, **weights}
        return weights

    @model_validator(mode="after")
    def validate_settings(self) -> Self:
        if set(self.weights) != INDICATORS.keys() or not 0 < self.elevated < self.high <= 1:
            raise ValueError("invalid fraud configuration")
        return self

    @classmethod
    def configured(cls):
        return cls.model_validate_json(os.getenv("FRAUD_CONFIG_JSON") or "{}")


def digest(*values):
    data = json.dumps(values, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(data.encode()).hexdigest()


def words(value):
    text = unicodedata.normalize("NFKD", str(value).casefold())
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).replace("_", " ").split())


def day(value):
    if not isinstance(value, str):
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(value.strip(), fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(value).date()
    except ValueError:
        return None


def money(value):
    if isinstance(value, bool):
        return None
    text = re.sub(r"(?i)eur|€|\s", "", str(value))
    if "," in text and "." in text:
        grouping, decimal = (",", ".") if text.rfind(".") > text.rfind(",") else (".", ",")
        text = text.replace(grouping, "").replace(decimal, ".")
    elif "," in text:
        text = text.replace(",", ".")
    if not re.fullmatch(r"\d{1,14}(?:\.\d{1,2})?", text):
        return None
    return Decimal(text)


def present(value):
    if value is None or value == [] or value == {}:
        return False
    return not isinstance(value, str) or words(value) not in {
        "",
        "-",
        "n/a",
        "na",
        "unknown",
        "not provided",
        "missing",
        "inconnu",
        "non renseigne",
        "desconocido",
    }


def identifier(value):
    if not isinstance(value, str):
        return None
    normalized = "".join(c for c in words(value).upper() if c.isalnum())
    return normalized if 3 <= len(normalized) <= 32 else None


def location(value):
    if isinstance(value, dict):
        value = value.get("vehicle_part")
    if not isinstance(value, str):
        return {}
    tokens = set(re.findall(r"\w+", words(value).replace("pare-chocs", "parechocs")))
    groups = {
        "side": {
            "left": "left gauche izquierda يسار اليسرى الأيسر".split(),
            "right": "right droite droit derecha يمين اليمنى الأيمن".split(),
        },
        "end": {
            "front": "front avant delantera امامي".split(),
            "rear": "rear back arriere trasera خلفي".split(),
        },
        "part": {
            "door": "door portiere porte puerta باب".split(),
            "bumper": "bumper parechocs parachoques".split(),
            "hood": "hood bonnet capot".split(),
        },
    }
    found = {}
    for axis, variants in groups.items():
        hits = [
            canonical
            for canonical, terms in variants.items()
            if tokens.intersection(words(t) for t in terms)
        ]
        if len(hits) == 1:
            found[axis] = hits[0]
    return found


def facts(store, fields, sources):
    for ev in store.evidences:
        if ev.source_type not in sources or not ev.source_ref or ev.confidence <= 0:
            continue
        attrs = ev.attributes
        if attrs.get("field") in fields and present(attrs.get("value")):
            yield ev, attrs["value"]
        elif "field" not in attrs:
            for field in fields:
                if present(attrs.get(field)):
                    yield ev, attrs[field]
                    break


class HistoricalRef(Model):
    claim_id: str
    evidence_id: str


class Indicator(FraudSignal):
    group: str
    recommended_action: str
    historical_evidence: list[HistoricalRef] = Field(default_factory=list)


def finding(store, kind, ids, description, history=()):
    ids = sorted(set(ids))
    store.resolve(ids)
    group, _, action = INDICATORS[kind]
    return Indicator(
        signal_id="sig-" + digest(kind, ids, [r.model_dump() for r in history])[:20],
        type=kind,
        group=group,
        severity="medium",
        score_contribution=0,
        description=description,
        evidence_ids=ids,
        recommended_action=action,
        historical_evidence=list(history),
    )


def structured(store: EvidenceStore, cfg: Settings):
    checks = 0
    found = []

    def compare(kind, left, right, normalize, differs, message):
        nonlocal checks
        for (a, av), (b, bv) in product(left, right):
            x, y = normalize(av), normalize(bv)
            if x is None or y is None:
                continue
            checks += 1
            if differs(x, y):
                found.append(finding(store, kind, [a.evidence_id, b.evidence_id], message(x, y)))

    declared = facts(store, {"estimated_amount_eur"}, {"form"})
    verified = facts(store, {"repair_amount_eur", "amount_eur"}, {"pdf"})
    compare(
        "amount_mismatch",
        declared,
        verified,
        money,
        lambda a, b: (
            abs(a - b) >= cfg.absolute_eur and abs(a - b) >= Decimal(str(cfg.relative_gap)) * max(a, b)
        ),
        lambda a, b: (
            f"Declared EUR {a} and documented EUR {b} exceed the configured discrepancy thresholds."
        ),
    )
    compare(
        "date_mismatch",
        facts(store, {"incident_date"}, {"form"}),
        facts(store, {"incident_date"}, {"pdf", "audio"}),
        day,
        lambda a, b: a != b,
        lambda a, b: f"The sources give different incident dates ({a} and {b}).",
    )
    compare(
        "record_precedes_incident",
        facts(store, {"incident_date"}, {"form"}),
        facts(store, {"estimate_date", "invoice_date"}, {"pdf"}),
        day,
        lambda incident, issued: issued < incident,
        lambda a, b: f"The repair record dated {b} precedes the declared incident on {a}.",
    )
    for field in ("vehicle_vin", "vehicle_registration"):
        for (a, av), (b, bv) in combinations(facts(store, {field}, {"form", "pdf", "audio"}), 2):
            if (
                a.source_type != b.source_type
                or a.source_ref.partition("#")[0] != b.source_ref.partition("#")[0]
            ):
                compare(
                    "vehicle_identity",
                    [(a, av)],
                    [(b, bv)],
                    identifier,
                    lambda x, y: x != y,
                    lambda x, y: f"The cited records disagree on {field.replace('_', ' ')}.",
                )
    for (a, av), (b, bv) in product(
        facts(store, {"vehicle_part", "vehicle_damage", "damage_location"}, {"form", "audio"}),
        facts(store, {"vehicle_part", "vehicle_damage"}, {"image"}),
    ):
        x, y = location(av), location(bv)
        common = x.keys() & y.keys()
        if common:
            checks += 1
            if any(x[k] != y[k] for k in common):
                found.append(
                    finding(
                        store,
                        "damage_location",
                        [a.evidence_id, b.evidence_id],
                        "Declared and observed vehicle areas differ; verify whether several areas were damaged.",
                    )
                )
    return checks, found


def score(findings, assessed, cfg):
    # Credit at most the strongest finding per group and cap total assigned points at one.
    seen = set()
    total = 0.0
    unique = {f.signal_id: f for f in findings}
    signals = sorted(unique.values(), key=lambda f: (-cfg.weights[f.type], f.signal_id))
    for f in signals:
        weight = cfg.weights[f.type]
        f.severity = "high" if weight >= cfg.high else "medium" if weight >= cfg.elevated else "low"
        contribution = 0 if f.group in seen else min(1 - total, weight)
        f.score_contribution = round(contribution, 6)
        total = round(total + f.score_contribution, 6)
        seen.add(f.group)
    if not assessed and not signals:
        return None, "unassessed", signals
    band = "high" if total >= cfg.high else "elevated" if total >= cfg.elevated else "low"
    return total, band, signals
