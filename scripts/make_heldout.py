#!/usr/bin/env python3
"""Generate the frozen VeriClaim held-out split without running the pipeline."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Literal
from xml.sax.saxutils import escape

import pymupdf

DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "data" / "heldout"
FIRST_INCIDENT = date(2026, 8, 1)
LEFT = "portiere avant gauche"
RIGHT = "portiere avant droite"
FRONT = "pare-chocs avant"
REAR = "pare-chocs arriere"
FENDER = "aile avant gauche"
ENGINE = "moteur"
Photo = Literal["left", "right", "front", "rear", "left_and_fender", "front_clear"]
DocumentFormat = Literal["text", "pdf", "two_page", "scan", "truncated", "empty", "other_text"]


@dataclass(frozen=True)
class Estimate:
    amount: float | None = None
    zones: tuple[str, ...] = ()
    format: DocumentFormat = "text"
    day_offset: int = 2
    amount_text: str | None = None
    english: bool = False
    second_total: float | None = None

    def estimate_date(self, incident_date: date) -> str:
        return (incident_date + timedelta(days=self.day_offset)).isoformat()


@dataclass(frozen=True)
class Expected:
    decision: str
    route: str
    risk: str
    citations: tuple[str, ...]
    errors: tuple[str, ...] = ()


COVERED = Expected("covered", "automatic", "low", ("C-01", "C-05"))
EXCLUDED = Expected("not_covered", "automatic", "low", ("C-02",))
OUT_OF_COVERAGE = Expected("not_covered", "automatic", "low", ("C-01",))
MISSING = Expected("undetermined", "human_review", "unknown", ("C-03",))
FAILED = Expected("undetermined", "human_review", "unknown", ("C-03",), ("extraction_failed",))
LOW_QUALITY = Expected("undetermined", "human_review", "unknown", ("C-03",), ("low_quality",))
FRAUD_LOW = Expected("undetermined", "fraud_review", "low", ("C-01", "C-04"))
FRAUD_MEDIUM = Expected("undetermined", "fraud_review", "medium", ("C-01", "C-04"))
FRAUD_HIGH = Expected("undetermined", "fraud_review", "high", ("C-01", "C-04"))
VISUAL_REVIEW = Expected("undetermined", "human_review", "low", ("C-03",))
AMOUNT_REVIEW = Expected("undetermined", "human_review", "low", ("C-01",))


@dataclass(frozen=True)
class Case:
    number: int
    policy: int
    description: str
    declared_amount: float
    estimate: Estimate | None
    photo: Photo | None
    expected: Expected
    notes: str
    incident_type: str = "collision"
    declaration_delay: int = 2
    image_ablation_sensitive: bool = False


CASES = {
    "clean_covered": (
        Case(1, 1, "A parking gate caught the left front door as the vehicle left a bay.", 1275,
             Estimate(1275, (LEFT,)), "left", COVERED,
             "The text estimate and left door diagram support the declared parking collision."),
        Case(2, 2, "The front bumper struck a low bollard while entering a parking ramp.", 2460,
             Estimate(2460, (FRONT,), "pdf"), "front", COVERED,
             "A digital estimate and front view document the same bumper damage."),
        Case(3, 3, "The rear bumper contacted a loading platform while reversing.", 1720,
             Estimate(1720, (REAR,), "pdf", day_offset=0), "rear", COVERED,
             "The estimate was issued on the incident date and the rear view corroborates the damage."),
        Case(4, 4, "A trolley rolled into the front passenger door in a staging area.", 2125,
             Estimate(2125, (RIGHT,), english=True), "right", COVERED,
             "The English-labelled text estimate names the same door shown in the diagram."),
        Case(5, 5, "A barrier swung shut against the left front door at a vehicle exit.", 1850.50,
             Estimate(1850.50, (LEFT,), "pdf", amount_text="1 850,50"), "left", COVERED,
             "The French thousands and decimal separators represent a repair total of 1850.50 EUR."),
        Case(6, 6, "The rear bumper hit the end stop of a vehicle transport ramp.", 1850,
             Estimate(1850, (REAR,), amount_text="1,850.00", english=True), "rear", COVERED,
             "The US-formatted repair total is 1850 EUR and the rear damage is corroborated."),
        Case(7, 7, "The front bumper clipped a concrete divider during a tight turn.", 3275,
             Estimate(3275, (FRONT,), "two_page"), "front", COVERED,
             "The digital estimate has the total on page one and the date and zone on page two."),
        Case(8, 8, "A low-speed sideswipe scraped the left front fender and left front door.", 4090,
             Estimate(4090, (FENDER, LEFT), "pdf"), "left_and_fender", COVERED,
             "The estimate lists two adjoining damage zones that are both marked in the side view."),
    ),
    "coverage_exclusion": (
        Case(9, 1, "The engine stopped during a stationary test without contact with another object.", 2680,
             Estimate(2680, (ENGINE,), "pdf"), None, EXCLUDED,
             "The engine-only estimate agrees with the reported non-collision mechanical failure.",
             incident_type="mechanical_failure"),
        Case(10, 3, "The engine lost power during idling and no impact occurred.", 1460,
             Estimate(1460, (RIGHT,)), None, EXCLUDED,
             "The exterior panel estimate contradicts the mechanical report while the exclusion still applies.",
             incident_type="mechanical_failure"),
        Case(11, 9, "The rear bumper hit a fixed post while backing out of a service bay.", 2160,
             Estimate(2160, (REAR,), "pdf"), "rear", OUT_OF_COVERAGE,
             "The estimate and diagram agree but the collision occurred after the policy expired."),
        Case(12, 10, "The front bumper hit the edge of a raised ramp at low speed.", 2390,
             Estimate(2390, (FRONT,)), "front", OUT_OF_COVERAGE,
             "The collision is corroborated but the policy provides only third-party liability."),
    ),
    "missing_or_degraded": (
        Case(13, 2, "The left front door brushed a fixed guide rail in a narrow passage.", 1490,
             None, "left", MISSING,
             "A side diagram is supplied without a repair estimate."),
        Case(14, 4, "A sliding barrier struck the right front door while the vehicle was still.", 2050,
             Estimate(2050, (RIGHT,), "pdf"), None, MISSING,
             "A readable repair estimate is supplied without a damage photo."),
        Case(15, 5, "The rear bumper contacted a low wall at the end of a reversing maneuver.", 2580,
             Estimate(format="truncated"), "rear", FAILED,
             "The estimate PDF ends inside its catalog and leaves the independent form and policy facts usable."),
        Case(16, 6, "The front bumper hit a wheel stop while approaching a service stall.", 1335,
             Estimate(format="empty"), "front", LOW_QUALITY,
             "The zero-byte PDF has an estimate filename but provides no evidence of the repair cost."),
        Case(17, 7, "The right front door struck the end of a fixed barrier as it opened.", 1870,
             Estimate(format="other_text"), "right", FAILED,
             "The plain-text attachment is a workshop access notice without any repair estimate fields."),
        Case(18, 8, "The front bumper came into contact with a stationary workshop cart.", 2875,
             Estimate(2875, (FRONT,), "scan", english=True), "front", COVERED,
             "The corroborated estimate is a PNG-only scan whose repair facts require OCR."),
    ),
    "material_fraud_review": (
        Case(19, 1, "The rear bumper struck a concrete block while leaving a turning area.", 2080,
             Estimate(2080, (REAR,), "pdf", day_offset=-3), "rear", FRAUD_MEDIUM,
             "The estimate predates the impact even though its total and zone agree with the declaration."),
        Case(20, 2, "The front bumper struck a steel post beside a vehicle lane.", 7350,
             Estimate(2350, (FRONT,), day_offset=-6), "front", FRAUD_HIGH,
             "The estimate predates the collision and documents a substantially lower total than declared."),
        Case(21, 3, "The left front door was damaged by contact with a swinging access gate.", 6800,
             Estimate(1950, (LEFT,), "pdf"), "left", FRAUD_MEDIUM,
             "The declared 6800 EUR conflicts materially with the timely estimate of 1950 EUR."),
        Case(22, 4, "The right front door scraped a ramp rail during a loading maneuver.", 2140,
             Estimate(2140, (RIGHT,), "pdf", second_total=4980), "right", FRAUD_MEDIUM,
             "One PDF gives both 2140 EUR and 4980 EUR as the total for the same repairs."),
        Case(23, 11, "The rear bumper struck a movable platform when reversing into position.", 2640,
             Estimate(2640, (REAR,), "pdf", day_offset=-4), "rear", FRAUD_MEDIUM,
             "A backdated estimate accompanies a policy in effect for 13 days and a declaration filed 42 days later.",
             declaration_delay=42),
        Case(24, 5, "The right front door was struck by a rolling platform in a vehicle bay.", 1000,
             Estimate(3300, (RIGHT,), day_offset=-2), "right", FRAUD_HIGH,
             "The declared amount is below a third of the documented total and the estimate predates the impact."),
        Case(25, 11, "The front bumper was crushed in a head-on impact with a low steel barrier.", 5800,
             Estimate(2100, (FRONT,), "pdf"), "front_clear", FRAUD_MEDIUM,
             "The intact front bumper and lower estimate conflict with the reported damage on a recently started policy."),
    ),
    "image_cross_modal": (
        Case(26, 6, "A front impact with a loading stand left the front bumper visibly cracked.", 1900,
             Estimate(1900, (FRONT,)), "front_clear", FRAUD_LOW,
             "The front view shows an intact bumper in the same zone stated as damaged by the form and estimate.",
             image_ablation_sensitive=True),
        Case(27, 7, "A head-on collision with a ramp stop damaged the front bumper only.", 2230,
             Estimate(2230, (FRONT,), "pdf"), "rear", FRAUD_LOW,
             "The attached rear damage diagram contradicts the front-only collision and repair estimate.",
             image_ablation_sensitive=True),
        Case(28, 8, "A barrier rubbed against the left front door while the vehicle approached a bay.", 1680,
             Estimate(1680, (LEFT,)), "front_clear", VISUAL_REVIEW,
             "The intact front view leaves the left door named by the estimate outside the frame.",
             image_ablation_sensitive=True),
        Case(29, 1, "The front bumper was visibly dented after contact with a loading dock guide.", 2450,
             None, "front_clear", MISSING,
             "The estimate is missing so the clear front bumper cannot override the evidence requirement."),
    ),
    "benign_boundary": (
        Case(30, 2, "The rear bumper brushed a concrete edge during a three-point turn.", 2200,
             Estimate(1800, (REAR,), "pdf"), "rear", AMOUNT_REVIEW,
             "The 2200 EUR declaration and 1800 EUR estimate differ modestly and the rear view agrees."),
        Case(31, 3, "The left front door scraped a short rail when leaving a work bay.", 2010,
             Estimate(2010, (LEFT,), "pdf"), "left", COVERED,
             "The declaration arrived 35 days after the incident with a consistent estimate and side view.",
             declaration_delay=35),
        Case(32, 12, "The right front door struck a safety rail when opened beside a ramp.", 2100,
             Estimate(1700, (RIGHT,)), "right", AMOUNT_REVIEW,
             "The policy started 12 days before the collision and the declaration exceeds the estimate by 400 EUR."),
    ),
}


def make_policies() -> list[dict]:
    policies = []
    for number, deductible in enumerate((200, 250, 300, 350, 400, 500, 600, 750, 400, 0, 500, 300), 1):
        third_party = number == 10
        policies.append({
            "policy_id": f"POL-HOLD-AUTO-{number:03d}",
            "product": "auto-basic" if third_party else "auto-standard",
            "effective_from": {11: "2026-08-10", 12: "2026-08-20"}.get(number, "2026-01-01"),
            "effective_to": "2026-07-31" if number == 9 else "2026-12-31",
            "coverage": ["third_party_liability" if third_party else "collision_damage"],
            "deductible_eur": deductible,
        })
    return policies


def estimate_pages(case: Case, incident: date, estimate: Estimate) -> list[list[str]]:
    heading = "SYNTHETIC DOCUMENT - REPAIR ESTIMATE" if estimate.english else "DOCUMENT SYNTHETIQUE - DEVIS DE REPARATION"
    vehicle_label = "Vehicle" if estimate.english else "Vehicule"
    amount_label = "Total amount" if estimate.english else "Montant total TTC"
    date_label = "Estimate date" if estimate.english else "Date du devis"
    amount = estimate.amount_text or f"{estimate.amount:g}"
    first = [heading, f"Reference: DEV-H{case.number:03d}", f"{vehicle_label}: VC-H{case.number:02d}",
             f"{amount_label}: {amount} EUR"]
    if estimate.second_total is not None:
        first.append(f"{amount_label}: {estimate.second_total:g} EUR")
    details = [f"{date_label}: {estimate.estimate_date(incident)}", f"Zone: {', '.join(estimate.zones)}"]
    if estimate.format == "two_page":
        return [first, [f"Annexe de reparation DEV-H{case.number:03d}", *details]]
    return [first + details]


def write_pdf(path: Path, pages: list[list[str]], *, scanned: bool) -> None:
    with pymupdf.open() as digital:
        for lines in pages:
            page = digital.new_page(width=595, height=842)
            for row, line in enumerate(lines):
                page.insert_text((52, 85 + 34 * row), line, fontname="helv", fontsize=18)
        metadata = {"title": "VeriClaim synthetic repair estimate", "creator": "scripts/make_heldout.py",
                    "creationDate": "", "modDate": ""}
        if scanned:
            raster = digital[0].get_pixmap(dpi=180, alpha=False).tobytes("png")
            with pymupdf.open() as scan:
                page = scan.new_page(width=595, height=842)
                page.insert_image(page.rect, stream=raster)
                scan.set_metadata(metadata)
                scan.save(path, deflate=True, no_new_id=True)
        else:
            digital.set_metadata(metadata)
            digital.save(path, deflate=True, no_new_id=True)


def write_estimate(root: Path, case: Case, incident: date, estimate: Estimate) -> Path:
    extension = "txt" if estimate.format in ("text", "other_text") else "pdf"
    name = "workshop-notice" if estimate.format == "other_text" else "repair-estimate"
    path = Path("attachments") / f"hold-{case.number:03d}-{name}.{extension}"
    target = root / path
    if estimate.format == "empty":
        target.write_bytes(b"")
    elif estimate.format == "truncated":
        target.write_bytes(b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R")
    elif estimate.format == "other_text":
        target.write_text(
            "DOCUMENT SYNTHETIQUE - ACCES ATELIER\nReference: DEV-H017\n"
            "Le portail de service est ferme pendant les inventaires.\n",
            encoding="utf-8", newline="\n",
        )
    else:
        pages = estimate_pages(case, incident, estimate)
        if estimate.format == "text":
            target.write_text("\n".join(pages[0]) + "\n", encoding="utf-8", newline="\n")
        else:
            write_pdf(target, pages, scanned=estimate.format == "scan")
    return path


SIDE_VIEW = """\
    <path d="M170 440 L235 390 L325 270 Q370 220 460 220 H746 Q828 225 899 318 L958 375 L1042 404 L1042 506 H170 Z"
      fill="#f7f8fa" stroke="#243746" stroke-width="12"/>
    <path d="M328 374 L392 274 Q417 244 462 244 H626 V374 Z M649 244 H735 Q797 246 855 318 L900 374 H649 Z"
      fill="#a9c5d6" stroke="#243746" stroke-width="8"/>
    <path d="M639 382 V479 M454 381 V480 H796 L842 406" fill="none" stroke="#718898" stroke-width="7"/>
    <circle cx="322" cy="506" r="71" fill="#243746"/><circle cx="322" cy="506" r="33" fill="#d9e1e6"/>
    <circle cx="894" cy="506" r="71" fill="#243746"/><circle cx="894" cy="506" r="33" fill="#d9e1e6"/>"""
END_VIEW = """\
    <path d="M230 475 L298 280 Q331 205 410 182 H790 Q869 205 902 280 L970 475 L955 525 H245 Z"
      fill="#f7f8fa" stroke="#243746" stroke-width="12"/>
    <path d="M362 254 Q600 184 838 254 L790 354 H410 Z" fill="#a9c5d6" stroke="#243746" stroke-width="9"/>
    <rect x="336" y="371" width="105" height="40" rx="14" fill="#8caaba" stroke="#243746" stroke-width="7"/>
    <rect x="759" y="371" width="105" height="40" rx="14" fill="#8caaba" stroke="#243746" stroke-width="7"/>"""
FRONT_BUMPER = "M272 438 Q600 477 928 438 L944 504 Q600 557 256 504 Z"
REAR_BUMPER = "M274 427 H926 L954 500 Q600 539 246 500 Z"
DOOR = "M469 383 H625 V478 H469 Z"
LEFT_FENDER = "M257 392 H441 V474 H403 Q365 414 311 430 L257 450 Z"


def damage_marker(region: str, scratch: str) -> str:
    return (f'<path d="{region}" fill="#e11d48" stroke="#dc2626" stroke-width="8"/>'
            f'<path d="{scratch}" fill="none" stroke="#fff" stroke-width="8"/>')


def write_photo(root: Path, number: int, photo: Photo) -> Path:
    if photo in ("left", "right", "left_and_fender"):
        view = "laterale droite" if photo == "right" else "laterale gauche"
        zones = RIGHT if photo == "right" else LEFT
        body = SIDE_VIEW + damage_marker(DOOR, "M496 412 l33 31 30 -34 34 31")
        if photo == "left_and_fender":
            zones = f"{FENDER} et {LEFT}"
            body += damage_marker(LEFT_FENDER, "M351 412 l25 17 21 -16 23 31")
        if photo == "right":
            body = f'<g transform="translate(1200 0) scale(-1 1)">{body}</g>'
    else:
        view, zones = ("arriere", REAR) if photo == "rear" else ("avant", FRONT)
        bumper = REAR_BUMPER if photo == "rear" else FRONT_BUMPER
        body = END_VIEW
        if photo == "front_clear":
            body += f'<path d="{bumper}" fill="#8caaba" stroke="#243746" stroke-width="9"/>'
        else:
            body += damage_marker(bumper, "M474 473 l62 21 53 -22 62 23 59 -26")

    if photo == "front_clear":
        title = "Vue avant synthetique sans dommage notable"
        description = "Vehicule vu de face avec un pare-chocs avant intact et sans dommage visible."
        caption = "Pare-chocs avant intact"
    else:
        title = f"Vue {view} synthetique avec dommage visible"
        description = f"Une zone rouge marque le dommage sur {zones} dans la vue {view} du vehicule."
        caption = f"Zone endommagee - {zones}"
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="700" viewBox="0 0 1200 700"
     role="img" aria-labelledby="title desc">
  <title id="title">{escape(title)}</title>
  <desc id="desc">{escape(description)}</desc>
  <rect width="1200" height="700" fill="#eef2f5"/>
  <rect y="530" width="1200" height="170" fill="#cbd5dc"/>
  {body}
  <text x="58" y="78" font-family="sans-serif" font-size="34" font-weight="700" fill="#243746">DONNEE SYNTHETIQUE - VC-H{number:02d}</text>
  <text x="58" y="125" font-family="sans-serif" font-size="24" fill="#425563">{escape(caption)}</text>
</svg>
'''
    view_slug = photo.replace("_", "-")
    path = Path("attachments") / f"hold-{number:03d}-view-{view_slug}.svg"
    (root / path).write_text(svg, encoding="utf-8", newline="\n")
    return path


README = """\
# Frozen synthetic held-out split

This split contains 32 hand-authored synthetic auto claims and 12 synthetic policies. All
identifiers, incident descriptions, repair documents, and vehicle illustrations originate in
`scripts/make_heldout.py` and contain zero personal data. The split shares no claim IDs,
policy IDs, or attachments with public development claims `CLM-SYN-001` through `CLM-SYN-004`
or sample claim `CLM-DEMO-001`.

| Claims | Category | Count |
| --- | --- | ---: |
| 001–008 | Clean covered | 8 |
| 009–012 | Coverage exclusions | 4 |
| 013–018 | Missing or degraded evidence and document perturbations | 6 |
| 019–025 | Material fraud-review signals | 7 |
| 026–029 | Image and document agreement or conflict | 4 |
| 030–032 | Benign signals and decision boundaries | 3 |

`claims.json` and `policies.json` are pipeline inputs. `labels.json` records expectations
set from the fixture facts and repository policy rules before running the decision evaluator.
Keep these cases out of tuning. `expected_error_states` records intake and extraction errors.
The decision route records review requirements. `needs_fraud_review` identifies cases that
should be referred for investigation.

`expected_extraction` records the first stated amount, ISO estimate date, and ordered repair
zones for readable estimates. `CLM-HOLD-022` also contains a conflicting second total of
4980 EUR that should survive as separate evidence. `CLM-HOLD-018` assumes successful OCR in
its main label. With OCR unavailable, it should yield `extraction_failed` and route to
`undetermined / human_review / unknown` with `C-03` and a null eligible amount. The scan is
English and can be read with Tesseract's `eng` language pack.

Run these commands from the repository root with the project's virtual environment active.
The checked-in PDFs were generated with PyMuPDF 1.28.2. Use that version for byte-level
reproduction. The manifest covers all generated files except the manifest itself.

```sh
python scripts/make_heldout.py --output-dir /tmp/vericlaim-heldout
(cd data/heldout && sha256sum -c MANIFEST.sha256)
cmp data/heldout/MANIFEST.sha256 /tmp/vericlaim-heldout/MANIFEST.sha256
```
"""


def make_label(case: Case, category: str, claim_id: str, incident: date, deductible: float) -> dict:
    expected = case.expected
    label = {
        "claim_id": claim_id,
        "category": category,
        "expected_decision": expected.decision,
        "expected_route": expected.route,
        "expected_fraud_risk": expected.risk,
        "needs_fraud_review": expected.route == "fraud_review",
        "required_citations": list(expected.citations),
        "expected_error_states": list(expected.errors),
        "expected_eligible_amount_eur": None,
        "image_ablation_sensitive": case.image_ablation_sensitive,
        "ocr_dependent": case.estimate is not None and case.estimate.format == "scan",
        "notes": case.notes,
    }
    if case.estimate is not None and case.estimate.amount is not None:
        label["expected_extraction"] = {
            "amount_eur": float(case.estimate.amount),
            "estimate_date": case.estimate.estimate_date(incident),
            "zones": list(case.estimate.zones),
        }
        if expected.decision == "covered":
            label["expected_eligible_amount_eur"] = round(max(0.0, float(case.estimate.amount) - deductible), 2)
    return label


def generate(root: Path) -> None:
    (root / "attachments").mkdir(parents=True, exist_ok=True)
    policies = make_policies()
    claims, labels, files = [], [], []
    for category, cases in CASES.items():
        for case in cases:
            incident = FIRST_INCIDENT + timedelta(days=case.number - 1)
            declaration = incident + timedelta(days=case.declaration_delay)
            policy = policies[case.policy - 1]
            claim_id = f"CLM-HOLD-{case.number:03d}"
            attachments = []
            if case.estimate is not None:
                attachments.append(write_estimate(root, case, incident, case.estimate))
            if case.photo is not None:
                attachments.append(write_photo(root, case.number, case.photo))
            files.extend(attachments)
            claims.append({
                "claim_id": claim_id,
                "policy_id": policy["policy_id"],
                "incident": {"date": incident.isoformat(), "type": case.incident_type, "description": case.description},
                "estimated_amount_eur": case.declared_amount,
                "attachments": [path.as_posix() for path in attachments],
                "reported_by": "policyholder",
                "declared_at": f"{declaration.isoformat()}T09:00:00Z",
            })
            labels.append(make_label(case, category, claim_id, incident, policy["deductible_eur"]))

    for name, payload in (("policies.json", policies), ("claims.json", claims), ("labels.json", labels)):
        path = Path(name)
        (root / path).write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        files.append(path)
    (root / "README.md").write_text(README, encoding="utf-8", newline="\n")
    files.append(Path("README.md"))
    manifest = "".join(f"{sha256((root / path).read_bytes()).hexdigest()}  {path.as_posix()}\n" for path in sorted(files, key=lambda p: p.as_posix()))
    (root / "MANIFEST.sha256").write_text(manifest, encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT, help="directory to write the held-out split")
    generate(parser.parse_args().output_dir)


if __name__ == "__main__":
    main()
