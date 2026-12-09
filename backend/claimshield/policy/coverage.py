import hashlib
import os
from pathlib import Path
from functools import lru_cache
from extractors.vision import svg_labels
from datetime import date
from decimal import Decimal
import re
from typing import Literal

from pydantic import ValidationError, TypeAdapter

from ..models import Evidence, EvidenceStore, Model, Text
from .documents import Money, Schedule
from .retrieval import attach

# Reviewed, whitespace-normalized Synthetic Auto Policy (including all five clauses).
AUTO_RULE_DIGEST = "7f42e3f460b5975f087e51553fbb3817499e4bfc366ffb33f94ba2687e1aeace"
MONEY = TypeAdapter(Money)


@lru_cache(maxsize=4)
def illustration_catalog(directory):
    catalog = {}
    for path in Path(directory).glob("*.svg"):
        content = path.read_bytes()
        catalog[hashlib.sha256(content).hexdigest()] = svg_labels(content)
    return catalog


def illustration_support(store):
    directory = (
        os.environ.get("TRUSTED_ILLUSTRATIONS_DIR")
        or Path(__file__).resolve().parents[3] / "data/sample-claim"
    )
    catalog = illustration_catalog(directory)
    by_asset = {
        (e.attributes["asset_id"], e.source_ref): (value.get("sha256"), e.evidence_id)
        for e, value in observations(store, "image_hash", {"image"})
        if isinstance(value, dict) and e.attributes.get("asset_id")
    }
    supported = []
    for e, value in observations(store, "image_quality", {"image"}):
        digest, hash_id = by_asset.get(
            (e.attributes.get("asset_id"), e.source_ref.partition("#")[0]), (None, None)
        )
        labels = catalog.get(digest)
        if (
            not labels
            or not isinstance(value, dict)
            or value.get("labels") != labels
            or e.attributes.get("extraction_method") != "svg_metadata"
        ):
            continue
        caption = " ".join(labels.values()).casefold()
        if re.search(r"\b(dommage|damage|dent|bosse)\b", caption) and not re.search(
            r"\b(sans|aucun|no|without|intacte?|not)\b", caption
        ):
            supported.extend([e.evidence_id, hash_id])
    return supported


def damage_observed(value):
    return (
        isinstance(value, dict)
        and isinstance(value.get("damage_type"), str)
        and value["damage_type"] not in ("", "none", "unknown")
        and value.get("severity") not in (None, "", "none", "unknown")
    )


class Scenario(Model):
    incident_date: date | None = None
    incident_type: Text | None = None
    repair_amount_eur: Money | None = None
    deductible_eur: Money | None = None
    evidence_complete: bool | None = None


class Assessment(Model):
    decision: Literal["covered", "not_covered", "undetermined"]
    route: Literal["automatic", "human_review"]
    reason: str
    citations: list[str]
    applicable_clauses: list[str]
    missing: list[str]
    calculation: dict[str, Decimal | None]


def observations(store, field, sources):
    found = []
    for e in store.evidences:
        if e.source_type not in sources or not e.source_ref or e.confidence <= 0:
            continue
        attrs = e.attributes
        if attrs.get("field") == field:
            found.append((e, attrs.get("value")))
        elif field in attrs:
            found.append((e, attrs[field]))
        elif field == "repair_amount_eur" and "amount_eur" in attrs:
            found.append((e, attrs["amount_eur"]))
    return found


def bound_policy(store):
    values = [v for _, v in observations(store, "policy_id", {"form"})]
    return values[0] if values and isinstance(values[0], str) and all(v == values[0] for v in values) else None


def hypothetical_store(store: EvidenceStore, scenario: Scenario):
    """Replace only the selected typed inputs on a copy; mark each assumption."""
    sources = {"incident_date": "form", "incident_type": "form", "repair_amount_eur": "pdf",
               "deductible_eur": "contract", "evidence_complete": "form"}
    additions = []
    for field in sorted(scenario.model_fields_set):
        value = getattr(scenario, field)
        if isinstance(value, date):
            value = value.isoformat()
        elif isinstance(value, Decimal):
            value = str(value)  # retain exact cents in the simulation audit record
        additions.append(Evidence(
            evidence_id="ev-simulation-" + field.replace("_", "-"), source_type=sources[field],
            source_ref=f"simulation#{field}", claim=f"Investigator assumes {field} = {value}.",
            confidence=1, attributes={"field": field, "value": value, "extraction_method": "simulation"},
        ))
    return attach(store, additions)


def assess(store: EvidenceStore, schedule: Schedule, digest: str, clause_refs: dict[str, str],
           schedule_ref: str, scenario: Scenario) -> Assessment:
    citations = [schedule_ref]
    citations.extend(e.evidence_id for e, _ in observations(store, "policy_id", {"form"}))
    citations.extend("ev-simulation-" + f.replace("_", "-") for f in sorted(scenario.model_fields_set))
    clauses = []
    calc = dict(repair_amount_eur=None, deductible_eur=None, after_deductible_eur=None,
                limit_eur=schedule.limit_eur, eligible_amount_eur=None)

    def finish(outcome, reason, required=(), missing=()):
        for cid in required:
            if cid not in clause_refs:
                raise ValueError("citation_invalid")
            if cid not in clauses:
                clauses.append(cid)
            citations.append(clause_refs[cid])
        ids = list(dict.fromkeys(citations))
        store.resolve(ids)
        return Assessment(decision=outcome, route="human_review" if outcome == "undetermined" else "automatic",
                          reason=reason, citations=ids, applicable_clauses=clauses, missing=list(missing),
                          calculation=calc)

    def facts(field, sources):
        pairs = observations(store, field, sources)
        if field in scenario.model_fields_set:
            assumed = getattr(scenario, field)
            return [] if assumed is None else [assumed.isoformat() if isinstance(assumed, date) else assumed]
        citations.extend(e.evidence_id for e, _ in pairs)
        return [value for _, value in pairs]

    if digest != AUTO_RULE_DIGEST:
        return finish("undetermined", "Contract wording requires rule review.")
    dates = facts("incident_date", {"form", "audio"})
    types = facts("incident_type", {"form", "audio"})
    if not dates or not types:
        return finish("undetermined", "Incident facts are missing.", ["C-03"],
                      [f for f, values in [("incident_date", dates), ("incident_type", types)] if not values])
    try:
        days = {date.fromisoformat(d) for d in dates}
    except (ValueError, TypeError):
        return finish("undetermined", "Invalid incident date.", ["C-03"])
    if len(days) != 1 or any(t != types[0] for t in types):
        return finish("undetermined", "Conflicting incident facts.", ["C-04"])
    if (store.consistency.status == "inconsistent" or scenario.evidence_complete is False
            or (store.consistency.status == "ambiguous" and scenario.evidence_complete is not True)):
        return finish("undetermined", "Evidence is incomplete or its consistency is unresolved.", ["C-03"])
    descriptions = facts("incident_description", {"form", "audio"})
    kind = types[0]
    if kind == "mechanical_failure":
        known_coverages = {"collision_damage", "third_party_liability", "glass", "theft"}
        if set(schedule.coverage) - known_coverages:
            return finish("undetermined", "Additional scheduled coverage requires review.", ["C-02"])
        # The reviewed exclusion requires an explicit absence of an insured collision.
        absence = r"(?:[a-z -]+ failure|breakdown) without (?:an insured |a |any )?collision[.]?"
        if descriptions and all(isinstance(d, str) and re.fullmatch(absence, d.strip(), re.I) for d in descriptions):
            return finish("not_covered", "Mechanical failure without an insured collision.", ["C-02"])
        return finish("undetermined", "Collision involvement requires confirmation.", ["C-02", "C-03"])
    if kind not in ("collision", "collision_damage"):
        return finish("undetermined", "No reviewed rule for this incident type.")
    if not schedule.effective_from <= next(iter(days)) <= schedule.effective_to:
        return finish("not_covered", "Incident outside the policy effective dates.", ["C-01"])
    if "collision_damage" not in schedule.coverage:
        return finish("not_covered", "The schedule does not include collision damage.", ["C-01"])
    # The coverage grant applies to this incident even if later checks require review.
    if "C-01" not in clause_refs:
        raise ValueError("citation_invalid")
    clauses.append("C-01")
    citations.append(clause_refs["C-01"])
    damage = facts("vehicle_damage", {"image"})
    missing = []
    if not any(isinstance(d, str) and d.strip() for d in descriptions):
        missing.append("incident_description")
    # In this synthetic demo an explicitly positive illustration caption is documentary support.
    # Image quality, missing captions and negative captions never establish damage.
    positive_labels = illustration_support(store)
    citations.extend(positive_labels)
    if not any(damage_observed(value) for value in damage) and not positive_labels:
        missing.append("vehicle_damage")
    verified = facts("repair_amount_eur", {"pdf"})
    if not verified:
        missing.append("repair_amount_eur")
    if missing:
        return finish("undetermined", "Supporting observations are missing.", ["C-03"], missing)
    declared = facts("estimated_amount_eur", {"form"})
    try:
        amounts = {MONEY.validate_python(v) for v in verified}
        estimates = {MONEY.validate_python(v) for v in declared}
    except ValidationError:
        return finish("undetermined", "Invalid repair or declared amount.", ["C-03"])
    if len(amounts) != 1 or (estimates and estimates != amounts):
        return finish("undetermined", "Conflicting repair amounts.", ["C-04"])
    repair = amounts.pop()
    deductible = scenario.deductible_eur if "deductible_eur" in scenario.model_fields_set else schedule.deductible_eur
    if deductible is None:
        return finish("undetermined", "Deductible is unknown.", ["C-05"], ["deductible_eur"])
    net = max(Decimal("0.00"), repair - deductible)
    eligible = min(net, schedule.limit_eur) if schedule.limit_eur is not None else net
    calc.update(repair_amount_eur=repair, deductible_eur=deductible, after_deductible_eur=net,
                eligible_amount_eur=eligible)
    return finish("covered", "Collision meets the reviewed terms and supporting evidence requirements.",
                  ["C-01", "C-03", "C-05"])
