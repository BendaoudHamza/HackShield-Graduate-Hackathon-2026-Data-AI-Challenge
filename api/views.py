"""Role-specific projections of a pipeline result (pure functions, no I/O).

- `client_view`: a WHITELIST projection for the policyholder. Every string in it is written here
  from fixed plain-language templates and a few typed values (dates, amounts, clause titles); it
  never copies pipeline text, so it cannot carry a fraud score, a risk indicator, an evidence ID
  or a rule code. A fraud review and a human review look the same to the client: "Additional
  check by our team".
- `handler_view`: plain-language summary for a claims handler, with risk indicators (always with
  the note "Risk indicators, not proof of fraud"), the checks the system made, the decision, the
  audit log, and the technical details kept apart.
"""

import re
from datetime import date
from typing import Any

from vericlaim.facts import (
    FRAUD_HIGH,
    FRAUD_MEDIUM,
    ClaimFacts,
    estimate_relevance,
    extract_facts,
    missing_required_evidence,
    parse_signal,
)
from vericlaim.models import Clause, EvidenceStore

NOT_PROOF_NOTE = "Risk indicators, not proof of fraud. A person always makes the final decision."
PROCESSED_LOCALLY = "Your files are processed locally in this prototype. Demo data only."

INCIDENT_LABELS = {
    "collision": "a collision",
    "glass": "glass damage",
    "glass_breakage": "glass damage",
    "theft": "a theft",
    "vandalism": "vandalism",
    "hail": "hail damage",
    "mechanical_failure": "a mechanical failure",
    "breakdown": "a breakdown",
    "engine_failure": "an engine failure",
    "third_party": "damage to a third party",
}
RISK_LABELS = {
    "estimate_before_incident": "The repair quote is dated before the incident",
    "amount_gap": "The declared amount is much higher than the repair quote",
    "estimates_disagree": "The repair quotes disagree with each other",
    "severity_mismatch": "The description sounds more serious than the photos show",
    "collision_no_visible_damage": "A collision is declared but the photos show no visible damage",
    "early_incident": "The incident happened shortly after the policy started",
    "late_declaration": "The claim was declared more than 30 days after the incident",
}
SOURCE_LABELS = {"form": "Claim form", "pdf": "Repair quote", "image": "Photo", "contract": "Policy"}
ROUTE_LABELS = {
    "automatic": "Decided automatically",
    "human_review": "Needs a handler's review",
    "fraud_review": "Needs a specialist check",
}
DECISION_LABELS = {"covered": "Covered", "not_covered": "Not covered", "undetermined": "No decision yet"}
MISSING_TO_DOCUMENT = {
    "incident description": "A short description of what happened",
    "an image showing damage": "Clear photos that show the damage",
    "a repair estimate amount": "A repair quote that shows the total amount",
}
EXTRA_CHECK_DOCUMENTS = [
    "Your original repair quote, with the garage's name and the date",
    "Photos of every damaged area, from close up and from a few steps away",
    "Any report of the incident you may have, such as an accident report form",
]


_CLAUSE_REF = re.compile(r"\b(?:[Tt]he )?(C-\d{2}) \(([^)]+)\)")
_BARE_CLAUSE = re.compile(r"\(?\b(C-\d{2})\b\)?")
_EVIDENCE_GROUP = re.compile(r"\s*[\[(][^\[\]()]*\bev-[^\[\]()]*[\])]")
_EVIDENCE_REF = re.compile(r"\s*[\[(]?\bev-[\w-]+(?:#\d+)?[\])]?")
_SCORE_REF = re.compile(r"\s*\((?:score|risk score) [^)]*\)")


def plain_text(text: str, titles: dict[str, str] | None = None) -> str:
    """A pipeline sentence without codes: clause IDs become their titles, evidence IDs and scores go.

    The handler reads this; the exact cited text stays in the technical details.
    """
    titles = titles or {}
    text = _CLAUSE_REF.sub(lambda m: f'the "{m.group(2)}" clause', text)
    text = _SCORE_REF.sub("", text)
    text = _EVIDENCE_GROUP.sub("", text)
    text = _EVIDENCE_REF.sub("", text)
    text = _BARE_CLAUSE.sub(
        lambda m: f'the "{titles[m.group(1)]}" clause' if m.group(1) in titles else "the policy", text
    )
    text = re.sub(r"'?\b([a-z]+(?:_[a-z]+)+)\b'?", lambda m: m.group(1).replace("_", " "), text)
    text = re.sub(r"\s+([.,;:])", r"\1", re.sub(r" {2,}", " ", text)).strip()
    return re.sub(r"(^|[.!?]\s+)the ", lambda m: f"{m.group(1)}The ", text)


def _d(value: date | None) -> str | None:
    return value.strftime("%d %b %Y").lstrip("0") if value else None


def _eur(value: float | None) -> str:
    return "-" if value is None else f"{value:,.2f} EUR".replace(",", " ")


def _facts(store: dict[str, Any]) -> ClaimFacts:
    return extract_facts(EvidenceStore.model_validate(store))


def latest_action(audit: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The most recent handler action on a claim (the log is append-only, oldest first)."""
    return audit[-1] if audit else None


def human_decision(result: dict[str, Any], audit: list[dict[str, Any]]) -> dict[str, Any]:
    """The decision in force: the pipeline's, unless a handler approved or overrode it.

    Overrides never modify the pipeline output: they are read from the audit log next to it.
    """
    pipeline = result["decision"]
    action = latest_action(audit)
    current = {"decision": pipeline["decision"], "route": pipeline["route"], "by": "system"}
    if action and action["action"] == "override":
        current = {"decision": action["new_decision"], "route": "human_decision", "by": "handler"}
    elif action and action["action"] == "approve":
        current = {"decision": pipeline["decision"], "route": "human_decision", "by": "handler"}
    elif action and action["action"] == "request_documents":
        current = {"decision": "undetermined", "route": "documents_requested", "by": "handler"}
    return current


def documents_needed(result: dict[str, Any]) -> list[str]:
    """Documents that would help, in plain words (never the reason for a check)."""
    store, decision = result["store"], result["decision"]
    docs = [MISSING_TO_DOCUMENT.get(m, m) for m in missing_required_evidence(_facts(store))]
    for err in store.get("errors", []):
        detail = str(err.get("detail", "")).lower()
        if any(s in detail for s in (".pdf", ".txt", "estimate", "document")):
            docs.append("A readable copy of your repair quote (PDF or text file)")
        elif any(s in detail for s in (".jpg", ".jpeg", ".png", ".svg", "image", "photo")):
            docs.append("Clear photos of the damage (JPG or PNG)")
        elif "policy" in detail:
            docs.append("Your policy number, as shown on your policy certificate")
        elif "incident date" in detail:
            docs.append("The exact date of the incident")
    if decision["rule_fired"] == "R3_period_unknown":
        docs.append("Your policy certificate showing its start and end dates")
    if decision["route"] == "fraud_review":
        docs += EXTRA_CHECK_DOCUMENTS
    return list(dict.fromkeys(docs))


def _clause_title(clauses: dict[str, Clause], cid: str) -> str | None:
    clause = clauses.get(cid)
    return clause.title if clause else None


def _not_covered_message(f: ClaimFacts, rule: str, clauses: dict[str, Clause]) -> tuple[str, str | None]:
    kind = INCIDENT_LABELS.get(f.incident_type_norm, "this type of incident")
    if rule == "R2_excluded":
        return f"Your policy does not cover {kind}.", _clause_title(clauses, "C-02")
    if rule == "R2_not_in_coverage":
        return f"Your policy does not include cover for {kind}.", _clause_title(clauses, "C-01")
    if rule == "R3_outside_period":
        return (
            f"The incident happened on {_d(f.incident_date)}, which is outside your policy's period of cover "
            f"({_d(f.policy_from)} to {_d(f.policy_to)}).",
            _clause_title(clauses, "C-01"),
        )
    return "Based on the information provided, the incident is not covered by your policy.", None


def client_view(
    result: dict[str, Any], clauses: dict[str, Clause], audit: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    """Client-safe projection. Whitelist: only the keys and template strings built below."""
    audit = audit or []
    decision, store = result["decision"], result["store"]
    f = _facts(store)
    current = human_decision(result, audit)
    pipeline_covered = decision["decision"] == "covered"
    payable = decision["eligible_amount_eur"] if pipeline_covered else None
    clause_title: str | None = None
    docs: list[str] = []
    next_steps: list[str] = []
    if current["decision"] == "covered":
        status, title = "covered", "Good news: your claim is covered"
        if current["by"] == "handler" and not pipeline_covered:
            message = "A member of our claims team reviewed your claim and approved it."
            next_steps = ["Your letter will confirm the amount we pay."]
            payable = None
        else:
            base = (
                min(f.estimate.amount, f.declared_amount) if f.declared_amount and f.estimate.amount else None
            )
            base = base if base is not None else f.estimate.amount
            message = (
                "We checked your claim against your policy and the repair is covered. "
                f"We pay {_eur(payable)}: the repair cost we can accept ({_eur(base)}) "
                f"minus your deductible ({_eur(f.deductible or 0)})."
            )
            next_steps = ["You will receive the payment by bank transfer.", "Keep your repair invoice."]
        clause_title = _clause_title(clauses, "C-05")
    elif current["decision"] == "not_covered":
        status, title = "not_covered", "Your claim is not covered"
        if current["by"] == "handler" and decision["decision"] != "not_covered":
            message = "A member of our claims team reviewed your claim. It is not covered by your policy."
        else:
            message, clause_title = _not_covered_message(f, decision["rule_fired"], clauses)
        next_steps = [
            "If you think this is a mistake, reply to your letter with any document that could help.",
        ]
    elif current["route"] == "documents_requested":
        status, title = "documents_requested", "We need a few more documents"
        message = "A member of our claims team looked at your claim and needs more information to decide."
        docs = documents_needed(result) or ["Any document that shows the damage and its repair cost"]
        next_steps = [
            "Send the documents below by replying to your letter.",
            "We will then finish our review.",
        ]
    else:
        status, title = "additional_check", "Additional check by our team"
        message = (
            "A member of our claims team will review your claim. This is a normal step when some "
            "information cannot be confirmed automatically. It says nothing about you."
        )
        docs = documents_needed(result)
        next_steps = [
            "A claims handler looks at your file, usually within a few working days.",
            "We contact you if we need anything else.",
            "You then receive our decision by letter.",
        ]
    decided = status in {"covered", "not_covered"}
    steps = [
        {"label": "Received", "state": "complete"},
        {
            "label": "Documents checked",
            "state": "complete" if decided or status != "documents_requested" else "current",
        },
        {"label": "Decision", "state": "complete" if decided else "current"},
    ]
    view = {
        "claim_id": result["decision"]["claim_id"],
        "status": status,
        "title": title,
        "message": message,
        "policy_clause": clause_title,
        "payable_amount_eur": payable,
        "documents_needed": docs,
        "next_steps": next_steps,
        "steps": steps,
        "incident": {
            "date": _d(f.incident_date),
            "kind": INCIDENT_LABELS.get(f.incident_type_norm, "other"),
            "declared_amount_eur": f.declared_amount,
        },
        "reviewed_by_a_person": current["by"] == "handler",
        "notice": PROCESSED_LOCALLY,
    }
    view["letter"] = _client_letter(view)
    return view


def _client_letter(view: dict[str, Any]) -> str:
    parts = [
        "Draft letter (prototype, demo data)",
        "",
        "Dear policyholder,",
        "",
        f"{view['title']}.",
        view["message"],
    ]
    if view["policy_clause"]:
        parts.append(f"The part of your policy that applies is: {view['policy_clause']}.")
    if view["documents_needed"]:
        parts += ["", "Documents that would help:", *(f"- {d}" for d in view["documents_needed"])]
    if view["next_steps"]:
        parts += ["", "What happens next:", *(f"- {s}" for s in view["next_steps"])]
    parts += ["", f"Your claim reference: {view['claim_id']}.", "", "Kind regards,", "Claims team"]
    return "\n".join(parts)


# ---------------------------------------------------------------- handler


def _check(label: str, status: str, detail: str) -> dict[str, str]:
    return {"label": label, "status": status, "detail": detail}


def checks(result: dict[str, Any]) -> list[dict[str, str]]:
    """'What the system checked', as a readable checklist (pass / fail / warning / unknown)."""
    store, decision = result["store"], result["decision"]
    f = _facts(store)
    codes = {i.split("]", 1)[1].split("(", 1)[0].strip() for i in store["consistency"]["issues"] if "]" in i}
    out = []
    if f.policy_from and f.policy_to and f.incident_date:
        inside = f.policy_from <= f.incident_date <= f.policy_to
        out.append(
            _check(
                "Incident date within the policy period",
                "pass" if inside else "fail",
                f"{_d(f.incident_date)} {'is' if inside else 'is not'} between {_d(f.policy_from)} and "
                f"{_d(f.policy_to)}.",
            )
        )
    else:
        out.append(
            _check("Incident date within the policy period", "unknown", "The policy dates are not available.")
        )
    kind = INCIDENT_LABELS.get(f.incident_type_norm, f.incident_type_norm or "not declared")
    if decision["rule_fired"] == "R2_excluded":
        out.append(_check("Incident type covered", "fail", f"{kind.capitalize()} is excluded by the policy."))
    elif f.coverage is not None and f.coverage_key:
        covered = f.coverage_key in f.coverage
        out.append(
            _check(
                "Incident type covered",
                "pass" if covered else "fail",
                f"{kind.capitalize()} {'is' if covered else 'is not'} covered by the policy.",
            )
        )
    else:
        out.append(_check("Incident type covered", "unknown", f"Coverage for {kind} cannot be verified."))
    missing = missing_required_evidence(f)
    out.append(
        _check(
            "Required documents present",
            "fail" if missing else "pass",
            ("Missing: " + ", ".join(missing) + ".")
            if missing
            else "Description, photos and repair quote are present.",
        )
    )
    applicable, reason = estimate_relevance(f)
    if f.estimate.amount is None:
        out.append(
            _check("Repair quote amount", "unknown", "No total amount could be read from the repair quote.")
        )
    elif not applicable:
        out.append(_check("Repair quote relates to the incident", "warning", f"Not applicable: {reason}."))
    elif "amount_gap" in codes:
        out.append(
            _check(
                "Declared amount matches the repair quote",
                "fail",
                f"Declared {_eur(f.declared_amount)} vs repair quote {_eur(f.estimate.amount)}.",
            )
        )
    else:
        out.append(
            _check(
                "Declared amount matches the repair quote",
                "pass",
                f"Declared {_eur(f.declared_amount)}, repair quote {_eur(f.estimate.amount)}.",
            )
        )
    if "estimate_before_incident" in codes:
        out.append(
            _check(
                "Repair quote dated after the incident",
                "fail",
                f"Quote dated {_d(f.estimate.issued)}, incident {_d(f.incident_date)}.",
            )
        )
    elif f.estimate.issued:
        out.append(
            _check("Repair quote dated after the incident", "pass", f"Quote dated {_d(f.estimate.issued)}.")
        )
    if "estimates_disagree" in codes:
        out.append(
            _check("Repair quotes agree", "fail", "Several repair quotes give different amounts or dates.")
        )
    if f.images:
        damaged = len(f.damaged_images)
        out.append(
            _check(
                "Photos show damage",
                "pass" if damaged else "warning",
                f"{damaged} of {len(f.images)} photo(s) show visible damage.",
            )
        )
    if "severity_mismatch" in codes:
        out.append(
            _check(
                "Description consistent with the photos",
                "warning",
                "The description sounds more serious than the photos.",
            )
        )
    errors = store.get("errors", [])
    out.append(
        _check(
            "Files readable and complete",
            "fail" if errors else "pass",
            "; ".join(str(e.get("detail")) for e in errors[:3]) if errors else "Every file could be read.",
        )
    )
    return out


def risk_indicators(decision: dict[str, Any]) -> list[dict[str, Any]]:
    """Fraud-risk indicators explained in words (each one is an indicator, never proof)."""
    out = []
    for s in decision.get("fraud_signals", []):
        signal = parse_signal(s) if isinstance(s, str) else None
        name = s["name"] if isinstance(s, dict) else signal.name if signal else "unknown"
        weight = s["weight"] if isinstance(s, dict) else signal.weight if signal else 0.0
        description = (
            s.get("description", "") if isinstance(s, dict) else signal.description if signal else ""
        )
        out.append(
            {
                "name": name,
                "label": RISK_LABELS.get(name, name.replace("_", " ").capitalize()),
                "weight": weight,
                "weight_text": f"adds {weight:.2f} to the risk score",
                "detail": description.removeprefix("Risk indicator: "),
            }
        )
    return out


def handler_view(
    result: dict[str, Any],
    clauses: dict[str, Clause],
    audit: list[dict[str, Any]] | None = None,
    natural: str | None = None,
) -> dict[str, Any]:
    """Plain-language workspace data for a claims handler; technical details kept apart."""
    audit = audit or []
    decision, store = result["decision"], result["store"]
    f = _facts(store)
    record = result.get("record") or {}
    current = human_decision(result, audit)
    score = decision["fraud_score"]
    band = "high" if score >= FRAUD_HIGH else "medium" if score >= FRAUD_MEDIUM else "low"
    return {
        "claim_id": decision["claim_id"],
        "summary": {
            "who": record.get("reported_by") or "Policyholder (demo data)",
            "what": INCIDENT_LABELS.get(f.incident_type_norm, f.incident_type_norm or "not declared"),
            "when": _d(f.incident_date),
            "declared_amount_eur": f.declared_amount,
            "estimate_amount_eur": f.estimate.amount,
            "deductible_eur": f.deductible,
            "policy": record.get("policy_id") or (record.get("policy") or {}).get("policy_id"),
            "policy_period": f"{_d(f.policy_from)} to {_d(f.policy_to)}"
            if f.policy_from and f.policy_to
            else None,
            "description": next(
                (
                    e["attributes"].get("text")
                    for e in store["evidences"]
                    if e["evidence_id"] == "ev-form-description"
                ),
                None,
            ),
        },
        "attachments": result.get("attachments", []),
        "evidences": [
            {
                "source": SOURCE_LABELS.get(e["source_type"], e["source_type"]),
                "text": e["claim"],
                "confidence": e["confidence"],
                "evidence_id": e["evidence_id"],
            }
            for e in store["evidences"]
            if not e["evidence_id"].startswith("ev-contract-")
        ],
        "checks": checks(result),
        "risk": {
            "score": score,
            "band": band,
            "thresholds": {"medium": FRAUD_MEDIUM, "high": FRAUD_HIGH},
            "indicators": risk_indicators(decision),
            "note": NOT_PROOF_NOTE,
        },
        "decision": {
            "decision": decision["decision"],
            "decision_label": DECISION_LABELS[decision["decision"]],
            "route": decision["route"],
            "route_label": ROUTE_LABELS[decision["route"]],
            "eligible_amount_eur": decision["eligible_amount_eur"],
            "explanation": plain_text(
                natural or decision["explanation"], {cid: c.title for cid, c in clauses.items()}
            ),
            "explanation_source": "llm" if natural else "template",
            "template_explanation": decision["explanation"],
            "needs_human_decision": decision["route"] != "automatic" and current["by"] == "system",
        },
        "current": current,
        "audit_log": audit,
        "technical": {
            "rule_fired": decision["rule_fired"],
            "citations": decision["citations"],
            "error_states": decision["error_states"],
            "confidence": decision["confidence"],
        },
    }
