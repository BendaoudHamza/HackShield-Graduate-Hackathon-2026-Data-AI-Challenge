"""Rule-based generator of labelled evaluation cases (perturbations of the reference cases).

Each generated case is one claim in the synthetic format, its own policy, an optional repair
estimate written like the kit's ``repair-estimate.txt``, and a ground-truth label. Labels
follow from the **business rules of the brief and the contract**, fixed before any run:

======================  ==============  ============  ======  ==========  =================
perturbation            decision        route         risk    clauses     rule
======================  ==============  ============  ======  ==========  =================
clean_collision         covered         automatic     low     C-01, C-05  amount = est. - ded.
missing_estimate        undetermined    human_review  unknown C-03        missing evidence
unreadable_estimate     undetermined    human_review  (any)   -           evidence unusable
minor_mismatch          covered         human_review  low     C-01, C-05  ambiguity -> human
inflated_amount         undetermined    fraud_review  medium  C-01, C-04  1 material signal
predated_estimate       undetermined    fraud_review  medium  C-01, C-04  1 material signal
inflated_and_predated   undetermined    fraud_review  high    C-01, C-04  2 signals (case 003)
mechanical_failure      not_covered     automatic     low (1) C-02        exclusion (case 004)
outside_period          not_covered     automatic     low     C-01        policy period
coverage_missing        not_covered     automatic     low     -           no collision cover
unknown_policy          undetermined    human_review  (any)   -           cannot check cover
======================  ==============  ============  ======  ==========  =================

(1) ``unknown`` when the claim has no estimate to cross-check (rule D32).

The kit's damage pictures are reused (they are SVG drawings, so the image agent reports them
as ``low_quality``). Same seed, same cases: the generator is fully deterministic.
"""

from __future__ import annotations

import datetime as dt
import json
import random
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import Field

from vericlaim.schemas import ExpectedResult, FraudRisk

#: Pictures of the kit reused by every generated collision claim (relative to a split folder).
KIT_PHOTOS = (
    "../../data/sample-claim/damage-left-side.svg",
    "../../data/sample-claim/damage-front-bumper.svg",
    "../../data/sample-claim/damage-rear-view.svg",
)

DEDUCTIBLES = (0, 150, 300, 500, 750, 1000)
FULL_COVER = ["collision_damage", "theft", "glass"]
POLICY_START = dt.date(2026, 1, 1)
POLICY_END = dt.date(2026, 12, 31)

COLLISION_DESCRIPTIONS = (
    "Lateral impact while parking.",
    "Rear-end collision at a traffic light.",
    "Front impact with a pole while reversing out of a garage.",
    "Collision with another vehicle at a roundabout.",
    "Side impact in a supermarket car park.",
    "Choc arriere a un feu rouge.",
    "Accrochage lateral lors d'un depassement.",
)
BODYWORK_ZONES = (
    "aile avant gauche et portiere avant gauche",
    "pare-chocs arriere et hayon",
    "pare-chocs avant et capot",
    "portiere arriere droite",
    "aile arriere droite",
)
MECHANICAL_DESCRIPTIONS = (
    "Engine failure without a collision.",
    "Gearbox breakdown on the motorway, no impact.",
    "Panne moteur sans collision.",
)

#: Default mix of the hidden split (40 cases).
DEFAULT_MIX: dict[str, int] = {
    "clean_collision": 10,
    "missing_estimate": 4,
    "unreadable_estimate": 2,
    "minor_mismatch": 4,
    "inflated_amount": 4,
    "predated_estimate": 3,
    "inflated_and_predated": 3,
    "mechanical_failure": 3,
    "outside_period": 3,
    "coverage_missing": 2,
    "unknown_policy": 2,
}


class CaseLabel(ExpectedResult):
    """Ground truth of one generated case (``expected-results.json`` format + extras).

    ``fraud_risk`` may be ``None`` when the risk level is not specified by the rules (the
    case is then excluded from the risk-level accuracy, never from the other metrics).
    """

    fraud_risk: FraudRisk | None = None  # type: ignore[assignment]
    perturbation: str
    eligible_amount_eur: float | None = Field(default=None, ge=0)


@dataclass
class GeneratedCase:
    """One generated claim with its policy, optional estimate file and label."""

    claim: dict[str, Any]
    policy: dict[str, Any] | None
    label: CaseLabel
    files: dict[str, str] = field(default_factory=dict)


@dataclass
class _Context:
    """Random draws shared by the perturbation builders of one case."""

    rng: random.Random
    claim_id: str
    index: int

    def amount(self) -> int:
        return self.rng.randrange(600, 6001, 10)

    def incident_date(self) -> dt.date:
        return POLICY_START + dt.timedelta(days=self.rng.randint(40, 330))

    def deductible(self) -> int:
        return self.rng.choice(DEDUCTIBLES)

    def photos(self) -> list[str]:
        return self.rng.sample(KIT_PHOTOS, k=self.rng.randint(1, 2))


def _format_amount(rng: random.Random, amount: float) -> str:
    """French or English number formats, as found in real estimates."""
    style = rng.randrange(3)
    if style == 0:
        return f"{amount:.0f}"
    if style == 1:
        return f"{amount:,.2f}".replace(",", " ").replace(".", ",")  # 1 850,00
    return f"{amount:.2f}"  # 1850.00


def estimate_text(rng: random.Random, ref: str, zone: str, amount: float, date: dt.date) -> str:
    """Repair estimate in the layout of the kit's ``repair-estimate.txt``."""
    return (
        "DOCUMENT SYNTHETIQUE - DEVIS DE REPARATION\n"
        f"Reference: {ref}\n"
        f"Vehicule: modele fictif VC-{rng.randint(1, 99):02d}\n"
        f"Zone: {zone}\n"
        f"Montant total TTC: {_format_amount(rng, amount)} EUR\n"
        f"Date du devis: {date.isoformat()}\n"
    )


def _policy(ctx: _Context, coverage: list[str], start: dt.date = POLICY_START,
            end: dt.date = POLICY_END) -> dict[str, Any]:  # fmt: skip
    return {
        "policy_id": f"POL-GEN-{ctx.index:03d}",
        "product": "auto-generated",
        "effective_from": start.isoformat(),
        "effective_to": end.isoformat(),
        "coverage": coverage,
        "deductible_eur": ctx.deductible(),
    }


def _collision(
    ctx: _Context,
    *,
    perturbation: str,
    declared_ratio: float = 1.0,
    estimate_offset_days: int | None = 1,
    with_estimate: bool = True,
    unreadable: bool = False,
    coverage: list[str] | None = None,
    policy_period: tuple[dt.date, dt.date] = (POLICY_START, POLICY_END),
    incident: dt.date | None = None,
    label: dict[str, Any],
) -> GeneratedCase:
    """A collision claim; every keyword is one knob of the perturbation."""
    rng = ctx.rng
    amount = ctx.amount()
    day = incident or ctx.incident_date()
    policy = _policy(ctx, coverage or list(FULL_COVER), *policy_period)
    attachments = ctx.photos()
    files: dict[str, str] = {}
    if with_estimate:
        name = f"docs/{ctx.claim_id.lower()}-estimate.txt"
        if unreadable:
            files[name] = "\x00\x01 scan illisible \x02\x03\n"
        else:
            offset = estimate_offset_days if estimate_offset_days is not None else 1
            files[name] = estimate_text(
                rng, f"DEV-{ctx.index:03d}", rng.choice(BODYWORK_ZONES), amount,
                day + dt.timedelta(days=offset),
            )  # fmt: skip
        attachments.append(name)
    claim = {
        "claim_id": ctx.claim_id,
        "policy_id": policy["policy_id"],
        "incident": {
            "date": day.isoformat(),
            "type": "collision",
            "description": rng.choice(COLLISION_DESCRIPTIONS),
        },
        "estimated_amount_eur": round(amount * declared_ratio),
        "attachments": attachments,
        "reported_by": "policyholder",
    }
    values = {"claim_id": ctx.claim_id, "perturbation": perturbation, **label}
    if values.get("eligible_amount_eur") == "amount-deductible":
        values["eligible_amount_eur"] = max(amount - policy["deductible_eur"], 0)
    return GeneratedCase(claim=claim, policy=policy, label=CaseLabel(**values), files=files)


_COVERED = {
    "coverage_decision": "covered",
    "fraud_risk": "low",
    "required_citations": ["C-01", "C-05"],
    "eligible_amount_eur": "amount-deductible",
}
_FRAUD = {
    "coverage_decision": "undetermined",
    "route": "fraud_review",
    "required_citations": ["C-01", "C-04"],
}
_REVIEW = {"coverage_decision": "undetermined", "route": "human_review"}
_MISSING = {**_REVIEW, "fraud_risk": "unknown", "required_citations": ["C-03"]}


def _clean(ctx: _Context) -> GeneratedCase:
    ratio = ctx.rng.uniform(0.9, 1.1)
    return _collision(ctx, perturbation="clean_collision", declared_ratio=ratio,
                      estimate_offset_days=ctx.rng.randint(0, 10),
                      label={**_COVERED, "route": "automatic"})  # fmt: skip


def _missing_estimate(ctx: _Context) -> GeneratedCase:
    return _collision(ctx, perturbation="missing_estimate", with_estimate=False, label=_MISSING)


def _unreadable_estimate(ctx: _Context) -> GeneratedCase:
    return _collision(ctx, perturbation="unreadable_estimate", unreadable=True, label=_REVIEW)


def _minor_mismatch(ctx: _Context) -> GeneratedCase:
    ratio = ctx.rng.choice([ctx.rng.uniform(1.4, 2.5), ctx.rng.uniform(0.45, 0.7)])
    return _collision(ctx, perturbation="minor_mismatch", declared_ratio=ratio,
                      label={**_COVERED, "route": "human_review"})  # fmt: skip


def _inflated(ctx: _Context) -> GeneratedCase:
    return _collision(ctx, perturbation="inflated_amount", declared_ratio=ctx.rng.uniform(3.5, 6),
                      label={**_FRAUD, "fraud_risk": "medium"})  # fmt: skip


def _predated(ctx: _Context) -> GeneratedCase:
    return _collision(ctx, perturbation="predated_estimate",
                      estimate_offset_days=-ctx.rng.randint(3, 20),
                      label={**_FRAUD, "fraud_risk": "medium"})  # fmt: skip


def _inflated_and_predated(ctx: _Context) -> GeneratedCase:
    return _collision(ctx, perturbation="inflated_and_predated",
                      declared_ratio=ctx.rng.uniform(3.5, 6),
                      estimate_offset_days=-ctx.rng.randint(3, 20),
                      label={**_FRAUD, "fraud_risk": "high"})  # fmt: skip


def _outside_period(ctx: _Context) -> GeneratedCase:
    end = dt.date(2026, 6, 30)
    incident = end + dt.timedelta(days=ctx.rng.randint(10, 120))
    return _collision(ctx, perturbation="outside_period", policy_period=(POLICY_START, end),
                      incident=incident,
                      label={"coverage_decision": "not_covered", "route": "automatic",
                             "fraud_risk": "low", "required_citations": ["C-01"]})  # fmt: skip


def _coverage_missing(ctx: _Context) -> GeneratedCase:
    return _collision(ctx, perturbation="coverage_missing", coverage=["third_party_liability"],
                      label={"coverage_decision": "not_covered", "route": "automatic",
                             "fraud_risk": "low"})  # fmt: skip


def _unknown_policy(ctx: _Context) -> GeneratedCase:
    case = _collision(ctx, perturbation="unknown_policy", label=_REVIEW)
    case.claim["policy_id"] = f"POL-UNKNOWN-{ctx.index:03d}"
    case.policy = None  # the policy is not published: it cannot be found
    return case


def _mechanical(ctx: _Context) -> GeneratedCase:
    rng = ctx.rng
    day = ctx.incident_date()
    policy = _policy(ctx, rng.choice([list(FULL_COVER), ["third_party_liability"]]))
    attachments: list[str] = []
    files: dict[str, str] = {}
    if rng.random() < 0.5:  # like case 004: an unrelated bodywork estimate
        name = f"docs/{ctx.claim_id.lower()}-estimate.txt"
        estimate_day = day - dt.timedelta(days=rng.randint(1, 30))
        zone = rng.choice(BODYWORK_ZONES)
        files[name] = estimate_text(rng, f"DEV-{ctx.index:03d}", zone, ctx.amount(), estimate_day)
        attachments.append(name)
    claim = {
        "claim_id": ctx.claim_id,
        "policy_id": policy["policy_id"],
        "incident": {
            "date": day.isoformat(),
            "type": "mechanical_failure",
            "description": rng.choice(MECHANICAL_DESCRIPTIONS),
        },
        "estimated_amount_eur": ctx.amount(),
        "attachments": attachments,
        "reported_by": "policyholder",
    }
    # Without an estimate nothing can be cross-checked: the risk is unknown (rule D32).
    label = CaseLabel(
        claim_id=ctx.claim_id, perturbation="mechanical_failure", coverage_decision="not_covered",
        route="automatic", fraud_risk="low" if files else "unknown", required_citations=["C-02"],
    )  # fmt: skip
    return GeneratedCase(claim=claim, policy=policy, label=label, files=files)


BUILDERS: dict[str, Callable[[_Context], GeneratedCase]] = {
    "clean_collision": _clean,
    "missing_estimate": _missing_estimate,
    "unreadable_estimate": _unreadable_estimate,
    "minor_mismatch": _minor_mismatch,
    "inflated_amount": _inflated,
    "predated_estimate": _predated,
    "inflated_and_predated": _inflated_and_predated,
    "mechanical_failure": _mechanical,
    "outside_period": _outside_period,
    "coverage_missing": _coverage_missing,
    "unknown_policy": _unknown_policy,
}


def generate_cases(seed: int, mix: dict[str, int] | None = None,
                   prefix: str = "CLM-GEN") -> list[GeneratedCase]:  # fmt: skip
    """Generate the cases of one split, shuffled with ``seed`` (deterministic)."""
    rng = random.Random(seed)
    kinds = [kind for kind, count in (mix or DEFAULT_MIX).items() for _ in range(count)]
    unknown = sorted(set(kinds) - set(BUILDERS))
    if unknown:
        raise ValueError(f"unknown perturbation(s): {unknown}")
    rng.shuffle(kinds)
    return [
        BUILDERS[kind](_Context(rng=rng, claim_id=f"{prefix}-{i:03d}", index=i))
        for i, kind in enumerate(kinds, start=1)
    ]


def write_split(cases: list[GeneratedCase], folder: Path, *, seed: int) -> None:
    """Write a split in the kit's layout: claims, policies, labels and estimate files.

    The folder must sit two levels below the repository root (``eval/<split>/``) so that the
    kit pictures resolve through :data:`KIT_PHOTOS`.
    """
    folder.mkdir(parents=True, exist_ok=True)
    for case in cases:
        for name, text in case.files.items():
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def dump(name: str, data: Any) -> None:
        (folder / name).write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    dump("claims.json", [c.claim for c in cases])
    dump("policies.json", [c.policy for c in cases if c.policy is not None])
    dump("expected-results.json", [c.label.model_dump(mode="json") for c in cases])
    counts: dict[str, int] = {}
    for case in cases:
        counts[case.label.perturbation] = counts.get(case.label.perturbation, 0) + 1
    dump("manifest.json", {"seed": seed, "cases": len(cases), "perturbations": counts})
