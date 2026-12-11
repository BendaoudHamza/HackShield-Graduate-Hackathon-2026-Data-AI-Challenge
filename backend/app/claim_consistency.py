import re

from .estimate_parser import DENIAL, normalize

# A broad collision description stays unknown; only clearly disjoint areas block approval.
AREAS = {
    "lateral": r"\b(?:lateral|side|door|portiere|aile gauche|aile droite|left fender|right fender)\b",
    "glass": r"\b(?:windshield|windscreen|pare[ -]brise|vitrage)\b",
    "front": r"\b(?:front impact|front bumper|frontal|pare[ -]chocs avant)\b",
    "rear": r"\b(?:rear|arriere)\b",
}


def areas(text):
    return {name for name, pattern in AREAS.items() if re.search(pattern, normalize(text))}


def compare(claim, estimate):
    issues, signals = {}, []
    if claim.incident.type != "collision":
        return issues, signals
    if re.search(DENIAL, normalize(claim.incident.description)):
        issues["collision_denied"] = "The form selects collision, but its description denies a collision."
    if estimate is None:
        return issues, signals
    total = estimate.facts.get("total")
    if total and total.method == "python":
        delta = abs(claim.estimated_amount_eur - total.value)
        if delta > 100 and delta > total.value / 10:
            signals.append(("amount_mismatch", f"The declared amount differs from the quote by EUR {delta:.2f}.",
                            ["ev-form-amount", "ev-estimate-total"]))
    issued = estimate.facts.get("issue_date")
    if issued and issued.method == "python" and issued.value < claim.incident.date:
        signals.append(("estimate_predates_incident", "The estimate was issued before the declared incident.",
                        ["ev-form-incident", "ev-estimate-issue-date"]))
    quote_area = estimate.facts.get("repair_area")
    declared = areas(claim.incident.description)
    repair = areas(str(quote_area.value)) if quote_area else set()
    if declared and repair and declared.isdisjoint(repair):
        issues["repair_area_mismatch"] = (
            f"The claim describes {', '.join(sorted(declared))} damage, while the estimate specifies "
            f"{', '.join(sorted(repair))} damage. A reviewer should verify that the quote belongs to this incident."
        )
    if "collision_context" in estimate.facts:
        issues["estimate_disputes_collision"] = "The estimate describes maintenance or explicitly denies collision damage."
    return issues, signals
