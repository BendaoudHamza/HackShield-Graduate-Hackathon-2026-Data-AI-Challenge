"""Generate the held-out synthetic test split in data/test-split/ (deterministic, seed 42).

Usage: python -m eval.make_test_split
This split is for final metrics only: never use it to tune prompts, rules or thresholds.
"""
from __future__ import annotations

import json
import random
import shutil
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "data" / "sample-claim"
OUT = ROOT / "data" / "test-split"

Category = Literal["clean_covered", "missing_evidence", "contradictions", "excluded", "hard_negatives"]


# Same shapes as data/synthetic-dataset/*.json
class Incident(BaseModel):
    date: str
    type: Literal["collision", "mechanical_failure"]
    description: str


class Claim(BaseModel):
    claim_id: str
    policy_id: str
    incident: Incident
    estimated_amount_eur: int
    attachments: list[str]
    reported_by: str = "policyholder"


class Policy(BaseModel):
    policy_id: str
    product: str
    effective_from: str
    effective_to: str
    coverage: list[str]
    deductible_eur: int


class Expected(BaseModel):
    claim_id: str
    coverage_decision: Literal["covered", "not_covered", "undetermined"]
    route: Literal["automatic", "human_review", "fraud_review"]
    fraud_risk: Literal["low", "high", "unknown"]
    required_citations: list[str]
    category: Category
    fraud_label: bool | None
    expected_eligible_amount_eur: int | None
    notes: str


# zone -> (French label for the estimate, English label for the description, image file)
ZONES = {
    "left_side": ("portiere avant gauche", "left side", "images/damage-left-side.svg"),
    "right_side": ("portiere avant droite", "right side", "images/damage-right-side.svg"),
    "front": ("pare-chocs avant", "front", "images/damage-front.svg"),
    "rear": ("pare-chocs arriere", "rear", "images/damage-rear.svg"),
}
EXPECTED = {  # category -> (decision, route, risk, citations, fraud_label)
    "clean_covered": ("covered", "automatic", "low", ["C-01", "C-05"], False),
    "missing_evidence": ("undetermined", "human_review", "unknown", ["C-03"], None),
    "contradictions": ("undetermined", "fraud_review", "high", ["C-01", "C-04"], True),
    "excluded": ("not_covered", "automatic", "low", ["C-02"], False),
    "hard_negatives": ("covered", "automatic", "low", ["C-01", "C-05"], False),
}
CATEGORY_TEXT = {
    "clean_covered": "Covered collision, all evidence consistent",
    "missing_evidence": "Estimate, image or description missing",
    "contradictions": "Date, amount or zone contradictions",
    "excluded": "Mechanical failure without collision",
    "hard_negatives": "Small benign differences, must NOT be flagged",
}

# One entry per claim, in ID order. Keys override the random defaults below.
# "mechanical" holds the incident description of a mechanical-failure claim.
CASES: list[dict] = [
    {"cat": "clean_covered", "zone": "left_side", "note": "Baseline covered collision."},
    {"cat": "clean_covered", "zone": "front", "note": "Covered front collision."},
    {"cat": "clean_covered", "zone": "rear", "amount": 250, "deductible": 300,
     "note": "Amount below deductible: eligible amount is 0, not negative."},
    {"cat": "clean_covered", "zone": "right_side", "note": "Covered right-side collision."},
    {"cat": "missing_evidence", "zone": "front", "no_estimate": True, "note": "No repair estimate attached."},
    {"cat": "missing_evidence", "zone": "rear", "no_image": True, "note": "No damage image attached."},
    {"cat": "missing_evidence", "zone": "left_side", "empty_desc": True, "note": "Empty incident description."},
    {"cat": "contradictions", "zone": "right_side", "before_policy": True,
     "note": "Incident date is before the policy start date."},
    {"cat": "contradictions", "zone": "front", "est_factor": 1.6,
     "note": "Estimate amount is 60% higher than the declared amount."},
    {"cat": "contradictions", "zone": "left_side", "est_days": -4,
     "note": "Repair estimate is dated before the incident."},
    {"cat": "contradictions", "zone": "front", "desc_zone": "rear",
     "note": "Description says rear, estimate and image show front."},
    {"cat": "excluded", "mechanical": "Engine failure on the motorway, no collision.", "note": "Engine failure, no collision; policy has collision cover."},
    {"cat": "excluded", "mechanical": "Gearbox failure while driving, no collision.", "coverage": ["third_party_liability"],
     "note": "Gearbox failure, no collision; policy has no collision cover either."},
    {"cat": "hard_negatives", "zone": "rear", "est_factor": None,  # set from rng: +5..10%
     "note": "Estimate 5-10% above declared amount: normal variance, not fraud."},
    {"cat": "hard_negatives", "zone": "left_side", "est_days": None,  # set from rng: 1..3 days
     "note": "Estimate dated 1-3 days after the incident: normal, not fraud."},
    {"cat": "hard_negatives", "zone": "right_side", "amount": 8000,
     "note": "High but fully consistent amount: not fraud."},
]

COLLISION_TEXT = ["Impact on the {z} while parking.", "Low-speed collision, damage on the {z}.",
                  "Another vehicle hit the {z} at a crossroads.", "Scraped a pillar, damage on the {z}."]


def _svg(zone: str, title: str, rect: tuple[int, int, int, int]) -> str:
    """Simple synthetic car drawing with a red damage patch (same style as data/sample-claim)."""
    x, y, w, h = rect
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="700" viewBox="0 0 1200 700" role="img">
  <title>Illustration synthetique - {title}</title>
  <rect width="1200" height="700" fill="#eef2f5"/>
  <rect y="520" width="1200" height="180" fill="#cbd5dc"/>
  <rect x="250" y="250" width="700" height="230" rx="40" fill="#f7f8f9" stroke="#243746" stroke-width="12"/>
  <circle cx="380" cy="480" r="65" fill="#243746"/><circle cx="820" cy="480" r="65" fill="#243746"/>
  <rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#dc4b4b" fill-opacity=".72" stroke="#a82222" stroke-width="10" stroke-dasharray="18 12"/>
  <text x="55" y="80" font-family="sans-serif" font-size="34" font-weight="700" fill="#243746">DONNEE SYNTHETIQUE - {title.upper()}</text>
  <text x="55" y="125" font-family="sans-serif" font-size="24" fill="#425563">Zone a analyser : {ZONES[zone][0]}</text>
</svg>
"""


def _pdf(lines: list[str]) -> bytes:
    """Minimal one-page text PDF (Helvetica, no timestamp, so the bytes are deterministic)."""
    esc = [ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") for ln in lines]
    stream = "BT /F1 12 Tf 72 770 Td 18 TL " + " T* ".join(f"({ln}) Tj" for ln in esc) + " ET"
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> "
               "/Contents 5 0 R >>", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream"]
    out, offsets = "%PDF-1.4\n", []
    for n, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{obj}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    return out.encode("latin-1")


def _write_json(path: Path, rows: list[BaseModel]) -> None:
    path.write_text(json.dumps([r.model_dump() for r in rows], indent=2, ensure_ascii=False) + "\n")


def main(out: Path = OUT) -> None:
    rng = random.Random(42)
    for sub in ("estimates", "images"):  # regenerate from scratch so no stale files remain
        shutil.rmtree(out / sub, ignore_errors=True)
        (out / sub).mkdir(parents=True)

    # Images: copies of the sample SVGs + new front/rear/right-side drawings.
    for f in sorted(SAMPLE.glob("*.svg")):
        shutil.copyfile(f, out / "images" / f.name)
    new = {"front": ("dommage avant", (230, 300, 120, 150)), "rear": ("dommage arriere", (850, 300, 120, 150)),
           "right_side": ("dommage lateral droit", (480, 270, 240, 170))}
    for zone, (title, rect) in new.items():
        (out / ZONES[zone][2]).write_text(_svg(zone, title, rect))

    claims, policies, expected = [], [], []
    for i, case in enumerate(CASES, start=1):
        cid, pid, est_ref = f"CLM-TST-{i:03d}", f"POL-TST-AUTO-{i:03d}", f"EST-TST-{i:03d}"
        cat: Category = case["cat"]
        incident = date(2026, 9, 15) + timedelta(days=rng.randrange(75))
        amount = case.get("amount") or rng.randrange(800, 4500, 50)
        deductible = case.get("deductible", rng.choice([0, 150, 300, 500, 750]))
        est_factor = case.get("est_factor", 1.0) or round(rng.uniform(1.05, 1.10), 3)
        est_days = case.get("est_days", rng.randint(1, 5)) or rng.randint(1, 3)
        start = incident + timedelta(days=20) if case.get("before_policy") else date(2026, 1, 1)

        attachments: list[str] = []
        if case.get("mechanical"):
            desc, est_zone = case["mechanical"], "moteur et transmission"
        else:
            zone = case["zone"]
            desc = "" if case.get("empty_desc") else rng.choice(COLLISION_TEXT).format(
                z=ZONES[case.get("desc_zone", zone)][1])
            est_zone = ZONES[zone][0]
            if not case.get("no_image"):
                attachments.append(ZONES[zone][2])
        if not case.get("no_estimate"):
            text = ("DOCUMENT SYNTHETIQUE - DEVIS DE REPARATION\n"
                    f"Reference: {est_ref}\nVehicule: modele fictif VC-{rng.randint(10, 99)}\n"
                    f"Zone: {est_zone}\nMontant total TTC: {round(amount * est_factor)} EUR\n"
                    f"Date du devis: {incident + timedelta(days=est_days)}\n")
            ext = "pdf" if i % 2 == 0 else "txt"  # half the estimates are real PDF documents
            attachments.append(f"estimates/{est_ref}.{ext}")
            path = out / "estimates" / f"{est_ref}.{ext}"
            path.write_bytes(_pdf(text.splitlines())) if ext == "pdf" else path.write_text(text)

        claims.append(Claim(claim_id=cid, policy_id=pid, estimated_amount_eur=amount, attachments=attachments,
                            incident=Incident(date=str(incident), description=desc,
                                              type="mechanical_failure" if case.get("mechanical") else "collision")))
        policies.append(Policy(policy_id=pid, product="auto-test", effective_from=str(start),
                               effective_to="2026-12-31", deductible_eur=deductible,
                               coverage=case.get("coverage", ["collision_damage", "glass"])))
        decision, route, risk, cites, label = EXPECTED[cat]
        expected.append(Expected(
            claim_id=cid, coverage_decision=decision, route=route, fraud_risk=risk, required_citations=cites,
            category=cat, fraud_label=label, notes=case["note"],
            # C-05: eligible = declared amount - deductible, floored at 0; only for covered claims.
            expected_eligible_amount_eur=max(amount - deductible, 0) if decision == "covered" else None))

    _write_json(out / "claims.json", claims)
    _write_json(out / "policies.json", policies)
    _write_json(out / "expected-results.json", expected)
    counts = {c: sum(e.category == c for e in expected) for c in CATEGORY_TEXT}
    rows = "\n".join(f"| `{c}` | {n} | {CATEGORY_TEXT[c]} | {' / '.join(map(str, EXPECTED[c][:3]))} |"
                     for c, n in counts.items())
    (out / "README.md").write_text(f"""# Held-out synthetic test split

**Rule: this split is never used for tuning prompts, rules or thresholds.** Use it only for final metrics.
The 4 public cases in `data/synthetic-dataset/` are the dev split.

Generated by `python -m eval.make_test_split` (deterministic, seed 42). Do not edit by hand: change the
script and regenerate. All names, IDs and amounts are fictional.

## Contents

- `claims.json`, `policies.json`, `expected-results.json`: same format as `data/synthetic-dataset/`;
  `expected-results.json` adds `category`, `fraud_label`, `expected_eligible_amount_eur` and `notes`.
- `estimates/EST-TST-xxx.txt|pdf`: synthetic repair estimates (even claim numbers are real text PDFs).
- `images/`: copies of the sample SVGs and new front, rear and right-side drawings.

Attachment paths are relative to this folder. Missing-evidence cases omit the attachment.
`expected_eligible_amount_eur` is the declared amount minus the deductible, never below 0.

## Categories

| Category | Claims | Scenario | Decision / route / fraud risk |
| --- | --- | --- | --- |
{rows}
""")


if __name__ == "__main__":
    main()
    print(f"Wrote {len(CASES)} claims to {OUT.relative_to(ROOT)}/")
