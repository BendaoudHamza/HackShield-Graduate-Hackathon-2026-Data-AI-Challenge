"""S11 - Deterministic synthetic benchmark generator.

    python -m evaluation.generate_dataset --split dev|test|all [--n 100] [--out evaluation/generated]

Produces labelled claims in the SAME format as ``data/synthetic-dataset/claims.json`` (list of claim
objects, attachments as relative path strings, policy details in ``policies.json``), plus a separate
``labels.json`` with the expected outcome of every claim. One folder per split::

    <out>/<split>/
        claims.json        the claims (no labels inside, same shape as the organizer file)
        policies.json      one policy per claim (POL-DEV-0001 ...), deductible / period / coverage vary
        labels.json        expected decision, route, risk, citations, eligible amount, ground-truth values
        contracts/         copy of the organizer contract (the pipeline looks for it next to the claims)
        assets/            the three organizer SVGs, copied unchanged from data/sample-claim/
        estimates/         one repair estimate per claim that has one (organizer template, values varied)

Two splits, two fixed seeds (``SEEDS``). ``dev`` is the split you may tune thresholds and rules on;
``test`` uses another seed and must never be used for tuning. Same seed + same arguments = byte-identical
files (all randomness comes from one ``random.Random(seed)``, nothing depends on time or set order).

Scenarios (the label is fixed by construction from BUILD_GUIDE 1.2 and the contract clauses, never by
running the pipeline):

    clean_covered         collision, covered, complete and coherent evidence      -> covered / automatic / low
    excluded_mechanical   mechanical failure, policy without that cover (case 004) -> not_covered / automatic / low
    missing_evidence      no usable estimate (case 002, clause C-03)               -> undetermined / human_review / unknown
    contradictory         3+ material contradictions (case 003, clause C-04)        -> undetermined / fraud_review / high
    single_contradiction  exactly one material contradiction                        -> undetermined / human_review / medium
    hard_negative         looks odd but is legitimate (high amount that matches the estimate, night
                          incident with a witness, negated severity wording, small amount gaps,
                          estimate dated the same day)                              -> covered / automatic / low

Limits (also written into every ``eval-*.json``): the data is synthetic and written by the same authors
as the rules, so it is circular by design; the ``single_contradiction`` risk label ("medium") and the
``contradictory`` label ("high") depend on the signal weights, which are not learned.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import random
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

__all__ = [
    "DEFAULT_OUT_DIR",
    "SCENARIO_WEIGHTS",
    "SEEDS",
    "Case",
    "DatasetPaths",
    "generate",
    "load_labels",
]

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = REPO_ROOT / "data"
DEFAULT_OUT_DIR = REPO_ROOT / "evaluation" / "generated"
CONTRACT_FILE_NAME = "auto-policy-synthetic.md"

#: One fixed seed per split. ``test`` must never be used to tune thresholds or rules.
SEEDS: dict[str, int] = {"dev": 20260301, "test": 20260302}
ID_PREFIX: dict[str, str] = {"dev": "DEV", "test": "TST"}

#: Share of each scenario in a split (largest-remainder allocation, deterministic).
SCENARIO_WEIGHTS: dict[str, float] = {
    "clean_covered": 0.25,
    "excluded_mechanical": 0.12,
    "missing_evidence": 0.13,
    "contradictory": 0.20,
    "single_contradiction": 0.10,
    "hard_negative": 0.20,
}

ESTIMATE_ZONE = "aile avant gauche et portiere avant gauche"  # matches the left-side photo, as in the organizer data
LEFT_SVG, FRONT_SVG, REAR_SVG = "damage-left-side.svg", "damage-front-bumper.svg", "damage-rear-view.svg"
#: A declared amount at or below this never fires ``high_amount`` (3000 is documented as below the threshold).
NON_HIGH_CAP = 3000

NEUTRAL_DESCRIPTIONS = (
    "Lateral impact while parking.",
    "Low-speed collision in a car park, left side.",
    "Another vehicle scraped the left side during a manoeuvre.",
    "Choc lateral lors d'un stationnement.",
    "Minor collision at a junction, left door damaged.",
)
MECHANICAL_DESCRIPTIONS = (
    "Engine failure without a collision.",
    "Panne moteur sur la route.",
    "Gearbox stopped working during a trip, no impact.",
)
# Phrases the fraud rules are documented to recognise (tests/test_fraud.py), so the labels do not depend on guesses.
CONTRADICTORY_DESCRIPTIONS = (
    "major damage, alleged overnight incident",
    "Major damage reported after an alleged overnight incident.",
    "Dommages majeurs constates apres un choc survenu pendant la nuit, sans temoin.",
    "overnight incident, no witness, major damage to the door",
)
SEVERITY_ONLY_DESCRIPTIONS = (
    "Dommages majeurs sur la portiere.",
    "Major damage to the left door after a collision.",
)
WITNESSED_NIGHT_DESCRIPTIONS = (
    "Accident survenu pendant la nuit, un temoin a appele la police.",
    "overnight incident, witness gave a statement",
    "Overnight collision on a public road, a witness stayed on site.",
)
NEGATED_SEVERITY_DESCRIPTIONS = (
    "Pas de dommage majeur, simple rayure.",
    "no major damage, a scratch",
    "Dommages sans gravite apparente.",
    "No major damage, only a scuffed door.",
)


# --------------------------------------------------------------------------- #
# Case model
# --------------------------------------------------------------------------- #


@dataclass
class Case:
    """One generated claim before ids are assigned. Nothing here is derived from the pipeline."""

    scenario: str
    variant: str
    incident_date: dt.date
    incident_type: str
    description: str
    declared_amount: int | float
    coverage: list[str]
    deductible: int
    effective_from: dt.date
    effective_to: dt.date
    #: ``(amount, date)`` of the repair estimate, or None when no estimate is attached.
    estimate: tuple[int | float, dt.date] | None
    #: ``left`` (damage visible), ``front`` (no damage), ``rear`` (no damage) or None.
    image: str | None
    # Expected outcome (the label).
    decision: str
    route: str
    fraud_risk: str
    required_citations: list[str]
    eligible_amount: float | None
    planted: list[str] = field(default_factory=list)


def _iso(day: dt.date) -> str:
    return day.isoformat()


def _policy_window(rng: random.Random) -> tuple[dt.date, dt.date]:
    """A policy period that always contains every incident date used below (2026-07-01 .. 2026-12-15)."""
    start = dt.date(2026, 1, 1) + dt.timedelta(days=rng.randint(0, 150))
    return start, dt.date(2026, 12, 31)


def _incident_date(rng: random.Random) -> dt.date:
    return dt.date(2026, 7, 1) + dt.timedelta(days=rng.randint(0, 167))


def _collision_case(rng: random.Random, scenario: str, variant: str, **overrides: Any) -> Case:
    """A baseline coherent collision claim; scenario builders override what makes them different."""
    start, end = _policy_window(rng)
    incident = _incident_date(rng)
    estimate_amount = rng.randrange(500, NON_HIGH_CAP + 1, 10)
    deductible = rng.choice((150, 300, 500, 750))
    base: dict[str, Any] = dict(
        scenario=scenario,
        variant=variant,
        incident_date=incident,
        incident_type="collision",
        description=rng.choice(NEUTRAL_DESCRIPTIONS),
        declared_amount=estimate_amount,
        coverage=rng.choice((["collision_damage", "theft", "glass"], ["collision_damage"])),
        deductible=deductible,
        effective_from=start,
        effective_to=end,
        estimate=(estimate_amount, incident + dt.timedelta(days=rng.randint(1, 6))),
        image="left",
        decision="covered",
        route="automatic",
        fraud_risk="low",
        required_citations=["C-01", "C-05"],
        eligible_amount=float(max(0, estimate_amount - deductible)),
    )
    base.update(overrides)
    return Case(**base)


# --------------------------------------------------------------------------- #
# Scenario builders
# --------------------------------------------------------------------------- #


def _clean_covered(rng: random.Random) -> Case:
    case = _collision_case(rng, "clean_covered", "coherent")
    assert case.estimate is not None
    # A small, harmless gap between the declared amount and the estimate (well inside the 20 % tolerance).
    gap = rng.choice((0.0, 0.0, 0.03, -0.04, 0.08))
    case.declared_amount = round(case.estimate[0] * (1 + gap))
    return case


def _excluded_mechanical(rng: random.Random) -> Case:
    start, end = _policy_window(rng)
    incident = _incident_date(rng)
    estimate_amount = rng.randrange(600, 4800, 10)
    mismatch = rng.random() < 0.5  # like case 004: declared differs from the estimate, estimate predates the incident
    declared = estimate_amount + rng.randrange(300, 1800, 10) if mismatch else estimate_amount
    estimate_date = incident - dt.timedelta(days=rng.randint(1, 12)) if mismatch else incident + dt.timedelta(days=rng.randint(1, 6))
    return Case(
        scenario="excluded_mechanical",
        variant="declared_differs_from_estimate" if mismatch else "coherent",
        incident_date=incident,
        incident_type="mechanical_failure",
        description=rng.choice(MECHANICAL_DESCRIPTIONS),
        declared_amount=declared,
        coverage=["third_party_liability"],
        deductible=0,
        effective_from=start,
        effective_to=end,
        estimate=(estimate_amount, estimate_date),
        image=None,
        decision="not_covered",
        route="automatic",
        fraud_risk="low",
        required_citations=["C-02"],
        eligible_amount=0.0,
        planted=["amount_mismatch", "estimate_before_incident"] if mismatch else [],
    )


def _missing_evidence(rng: random.Random) -> Case:
    variant = rng.choice(("front_photo_only", "damage_photo_only", "no_attachment"))
    image = {"front_photo_only": "front", "damage_photo_only": "left", "no_attachment": None}[variant]
    case = _collision_case(
        rng,
        "missing_evidence",
        variant,
        image=image,
        estimate=None,
        decision="undetermined",
        route="human_review",
        fraud_risk="unknown",
        required_citations=["C-03"],
        eligible_amount=None,
    )
    case.declared_amount = rng.randrange(800, 5000, 10)  # nothing to compare it with: must not become a signal
    return case


def _contradictory(rng: random.Random) -> Case:
    variant = rng.choice(("date_amount_severity_night", "date_amount_severity", "date_amount_no_damage_visible"))
    incident = _incident_date(rng)
    before = incident - dt.timedelta(days=rng.randint(3, 20))  # estimate dated BEFORE the incident
    kwargs: dict[str, Any] = dict(
        incident_date=incident,
        decision="undetermined",
        route="fraud_review",
        fraud_risk="high",
        required_citations=["C-01", "C-04"],
        eligible_amount=None,
    )
    if variant == "date_amount_severity_night":
        estimate_amount = rng.randrange(800, 2500, 10)
        kwargs.update(
            description=rng.choice(CONTRADICTORY_DESCRIPTIONS),
            declared_amount=_above_high_amount(rng),
            estimate=(estimate_amount, before),
            planted=["estimate_before_incident", "amount_mismatch", "severity_mismatch", "overnight_unwitnessed", "high_amount"],
        )
        return _collision_case(rng, "contradictory", variant, **kwargs)
    estimate_amount = rng.randrange(800, 1600, 10)
    declared = min(round(estimate_amount * rng.uniform(1.7, 2.4)), NON_HIGH_CAP)
    if declared <= estimate_amount * 1.55:  # keep the ratio clearly above the 1.5 signal threshold
        estimate_amount = int(declared / 1.8) // 10 * 10
    kwargs.update(declared_amount=declared, estimate=(estimate_amount, before))
    if variant == "date_amount_severity":
        kwargs.update(
            description=rng.choice(SEVERITY_ONLY_DESCRIPTIONS),
            planted=["estimate_before_incident", "amount_mismatch", "severity_mismatch"],
        )
    else:  # a collision is declared but the only photo shows no damage
        kwargs.update(image="front", planted=["estimate_before_incident", "amount_mismatch", "damage_not_visible"])
    return _collision_case(rng, "contradictory", variant, **kwargs)


def _single_contradiction(rng: random.Random) -> Case:
    variant = rng.choice(("amount_only", "estimate_date_only"))
    common: dict[str, Any] = dict(
        decision="undetermined", route="human_review", fraud_risk="medium", required_citations=["C-04"], eligible_amount=None
    )
    incident = _incident_date(rng)
    if variant == "amount_only":
        estimate_amount = rng.randrange(600, 1700, 10)
        declared = min(round(estimate_amount * rng.uniform(1.6, 2.0)), NON_HIGH_CAP)
        if declared <= estimate_amount * 1.55:
            estimate_amount = int(declared / 1.7) // 10 * 10
        return _collision_case(
            rng, "single_contradiction", variant, incident_date=incident, declared_amount=declared,
            estimate=(estimate_amount, incident + dt.timedelta(days=rng.randint(1, 6))), planted=["amount_mismatch"], **common,
        )  # fmt: skip
    estimate_amount = rng.randrange(500, NON_HIGH_CAP + 1, 10)
    return _collision_case(
        rng, "single_contradiction", variant, incident_date=incident, declared_amount=estimate_amount,
        estimate=(estimate_amount, incident - dt.timedelta(days=rng.randint(2, 25))), planted=["estimate_before_incident"], **common,
    )  # fmt: skip


def _above_high_amount(rng: random.Random) -> int:
    return int(_high_amount_eur()) + rng.randrange(500, 4000, 10)


def _high_amount_eur() -> float:
    """The fraud agent's own threshold (single source of truth); falls back to a value that is certainly high."""
    try:
        from vericlaim.agents.fraud_agent import HIGH_AMOUNT_EUR

        return float(HIGH_AMOUNT_EUR)
    except Exception:  # pragma: no cover - only when the package is not importable (generator used stand-alone)
        return 6000.0


def _hard_negative(rng: random.Random) -> Case:
    variant = rng.choice(
        ("high_amount_matches_estimate", "night_with_witness", "negated_severity", "small_over_declaration",
         "small_under_declaration", "estimate_same_day")
    )  # fmt: skip
    if variant == "high_amount_matches_estimate":
        amount = _above_high_amount(rng)
        case = _collision_case(rng, "hard_negative", variant, declared_amount=amount, planted=["high_amount"])
        case.estimate = (amount, case.incident_date + dt.timedelta(days=rng.randint(1, 6)))
        case.eligible_amount = float(max(0, amount - case.deductible))
        return case
    case = _collision_case(rng, "hard_negative", variant)
    assert case.estimate is not None
    amount = case.estimate[0]
    if variant == "night_with_witness":
        case.description = rng.choice(WITNESSED_NIGHT_DESCRIPTIONS)
    elif variant == "negated_severity":
        case.description = rng.choice(NEGATED_SEVERITY_DESCRIPTIONS)
    elif variant == "small_over_declaration":
        case.declared_amount = round(amount * rng.uniform(1.05, 1.15))  # < 20 % gap: tolerated
    elif variant == "small_under_declaration":
        case.declared_amount = round(amount * rng.uniform(0.90, 0.97))
    else:  # estimate_same_day
        case.estimate = (amount, case.incident_date)
    return case


BUILDERS: dict[str, Callable[[random.Random], Case]] = {
    "clean_covered": _clean_covered,
    "excluded_mechanical": _excluded_mechanical,
    "missing_evidence": _missing_evidence,
    "contradictory": _contradictory,
    "single_contradiction": _single_contradiction,
    "hard_negative": _hard_negative,
}


# --------------------------------------------------------------------------- #
# Allocation, files
# --------------------------------------------------------------------------- #


def _allocate(n: int, weights: dict[str, float]) -> dict[str, int]:
    """Largest-remainder allocation of ``n`` claims over the scenarios (deterministic, every count >= 1 when n allows)."""
    total = sum(weights.values())
    raw = {name: n * w / total for name, w in weights.items()}
    counts = {name: int(value) for name, value in raw.items()}
    leftovers = sorted(raw, key=lambda name: (-(raw[name] - counts[name]), name))
    for name in leftovers[: n - sum(counts.values())]:
        counts[name] += 1
    return counts


@dataclass(frozen=True)
class DatasetPaths:
    root: Path

    @property
    def claims(self) -> Path:
        return self.root / "claims.json"

    @property
    def policies(self) -> Path:
        return self.root / "policies.json"

    @property
    def labels(self) -> Path:
        return self.root / "labels.json"

    @property
    def contract(self) -> Path:
        return self.root / "contracts" / CONTRACT_FILE_NAME


def _write_json(path: Path, payload: Any) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


def _estimate_text(reference: int, amount: int | float, day: dt.date) -> str:
    """The organizer's ``repair-estimate.txt`` template with only the values varied."""
    shown = f"{amount:g}" if isinstance(amount, float) else str(amount)
    return (
        "DOCUMENT SYNTHETIQUE - DEVIS DE REPARATION\n"
        f"Reference: DEV-{reference:03d}\n"
        "Vehicule: modele fictif VC-01\n"
        f"Zone: {ESTIMATE_ZONE}\n"
        f"Montant total TTC: {shown} EUR\n"
        f"Date du devis: {_iso(day)}\n"
    )


def generate(split: str, n: int = 100, out_dir: Path | str = DEFAULT_OUT_DIR, data_dir: Path | str = DEFAULT_DATA_DIR) -> DatasetPaths:
    """Generate one split from scratch (an existing folder is replaced) and return its paths."""
    if split not in SEEDS:
        raise ValueError(f"unknown split {split!r}: use one of {sorted(SEEDS)}")
    if n < len(SCENARIO_WEIGHTS):
        raise ValueError(f"n must be at least {len(SCENARIO_WEIGHTS)} so every scenario appears")
    data_dir, out_dir = Path(data_dir), Path(out_dir)
    sample, contract = data_dir / "sample-claim", data_dir / "synthetic-dataset" / "contracts" / CONTRACT_FILE_NAME
    for needed in (sample / LEFT_SVG, sample / FRONT_SVG, sample / REAR_SVG, contract):
        if not needed.is_file():
            raise FileNotFoundError(f"organizer file not found: {needed} (use --data-dir)")

    rng = random.Random(SEEDS[split])
    cases: list[Case] = []
    for scenario, count in _allocate(n, SCENARIO_WEIGHTS).items():
        cases.extend(BUILDERS[scenario](rng) for _ in range(count))
    rng.shuffle(cases)  # ids are not grouped by scenario

    paths = DatasetPaths(out_dir / split)
    if paths.root.exists():
        shutil.rmtree(paths.root)
    for sub in ("contracts", "assets", "estimates"):
        (paths.root / sub).mkdir(parents=True)
    shutil.copyfile(contract, paths.contract)
    for name in (LEFT_SVG, FRONT_SVG, REAR_SVG):
        shutil.copyfile(sample / name, paths.root / "assets" / name)

    claims: list[dict] = []
    policies: list[dict] = []
    labels: list[dict] = []
    image_files = {"left": LEFT_SVG, "front": FRONT_SVG, "rear": REAR_SVG}
    for index, case in enumerate(cases, start=1):
        claim_id = f"CLM-{ID_PREFIX[split]}-{index:04d}"
        policy_id = f"POL-{ID_PREFIX[split]}-{index:04d}"
        attachments: list[str] = []
        if case.image is not None:
            attachments.append(f"assets/{image_files[case.image]}")
        if case.estimate is not None:
            relative = f"estimates/{claim_id}.txt"
            with open(paths.root / relative, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(_estimate_text(index, *case.estimate))
            attachments.append(relative)
        claims.append(
            {
                "claim_id": claim_id,
                "policy_id": policy_id,
                "incident": {"date": _iso(case.incident_date), "type": case.incident_type, "description": case.description},
                "estimated_amount_eur": case.declared_amount,
                "attachments": attachments,
                "reported_by": "policyholder",
            }
        )
        policies.append(
            {
                "policy_id": policy_id,
                "product": "auto-synthetic",
                "effective_from": _iso(case.effective_from),
                "effective_to": _iso(case.effective_to),
                "coverage": case.coverage,
                "deductible_eur": case.deductible,
            }
        )
        labels.append(
            {
                "claim_id": claim_id,
                "split": split,
                "scenario": case.scenario,
                "variant": case.variant,
                "coverage_decision": case.decision,
                "route": case.route,
                "fraud_risk": case.fraud_risk,
                "fraud_review_expected": case.route == "fraud_review",
                "required_citations": case.required_citations,
                "eligible_amount_eur": case.eligible_amount,
                "needs_human_review": case.route != "automatic",
                "truth": {
                    "incident_date": _iso(case.incident_date),
                    "declared_amount_eur": case.declared_amount,
                    "estimate_amount_eur": None if case.estimate is None else case.estimate[0],
                    "estimate_date": None if case.estimate is None else _iso(case.estimate[1]),
                    "deductible_eur": case.deductible,
                    "planted_signals": case.planted,
                },
            }
        )

    _write_json(paths.claims, claims)
    _write_json(paths.policies, policies)
    _write_json(paths.labels, labels)
    return paths


def load_labels(dataset_dir: Path | str) -> list[dict]:
    return json.loads((Path(dataset_dir) / "labels.json").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evaluation.generate_dataset", description="Generate the labelled synthetic benchmark.")
    parser.add_argument("--split", choices=[*SEEDS, "all"], default="all")
    parser.add_argument("--n", type=int, default=100, help="claims per split (default 100)")
    parser.add_argument("--out", default=str(DEFAULT_OUT_DIR))
    parser.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    args = parser.parse_args(argv)
    for split in SEEDS if args.split == "all" else [args.split]:
        paths = generate(split, args.n, args.out, args.data_dir)
        counts: dict[str, int] = {}
        for label in load_labels(paths.root):
            counts[label["scenario"]] = counts.get(label["scenario"], 0) + 1
        print(f"{split}: {sum(counts.values())} claims (seed {SEEDS[split]}) in {paths.root}")
        for scenario, count in sorted(counts.items()):
            print(f"  {scenario:<22}{count:>4}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())