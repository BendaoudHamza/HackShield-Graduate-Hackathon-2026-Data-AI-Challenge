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

from api import i18n
from vericlaim import vision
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
PROCESSED_LOCALLY = i18n.TEXTS["en"]["notice"]

INCIDENT_LABELS = i18n.INCIDENT_LABELS["en"]
RISK_LABELS = {
    "estimate_before_incident": "The repair quote is dated before the incident",
    "amount_gap": "The declared amount is much higher than the repair quote",
    "estimates_disagree": "The repair quotes disagree with each other",
    "severity_mismatch": "The description sounds more serious than the photos show",
    "collision_no_visible_damage": "A collision is declared but the photos show no visible damage",
    "early_incident": "The incident happened shortly after the policy started",
    "late_declaration": "The claim was declared more than 30 days after the incident",
}
PHOTO_MODEL_NAME = "YOLO11s damage detector, trained on VehiDE photos (models/damage_yolo11s.pt)"
SOURCE_LABELS = {
    "form": "Claim form",
    "pdf": "Repair quote",
    "image": "Photo",
    "audio": "Voice statement",
    "contract": "Policy",
}
# Voice statement vs form: what differs, in the handler's words.
AUDIO_FIELDS = {
    "audio_date_mismatch": "date",
    "audio_amount_mismatch": "amount",
    "audio_type_mismatch": "kind of incident",
    "audio_severity_mismatch": "how serious the damage is",
}
AUDIO_CAVEAT = "Automatic transcription can be wrong: listen to the recording."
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


def _policy_id(result: dict[str, Any]) -> str | None:
    """The claim's policy reference (POL-*), as filed."""
    record = result.get("record") or {}
    return record.get("policy_id") or (record.get("policy") or {}).get("policy_id")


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


def policy_not_found(result: dict[str, Any]) -> bool:
    """The claim was sent without a policy the system knows ("I don't know my number", or a number
    that is not in the list) and is routed to a claims handler. The pipeline records "no policy could
    be resolved" (R1, C-03); the client is told so in plain words. Never on the extra-check route, so
    the message cannot hint at the reason for a check."""
    if result["decision"]["route"] != "human_review":
        return False
    f = _facts(result["store"])
    return f.coverage is None and f.policy_from is None and f.policy_to is None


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


def _clause_title(clauses: dict[str, Clause], cid: str, lang: i18n.Lang = "en") -> str | None:
    clause = clauses.get(cid)
    if clause is None:
        return None
    return i18n.CLAUSE_TITLES_FR.get(cid, clause.title) if lang == "fr" else clause.title


def _cited_titles(decision: dict[str, Any], clauses: dict[str, Clause], lang: i18n.Lang) -> list[str]:
    """Titles of the policy clauses the decision cites, in order (C-01 + C-05 -> collision, deductible)."""
    ids = [c for c in decision.get("citations", []) if re.fullmatch(r"C-\d{2}", c)]
    titles = [_clause_title(clauses, cid, lang) for cid in dict.fromkeys(ids)]
    return [t for t in titles if t]


def photo_findings(store: dict[str, Any], lang: i18n.Lang) -> str | None:
    """'What your photo shows: a dent.' when the photo detector saw damage on a real photo, else None.

    Only damage that was seen is ever described: "nothing visible" could read as a reason for a check.
    """
    kinds: list[str] = []
    for e in store["evidences"]:
        attrs = e.get("attributes") or {}
        if (
            e.get("source_type") == "image"
            and attrs.get("method") == vision.METHOD
            and attrs.get("damage_detected")
        ):
            kinds += [k for k in attrs.get("damage_types", []) if k in i18n.DAMAGE_WORDS[lang]]
    if not kinds:
        return None
    words = [i18n.DAMAGE_WORDS[lang][k] for k in dict.fromkeys(kinds)]
    return i18n.text(lang, "photo_shows", kinds=i18n.join_plain(lang, words))


def _kind(f: ClaimFacts, lang: i18n.Lang, fallback: str) -> str:
    return i18n.INCIDENT_LABELS[lang].get(f.incident_type_norm or "", i18n.text(lang, fallback))


def _not_covered_message(
    f: ClaimFacts, rule: str, clauses: dict[str, Clause], lang: i18n.Lang = "en"
) -> tuple[str, str | None]:
    kind = _kind(f, lang, "this_incident")
    if rule == "R2_excluded":
        return i18n.text(lang, "excluded", kind=kind), _clause_title(clauses, "C-02", lang)
    if rule == "R2_not_in_coverage":
        return i18n.text(lang, "not_in_coverage", kind=kind), _clause_title(clauses, "C-01", lang)
    if rule == "R3_outside_period":
        message = i18n.text(
            lang,
            "outside_period",
            date=i18n.fmt_date(f.incident_date, lang),
            start=i18n.fmt_date(f.policy_from, lang),
            end=i18n.fmt_date(f.policy_to, lang),
        )
        return message, _clause_title(clauses, "C-01", lang)
    return i18n.text(lang, "not_covered_generic"), None


def client_view(
    result: dict[str, Any],
    clauses: dict[str, Clause],
    audit: list[dict[str, Any]] | None = None,
    lang: i18n.Lang = "en",
) -> dict[str, Any]:
    """Client-safe projection. Whitelist: only the keys and template strings built below (api/i18n.py)."""
    audit = audit or []
    decision, store = result["decision"], result["store"]
    f = _facts(store)
    current = human_decision(result, audit)
    pipeline_covered = decision["decision"] == "covered"
    payable = decision["eligible_amount_eur"] if pipeline_covered else None
    clause_titles: list[str] = []
    docs: list[str] = []
    next_steps: list[str] = []
    if current["decision"] == "covered":
        status, title = "covered", i18n.text(lang, "covered_title")
        if current["by"] == "handler" and not pipeline_covered:
            message = i18n.text(lang, "covered_by_handler")
            next_steps = i18n.lines(lang, "covered_by_handler_next")
            payable = None
        else:
            base = (
                min(f.estimate.amount, f.declared_amount) if f.declared_amount and f.estimate.amount else None
            )
            base = base if base is not None else f.estimate.amount
            message = i18n.text(
                lang,
                "covered_message",
                payable=i18n.fmt_eur(payable, lang),
                base=i18n.fmt_eur(base, lang),
                deductible=i18n.fmt_eur(f.deductible or 0, lang),
            )
            next_steps = i18n.lines(lang, "covered_next")
        if pipeline_covered:
            clause_titles = _cited_titles(decision, clauses, lang)
    elif current["decision"] == "not_covered":
        status, title = "not_covered", i18n.text(lang, "not_covered_title")
        if current["by"] == "handler" and decision["decision"] != "not_covered":
            message = i18n.text(lang, "not_covered_by_handler")
        else:
            message, clause_title = _not_covered_message(f, decision["rule_fired"], clauses, lang)
            clause_titles = _cited_titles(decision, clauses, lang) or ([clause_title] if clause_title else [])
        next_steps = i18n.lines(lang, "not_covered_next")
    elif current["route"] == "documents_requested":
        status, title = "documents_requested", i18n.text(lang, "documents_title")
        message = i18n.text(lang, "documents_message")
        docs = documents_needed(result) or ["Any document that shows the damage and its repair cost"]
        next_steps = i18n.lines(lang, "documents_next")
    else:
        status, title = "additional_check", i18n.text(lang, "check_title")
        not_found = current["by"] == "system" and policy_not_found(result)
        message = i18n.text(lang, "policy_not_found_message" if not_found else "check_message")
        docs = documents_needed(result)
        next_steps = i18n.lines(lang, "check_next")
    decided = status in {"covered", "not_covered"}
    steps = [
        {"label": i18n.text(lang, "step_received"), "state": "complete"},
        {
            "label": i18n.text(lang, "step_documents"),
            "state": "complete" if decided or status != "documents_requested" else "current",
        },
        {"label": i18n.text(lang, "step_decision"), "state": "complete" if decided else "current"},
    ]
    view = {
        "claim_id": result["decision"]["claim_id"],
        "lang": lang,
        "status": status,
        "title": title,
        "message": message,
        "policy_clauses": clause_titles,
        "policy_description": i18n.policy_description(f.coverage, f.deductible, f.policy_from, lang),
        # "Contrat auto n° 1": the client's display number, never the POL-* reference (api/i18n.py)
        "policy_name": i18n.policy_name(_policy_id(result), lang),
        "payable_amount_eur": payable,
        "documents_needed": [i18n.document(lang, d) for d in docs],
        "next_steps": next_steps,
        "steps": steps,
        "incident": {
            "date": i18n.fmt_date(f.incident_date, lang),
            "kind": _kind(f, lang, "other"),
            "declared_amount_eur": f.declared_amount,
        },
        "reviewed_by_a_person": current["by"] == "handler",
        # Shown with an AI label; never on a pending check, so it cannot hint at a check's reason.
        "photo_findings": photo_findings(store, lang) if status != "additional_check" else None,
        # The client letter is always built from the fixed templates above (the optional LLM writer
        # only rephrases the handler's explanation). The page shows an AI label only for "ai".
        "letter_source": "template",
        "notice": i18n.text(lang, "notice"),
    }
    view["letter"] = _client_letter(view, lang)
    return view


def _client_letter(view: dict[str, Any], lang: i18n.Lang = "en") -> str:
    parts = [
        i18n.text(lang, "letter_head"),
        "",
        i18n.text(lang, "letter_greeting"),
        "",
        f"{view['title']}.",
        view["message"],
    ]
    if view["policy_clauses"]:
        key = "letter_clauses" if len(view["policy_clauses"]) > 1 else "letter_clause"
        parts.append(i18n.text(lang, key, clauses=i18n.join(lang, view["policy_clauses"])))
    if view["documents_needed"]:
        parts += ["", i18n.text(lang, "letter_documents"), *(f"- {d}" for d in view["documents_needed"])]
    if view["next_steps"]:
        parts += ["", i18n.text(lang, "letter_next"), *(f"- {s}" for s in view["next_steps"])]
    parts += [
        "",
        i18n.text(lang, "letter_reference", claim_id=view["claim_id"]),
        "",
        i18n.text(lang, "letter_closing"),
        i18n.text(lang, "letter_signature"),
    ]
    return "\n".join(parts)


# ---------------------------------------------------------------- handler


def _check(label: str, status: str, detail: str) -> dict[str, str]:
    return {"label": label, "status": status, "detail": detail}


def _codes(store: dict[str, Any]) -> set[str]:
    """Finding codes of the consistency issues ("[minor] amount_gap (ev-...): ..." -> "amount_gap")."""
    return {i.split("]", 1)[1].split("(", 1)[0].strip() for i in store["consistency"]["issues"] if "]" in i}


def checks(result: dict[str, Any]) -> list[dict[str, str]]:
    """'What the system checked', as a readable checklist (pass / fail / warning / unknown)."""
    store, decision = result["store"], result["decision"]
    f = _facts(store)
    codes = _codes(store)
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
    if f.audio_quality:
        out.append(audio_check(codes))
    errors = store.get("errors", [])
    out.append(
        _check(
            "Files readable and complete",
            "fail" if errors else "pass",
            "; ".join(str(e.get("detail")) for e in errors[:3]) if errors else "Every file could be read.",
        )
    )
    return out


AUDIO_UNCLEAR = {
    "audio_amount_unclear": "The amount is unclear in the recording: listen to it.",
    "audio_date_unclear": "The date is unclear in the recording: listen to it.",
}


def unclear_note(codes: set[str]) -> str | None:
    """Plain note when a spoken amount or date was too unclear to be compared."""
    notes = [text for code, text in AUDIO_UNCLEAR.items() if code in codes]
    return " ".join(notes) or None


def audio_note(codes: set[str]) -> str | None:
    """Plain note for the handler: where the voice statement differs from the form (never an
    accusation), and which spoken values were too unclear to compare."""
    fields = [label for code, label in AUDIO_FIELDS.items() if code in codes]
    parts = []
    if fields:
        parts.append(
            f"The voice statement seems to differ from the form on: {', '.join(fields)}. {AUDIO_CAVEAT}"
        )
    if unclear := unclear_note(codes):
        parts.append(unclear)
    return " ".join(parts) or None


def audio_check(codes: set[str]) -> dict[str, str]:
    """'What the system checked' row for the voice statement."""
    title = "Voice statement consistent with the form"
    if any(code in codes for code in AUDIO_FIELDS):
        return _check(title, "warning", audio_note(codes) or "")
    if unclear := unclear_note(codes):
        return _check(title, "unknown", unclear)
    if codes & {"audio_low_quality", "audio_not_transcribed"}:
        return _check(
            title, "unknown", "The recording could not be transcribed reliably, so it was not compared."
        )
    return _check(
        title, "pass", "Date, amount, kind of incident and severity words agree where they are said."
    )


def voice_statements(store: dict[str, Any], codes: set[str]) -> list[dict[str, Any]]:
    """Transcripts with timestamps for the handler (one per recording), and the audio checks' note."""
    out = []
    for e in store["evidences"]:
        attrs = e.get("attributes") or {}
        if e["source_type"] != "audio" or "audio_quality" not in attrs:
            continue
        out.append(
            {
                "file": str(e.get("source_ref") or "").split("#")[0],
                "transcript": attrs.get("audio_transcript"),
                "language": attrs.get("language"),
                "duration_s": attrs.get("duration_s"),
                "quality": attrs["audio_quality"],
                "segments": attrs.get("segments") or [],
                "method": attrs.get("method"),
                "note": audio_note(codes),
            }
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
            "policy": _policy_id(result),
            "policy_number": i18n.POLICY_NUMBERS.get(_policy_id(result) or ""),  # what the client sees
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
        # Set when the photo damage detector (an AI model) read a real photo: the page labels it as AI.
        "photo_model": PHOTO_MODEL_NAME
        if any((e.get("attributes") or {}).get("method") == vision.METHOD for e in store["evidences"])
        else None,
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
        "voice": voice_statements(store, _codes(store)),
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
