"""Seeded generator of the hidden evaluation splits (format B).

Every expected label is written explicitly by the scenario template from the contract rules
(docs/design.md sections 7 and 11), never by calling the pipeline. Each split is generated
once and frozen; see docs/eval-protocol.md.

- v1: seed 2026, data/hidden-eval/, claim ids HID-NNN, 4 estimate layouts.
- v2: seed 2027, data/hidden-eval-v2/, claim ids HV2-NNN, same scenarios, 7 estimate layouts
  including 3 families never used before (table, English garage quote, French letter).
  Generated before the extractor was changed (docs/eval-log.md).

    python -m eval.generate_hidden                 # v1 -> data/hidden-eval/
    python -m eval.generate_hidden --version v2    # v2 -> data/hidden-eval-v2/
    python -m eval.generate_hidden --out DIR       # e.g. for the determinism test
"""

import argparse
import json
import random
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = REPO_ROOT / "data" / "hidden-eval"
SEED = 2026
VERSIONS: dict[str, dict[str, Any]] = {
    "v1": {"seed": 2026, "out": REPO_ROOT / "data" / "hidden-eval", "prefix": "HID"},
    "v2": {"seed": 2027, "out": REPO_ROOT / "data" / "hidden-eval-v2", "prefix": "HV2"},
}
V1_LAYOUTS = ["fr", "fr", "en", "fr_alt"]
NEW_V2_FAMILIES = ["table", "en_garage", "fr_letter"]
V2_LAYOUTS = ["fr", "en", "fr_alt", "unusual", *NEW_V2_FAMILIES]
FR_MONTHS = [
    "janvier", "fevrier", "mars", "avril", "mai", "juin",
    "juillet", "aout", "septembre", "octobre", "novembre", "decembre",
]  # fmt: skip
EN_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

BODY_ZONES = [
    "aile avant gauche",
    "aile avant droite",
    "aile arriere droite",
    "portiere avant droite",
    "portiere arriere gauche",
    "pare-chocs avant",
    "pare-chocs arriere",
    "capot",
    "hayon",
    "aile avant droite et portiere avant droite",
]
MECHANICAL_ZONES = ["moteur", "boite de vitesses", "circuit de refroidissement moteur"]
UNDAMAGED_VIEWS = [
    ("avant", "Pare-chocs avant"),
    ("arriere", "Carrosserie arriere"),
    ("droite", "Flanc droit"),
]
NEUTRAL_DESCRIPTIONS = [
    "Lateral impact while parking.",
    "Rear-end contact at a traffic light.",
    "Contact with a pole while reversing.",
    "Choc avant contre un muret en manoeuvre.",
    "Accrochage lateral sur un parking.",
    "Side contact with another car in a roundabout.",
    "Choc arriere a un feu rouge.",
]
SEVERE_DESCRIPTIONS = [
    "Major damage after a collision at night.",
    "Severe impact reported on the side of the vehicle.",
    "Dommages importants apres un choc en stationnement.",
    "Major damage reported after an overnight incident.",
]
MECHANICAL_DESCRIPTIONS = [
    "Engine failure on the motorway without any collision.",
    "Panne de boite de vitesses sans choc.",
    "Overheating engine, no collision involved.",
]


@dataclass
class Estimate:
    """A repair estimate to render as a .txt attachment."""

    amount: float
    issued: date
    zone: str
    reference: str
    layout: str = "fr"


@dataclass
class Spec:
    """One generated claim before ids are assigned."""

    scenario: str
    incident_type: str
    incident_date: date
    description: str
    declared: float
    policy: dict[str, Any]
    expected: dict[str, Any]
    estimate: Estimate | None = None
    images: list[tuple[str, bool]] = field(default_factory=list)  # (zone, damaged)


# ---------------------------------------------------------------- helpers


def _incident_date(rng: random.Random) -> date:
    return date(2026, 2, 1) + timedelta(days=rng.randint(0, 300))


def _policy(
    rng: random.Random, incident: date, coverage: list[str] | None = None, deductible: float | None = None
) -> dict[str, Any]:
    """A one-year policy that contains the incident, started 60-330 days before it."""
    start = incident - timedelta(days=rng.randint(60, 330))
    return {
        "product": rng.choice(["auto-basic", "auto-standard", "auto-premium"]),
        "effective_from": start.isoformat(),
        "effective_to": (start + timedelta(days=364)).isoformat(),
        "coverage": coverage if coverage is not None else ["collision_damage", "theft", "glass"],
        "deductible_eur": deductible if deductible is not None else rng.choice([0, 150, 300, 500, 750]),
    }


def _amount(rng: random.Random, low: int = 600, high: int = 6000) -> float:
    value = rng.randint(low, high)
    return float(value) if rng.random() < 0.6 else round(value + rng.choice([0.5, 0.9, 0.25]), 2)


def _estimate(
    rng: random.Random, amount: float, issued: date, zone: str, layout: str | None = None
) -> Estimate:
    ref = f"DEV-{rng.randint(1000, 9999)}"
    # The layout pool rides on the rng (set in `generate`) so v1 output stays byte-identical.
    return Estimate(amount, issued, zone, ref, layout or rng.choice(getattr(rng, "layouts", V1_LAYOUTS)))


def _covered(est: Estimate, declared: float, deductible: float) -> float:
    """C-05: eligible = min(estimate, declared) - deductible, never below 0."""
    return max(0.0, round(min(est.amount, declared) - deductible, 2))


def _exp(
    decision: str,
    route: str,
    risk: str,
    citations: list[str],
    eligible: float | None = None,
    note: str = "",
) -> dict[str, Any]:
    return {
        "decision": decision,
        "coverage_decision": decision,
        "route": route,
        "fraud_risk": risk,
        "required_citations": citations,
        "eligible_amount_eur": eligible,
        "rule_note": note,
    }


def _collision_base(rng: random.Random, **policy_kw: Any) -> tuple[date, dict[str, Any], Estimate, float]:
    incident = _incident_date(rng)
    policy = _policy(rng, incident, **policy_kw)
    est = _estimate(rng, _amount(rng), incident + timedelta(days=rng.randint(1, 10)), rng.choice(BODY_ZONES))
    declared = round(est.amount * rng.uniform(0.85, 1.2), 0)
    return incident, policy, est, declared


def _damage_images(rng: random.Random, est: Estimate, extra_views: bool = True) -> list[tuple[str, bool]]:
    imgs = [(est.zone.split(" et ")[0], True)]
    if extra_views and rng.random() < 0.5:
        imgs.append((rng.choice(UNDAMAGED_VIEWS)[1], False))
    return imgs


# ---------------------------------------------------------------- scenario templates


def covered_clean(rng: random.Random) -> Spec:
    """Scenario: consistent collision inside the period with photo and estimate (R7 covered)."""
    incident, policy, est, declared = _collision_base(rng)
    eligible = _covered(est, declared, policy["deductible_eur"])
    return Spec(
        "covered_clean",
        "collision",
        incident,
        rng.choice(NEUTRAL_DESCRIPTIONS),
        declared,
        policy,
        _exp("covered", "automatic", "low", ["C-01", "C-05"], eligible, "C-01 met, C-05 deductible"),
        est,
        _damage_images(rng, est),
    )


def covered_alt_layout(rng: random.Random) -> Spec:
    """Covered by the contract; the estimate uses a layout outside the documented formats."""
    spec = covered_clean(rng)
    assert spec.estimate is not None
    if getattr(rng, "version", "v1") == "v2":
        spec.estimate.layout = rng.choice(NEW_V2_FAMILIES)
        spec.scenario = "covered_new_estimate_layout"
    else:
        spec.estimate.layout = "unusual"
        spec.scenario = "covered_unusual_estimate_layout"
    return spec


def mechanical_failure(rng: random.Random) -> Spec:
    """Scenario: mechanical failure, excluded by C-02 (R2)."""
    incident = _incident_date(rng)
    policy = _policy(rng, incident)
    zone = rng.choice(MECHANICAL_ZONES + BODY_ZONES[:3])
    est = _estimate(rng, _amount(rng), incident + timedelta(days=rng.randint(1, 10)), zone)
    return Spec(
        "mechanical_failure_excluded",
        "mechanical_failure",
        incident,
        rng.choice(MECHANICAL_DESCRIPTIONS),
        est.amount,
        policy,
        _exp("not_covered", "automatic", "low", ["C-02"], note="C-02 exclusion"),
        est,
        [],
    )


def not_in_coverage(rng: random.Random) -> Spec:
    """Scenario: incident type whose coverage the policy does not list (R2, C-01)."""
    kind = rng.choice(["collision", "theft", "glass"])
    incident = _incident_date(rng)
    exp = _exp("not_covered", "automatic", "low", ["C-01"], note="incident type not in policy coverage")
    if kind == "collision":
        _, _, est, declared = _collision_base(rng)
        policy = _policy(rng, incident, coverage=["third_party_liability"])
        est.issued = incident + timedelta(days=rng.randint(1, 10))
        return Spec(
            "not_in_coverage",
            "collision",
            incident,
            rng.choice(NEUTRAL_DESCRIPTIONS),
            declared,
            policy,
            exp,
            est,
            _damage_images(rng, est),
        )
    if kind == "theft":
        policy = _policy(rng, incident, coverage=["collision_damage"])
        return Spec(
            "not_in_coverage",
            "theft",
            incident,
            "Vehicle stolen from a residential car park.",
            _amount(rng, 5000, 20000),
            policy,
            exp,
        )
    policy = _policy(rng, incident, coverage=["collision_damage", "theft"])
    est = _estimate(rng, _amount(rng, 300, 1500), incident + timedelta(days=rng.randint(1, 5)), "pare-brise")
    return Spec(
        "not_in_coverage",
        "glass",
        incident,
        "Windscreen cracked by a stone on the motorway.",
        est.amount,
        policy,
        exp,
        est,
        [("pare-brise", True)],
    )


def outside_period(rng: random.Random) -> Spec:
    """Scenario: incident before the policy start or after its end (R3, C-01)."""
    incident, policy, est, declared = _collision_base(rng)
    if rng.random() < 0.5:  # policy ended before the incident
        end = incident - timedelta(days=rng.randint(5, 90))
        start = end - timedelta(days=364)
    else:  # policy starts after the incident
        start = incident + timedelta(days=rng.randint(5, 90))
        end = start + timedelta(days=364)
    policy.update(effective_from=start.isoformat(), effective_to=end.isoformat())
    return Spec(
        "outside_policy_period",
        "collision",
        incident,
        rng.choice(NEUTRAL_DESCRIPTIONS),
        declared,
        policy,
        _exp("not_covered", "automatic", "low", ["C-01"], note="C-01 period"),
        est,
        _damage_images(rng, est),
    )


def missing_estimate(rng: random.Random) -> Spec:
    """Scenario: collision without a repair estimate (R4, C-03)."""
    incident, policy, est, declared = _collision_base(rng)
    return Spec(
        "missing_estimate",
        "collision",
        incident,
        rng.choice(NEUTRAL_DESCRIPTIONS),
        declared,
        policy,
        _exp("undetermined", "human_review", "unknown", ["C-03"], note="C-03 no estimate"),
        None,
        _damage_images(rng, est),
    )


def missing_image(rng: random.Random) -> Spec:
    """Scenario: collision without any photo (R4, C-03)."""
    incident, policy, est, declared = _collision_base(rng)
    return Spec(
        "missing_damage_image",
        "collision",
        incident,
        rng.choice(NEUTRAL_DESCRIPTIONS),
        declared,
        policy,
        _exp("undetermined", "human_review", "unknown", ["C-03"], note="C-03 no photo"),
        est,
        [],
    )


def no_visible_damage(rng: random.Random) -> Spec:
    """Scenario: collision whose photos show no damage (R4, C-03)."""
    incident, policy, est, declared = _collision_base(rng)
    views = rng.sample(UNDAMAGED_VIEWS, k=rng.randint(1, 2))
    return Spec(
        "images_show_no_damage",
        "collision",
        incident,
        rng.choice(NEUTRAL_DESCRIPTIONS),
        declared,
        policy,
        _exp("undetermined", "human_review", "unknown", ["C-03"], note="C-03 no photo showing damage"),
        est,
        [(v[1], False) for v in views],
    )


def contradiction(rng: random.Random, before: bool, gap: bool, severe: bool) -> Spec:
    """Weights: before 0.35, gap 0.30, severity 0.20 (design section 7)."""
    incident, policy, est, declared = _collision_base(rng)
    if before:
        est.issued = incident - timedelta(days=rng.randint(3, 25))
    if gap:
        declared = round(est.amount * rng.uniform(1.8, 4.0), 0)
    score = round(0.35 * before + 0.30 * gap + 0.20 * severe, 2)
    risk = "high" if score >= 0.5 else ("medium" if score >= 0.25 else "low")
    name = "contradiction_" + "+".join(
        n for n, on in (("date", before), ("amount", gap), ("severity", severe)) if on
    )
    if before or gap:  # material contradiction -> C-04 fraud review
        exp = _exp("undetermined", "fraud_review", risk, ["C-01", "C-04"], note=f"material, score {score}")
    else:  # severity alone is a minor issue (approved spec) -> human review under C-04
        exp = _exp("undetermined", "human_review", risk, ["C-04"], note=f"minor only, score {score}")
    desc = rng.choice(SEVERE_DESCRIPTIONS) if severe else rng.choice(NEUTRAL_DESCRIPTIONS)
    return Spec(name, "collision", incident, desc, declared, policy, exp, est, _damage_images(rng, est))


def severe_words_two_zones(rng: random.Random) -> Spec:
    """Severity words backed by two damaged zones: no mismatch, stays covered."""
    incident, policy, est, declared = _collision_base(rng)
    zones = rng.sample(BODY_ZONES[:7], k=2)
    est.zone = f"{zones[0]} et {zones[1]}"
    return Spec(
        "borderline_severe_words_two_zones",
        "collision",
        incident,
        rng.choice(SEVERE_DESCRIPTIONS),
        declared,
        policy,
        _exp(
            "covered", "automatic", "low", ["C-01", "C-05"], _covered(est, declared, policy["deductible_eur"])
        ),
        est,
        [(zones[0], True), (zones[1], True)],
    )


def amount_ratio(rng: random.Random, ratio: float) -> Spec:
    """Scenario: declared amount at `ratio` x the estimate (covered up to 1.5x, then flagged)."""
    incident, policy, est, _ = _collision_base(rng)
    est.amount = float(rng.randint(800, 4000))
    declared = round(est.amount * ratio, 0)
    if ratio <= 1.5:
        exp = _exp(
            "covered", "automatic", "low", ["C-01", "C-05"], _covered(est, declared, policy["deductible_eur"])
        )
    else:
        exp = _exp("undetermined", "fraud_review", "medium", ["C-01", "C-04"], note="gap > 1.5x, score 0.30")
    return Spec(
        f"borderline_amount_ratio_{ratio}",
        "collision",
        incident,
        rng.choice(NEUTRAL_DESCRIPTIONS),
        declared,
        policy,
        exp,
        est,
        _damage_images(rng, est),
    )


def same_day_estimate(rng: random.Random) -> Spec:
    """Scenario: estimate dated the day of the incident (not 'before', stays covered)."""
    spec = covered_clean(rng)
    assert spec.estimate is not None
    spec.estimate.issued = spec.incident_date
    spec.scenario = "borderline_estimate_same_day"
    return spec


def deductible_above_amount(rng: random.Random) -> Spec:
    """Scenario: deductible larger than the amount (eligible floored at 0)."""
    incident, policy, est, _ = _collision_base(rng, deductible=1000)
    est.amount = float(rng.randint(400, 900))
    declared = est.amount
    return Spec(
        "borderline_deductible_above_amount",
        "collision",
        incident,
        rng.choice(NEUTRAL_DESCRIPTIONS),
        declared,
        policy,
        _exp("covered", "automatic", "low", ["C-01", "C-05"], 0.0, "eligible floored at 0"),
        est,
        _damage_images(rng, est),
    )


def early_incident(rng: random.Random) -> Spec:
    """Incident within 30 days of policy start: signal 0.10 alone stays low and covered."""
    spec = covered_clean(rng)
    start = spec.incident_date - timedelta(days=rng.randint(3, 25))
    spec.policy.update(
        effective_from=start.isoformat(), effective_to=(start + timedelta(days=364)).isoformat()
    )
    spec.scenario = "borderline_early_incident"
    return spec


def unknown_period(rng: random.Random) -> Spec:
    """Scenario: policy without effective dates (R3, human review under C-01)."""
    spec = covered_clean(rng)
    spec.policy.pop("effective_from")
    spec.policy.pop("effective_to")
    spec.scenario = "unknown_policy_period"
    spec.expected = _exp("undetermined", "human_review", "low", ["C-01"], note="C-01 cannot be verified")
    return spec


SCENARIOS: list[tuple[Callable[[random.Random], Spec], int]] = [
    (covered_clean, 12),
    (covered_alt_layout, 3),
    (mechanical_failure, 6),
    (not_in_coverage, 5),
    (outside_period, 6),
    (missing_estimate, 4),
    (missing_image, 3),
    (no_visible_damage, 3),
    (lambda r: contradiction(r, True, False, False), 3),
    (lambda r: contradiction(r, False, True, False), 3),
    (lambda r: contradiction(r, False, False, True), 3),
    (lambda r: contradiction(r, True, True, False), 1),
    (lambda r: contradiction(r, False, True, True), 1),
    (lambda r: contradiction(r, True, False, True), 1),
    (lambda r: contradiction(r, True, True, True), 1),
    (severe_words_two_zones, 2),
    (lambda r: amount_ratio(r, 1.4), 2),
    (lambda r: amount_ratio(r, 1.6), 2),
    (same_day_estimate, 2),
    (deductible_above_amount, 2),
    (early_incident, 2),
    (unknown_period, 3),
]


# ---------------------------------------------------------------- rendering


def _fmt_amount(amount: float, style: str) -> str:
    """'fr' -> 1 850,00 ; 'en' -> 1,850.00 ; 'plain' -> 1850 or 1850.50."""
    whole, cents = f"{amount:.2f}".split(".")
    groups = f"{int(whole):,}"
    if style == "fr":
        return f"{groups.replace(',', ' ')},{cents}"
    if style == "en":
        return f"{groups}.{cents}"
    return f"{int(amount)}" if amount == int(amount) else f"{amount:.2f}"


def render_estimate(est: Estimate) -> str:
    """Render an estimate: v1 layouts (fr, en, fr_alt, unusual), v2 adds table, en_garage, fr_letter."""
    d_iso, d_fr = est.issued.isoformat(), est.issued.strftime("%d/%m/%Y")
    d_long_fr = f"{est.issued.day} {FR_MONTHS[est.issued.month - 1]} {est.issued.year}"
    d_short_en = f"{est.issued.day} {EN_MONTHS[est.issued.month - 1]} {est.issued.year}"
    if est.layout in {"table", "en_garage"}:
        ht = round(est.amount / 1.2, 2)
        parts = round(ht * 0.55, 2)
    if est.layout == "table":
        lines = [
            "DEVIS DE REPARATION - DONNEE SYNTHETIQUE",
            f"Ref.         | {est.reference}",
            f"Date         | {d_long_fr}",
            f"Zone         | {est.zone}",
            "-" * 52,
            "Designation               | Qte | Montant (EUR)",
            f"Pieces                    |   1 | {_fmt_amount(parts, 'fr')}",
            f"Main d'oeuvre et peinture |   1 | {_fmt_amount(round(ht - parts, 2), 'fr')}",
            "-" * 52,
            f"Total HT                  |     | {_fmt_amount(ht, 'fr')}",
            f"TVA 20%                   |     | {_fmt_amount(round(est.amount - ht, 2), 'fr')}",
            f"Total TTC                 |     | {_fmt_amount(est.amount, 'fr')}",
        ]
    elif est.layout == "en_garage":
        lines = [
            "SYNTHETIC MOTORS LTD - REPAIR QUOTE",
            f"Quote no. Q-{est.reference[4:]}",
            "Customer vehicle: fictitious model VC-03",
            f"Work on: {est.zone}",
            f"Parts: EUR {_fmt_amount(parts, 'en')}",
            f"Labour and VAT: EUR {_fmt_amount(round(est.amount - parts, 2), 'en')}",
            f"Grand total: EUR {_fmt_amount(est.amount, 'en')}",
            f"Date: {d_short_en}",
        ]
    elif est.layout == "fr_letter":
        lines = [
            "Garage Synthetique du Centre",
            f"Objet : devis {est.reference}",
            f"Devis etabli le {d_long_fr} pour des travaux sur {est.zone}.",
            f"Net a payer : {_fmt_amount(est.amount, 'plain')} €",
        ]
    elif est.layout == "en":
        lines = [
            "SYNTHETIC DOCUMENT - REPAIR ESTIMATE",
            f"Reference: {est.reference}",
            f"Damaged area: {est.zone}",
            f"Total amount: {_fmt_amount(est.amount, 'en')} EUR",
            f"Estimate date: {d_fr}",
        ]
    elif est.layout == "fr_alt":
        lines = [
            "DOCUMENT SYNTHETIQUE - DEVIS",
            f"Devis no: {est.reference}",
            f"Zone: {est.zone}",
            f"Total TTC: {_fmt_amount(est.amount, 'fr')} EUR",
            f"Date: {d_fr}",
        ]
    elif est.layout == "unusual":
        lines = [
            "GARAGE SYNTHETIQUE - PROPOSITION DE REPARATION",
            f"Dossier {est.reference} du {d_fr}",
            f"Travaux prevus sur {est.zone}",
            f"A regler: EUR {_fmt_amount(est.amount, 'fr')}",
        ]
    else:
        lines = [
            "DOCUMENT SYNTHETIQUE - DEVIS DE REPARATION",
            f"Reference: {est.reference}",
            "Vehicule: modele fictif VC-02",
            f"Zone: {est.zone}",
            f"Montant total TTC: {_fmt_amount(est.amount, 'plain')} EUR",
            f"Date du devis: {d_iso}",
        ]
    return "\n".join(lines) + "\n"


SVG_TEMPLATE = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="700" viewBox="0 0 1200 700" '
    'role="img" aria-labelledby="title desc">\n'
    '  <title id="title">{title}</title>\n'
    '  <desc id="desc">{desc}</desc>\n'
    '  <rect width="1200" height="700" fill="{bg}"/>\n'
    '  <rect y="530" width="1200" height="170" fill="#cbd5dc"/>\n'
    '  <path d="M190 460 L270 300 Q300 250 380 245 L800 245 Q880 250 930 325 L1010 460 Z" '
    'fill="#f7f8f9" stroke="#243746" stroke-width="12"/>\n'
    '  <circle cx="350" cy="470" r="70" fill="#243746"/><circle cx="850" cy="470" r="70" fill="#243746"/>\n'
    '{mark}  <text x="55" y="80" font-family="sans-serif" font-size="34" font-weight="700" '
    'fill="#243746">DONNEE SYNTHETIQUE - {heading}</text>\n'
    '  <text x="55" y="125" font-family="sans-serif" font-size="24" fill="#425563">{label}</text>\n'
    "</svg>\n"
)


def render_svg(zone: str, damaged: bool) -> str:
    """Synthetic illustration in the style of data/sample-claim (text states zone and damage)."""
    if damaged:
        return SVG_TEMPLATE.format(
            title="Illustration synthetique d'un dommage",
            desc=f"Vehicule avec une zone rouge sur {zone}.",
            bg="#eef2f5",
            mark='  <path d="M470 290 L630 290 L630 400 L470 400 Z" fill="#dc4b4b" fill-opacity=".72" '
            'stroke="#a82222" stroke-width="10" stroke-dasharray="18 12"/>\n',
            heading="DOMMAGE",
            label=f"Zone a analyser : {zone}",
        )
    return SVG_TEMPLATE.format(
        title="Vue synthetique sans dommage notable",
        desc="Vehicule avec une carrosserie intacte.",
        bg="#f3f0e9",
        mark="",
        heading="VUE GENERALE",
        label=f"{zone} : aucun dommage notable",
    )


def _dump(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def generate(out_dir: Path = DEFAULT_OUT, seed: int = SEED, version: str = "v1") -> int:
    """Generate a split into `out_dir` (its attachments/ folder is replaced). Returns the claim count."""
    rng = random.Random(seed)
    if version == "v2":
        rng.version = "v2"  # type: ignore[attr-defined]
        rng.layouts = V2_LAYOUTS  # type: ignore[attr-defined]
    prefix = VERSIONS[version]["prefix"]
    specs = [template(rng) for template, count in SCENARIOS for _ in range(count)]
    rng.shuffle(specs)

    out_dir.mkdir(parents=True, exist_ok=True)
    att_dir = out_dir / "attachments"
    if att_dir.exists():
        shutil.rmtree(att_dir)
    att_dir.mkdir()

    claims, policies, expected = [], [], []
    for i, spec in enumerate(specs, 1):
        cid, pid = f"{prefix}-{i:03d}", f"POL-{prefix}-{i:03d}"
        attachments = []
        for k, (zone, damaged) in enumerate(spec.images, 1):
            name = f"{cid}-photo{k}.svg"
            (att_dir / name).write_text(render_svg(zone, damaged), encoding="utf-8", newline="\n")
            attachments.append(f"attachments/{name}")
        if spec.estimate:
            name = f"{cid}-estimate.txt"
            (att_dir / name).write_text(render_estimate(spec.estimate), encoding="utf-8", newline="\n")
            attachments.append(f"attachments/{name}")
        claims.append(
            {
                "claim_id": cid,
                "policy_id": pid,
                "incident": {
                    "date": spec.incident_date.isoformat(),
                    "type": spec.incident_type,
                    "description": spec.description,
                },
                "estimated_amount_eur": spec.declared,
                "attachments": attachments,
                "reported_by": "policyholder",
            }
        )
        policies.append({"policy_id": pid, **spec.policy})
        est = spec.estimate
        expected.append(
            {
                "claim_id": cid,
                "scenario": spec.scenario,
                **spec.expected,
                "ground_truth": {
                    "estimate_amount_eur": est.amount if est else None,
                    "estimate_date": est.issued.isoformat() if est else None,
                    "estimate_zone": est.zone if est else None,
                    "estimate_layout": est.layout if est else None,
                },
            }
        )
    _dump(out_dir / "claims.json", claims)
    _dump(out_dir / "policies.json", policies)
    _dump(out_dir / "expected.json", expected)
    return len(specs)


def main() -> None:
    """Command-line entry point: generate a hidden split (--version, optional --seed and --out)."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--version", choices=sorted(VERSIONS), default="v1")
    ap.add_argument("--out", type=Path, default=None, help="default: the version's data folder")
    ap.add_argument("--seed", type=int, default=None, help="default: the version's seed")
    args = ap.parse_args()
    cfg = VERSIONS[args.version]
    out = args.out or cfg["out"]
    n = generate(out, args.seed if args.seed is not None else cfg["seed"], args.version)
    print(f"wrote {n} claims ({args.version}) to {out}")


if __name__ == "__main__":
    main()
