"""The letter that tells the customer a decision (plan section 5), in their language, through the email outbox.

What it says, in this order (plain language, ISO 24495-1): the decision in the first sentence; the claim; the facts
the decision rests on; how the amount is worked out; the clauses quoted word for word, with the version of the
general conditions; how the decision was made and who checked it; what the customer can do. A refusal adds where to
complain, the mediator and the 2-year time limit (Code de la consommation L616-1, Code des assurances L114-1).
Every letter offers a person (GDPR Art. 22(3)). Never the fraud score, a signal or a suspicion (clause C-04).

The facts come from the decision's cited records only, and the clause texts from the contract version it was made
with; the claim's own fields (policy, date, place) only name the claim. After a person overrode the decision, the
letter gives their decision, amount and reason instead of the arbiter's.

Who signs: an automatic acceptance is signed by the system and sent at once. A refusal, and every decision a person
settled, stays a draft until a claims handler signs it (a refusal is never sent by a machine alone). A signed letter
is never changed: a correction is a new letter. The texts follow the confirmation email (notify.py).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from vericlaim.config import Settings, get_settings
from vericlaim.db import ClaimRow, ClauseRow, DecisionRow, LetterRow, PolicyRow, ReviewRow
from vericlaim.notify import queue_email, track_link
from vericlaim.reviews import reviews_of

CLAUSE_ID = re.compile(r"C-\d+")

TEXT: dict[str, dict[str, str]] = {
    "en": {
        "subject": "Your claim {ref}: our decision",
        "hello": "Hello,",
        "hello_name": "Hello {name},",
        "draft": "DRAFT, not sent: a claims handler reads and signs this letter before it goes to the customer.",
        "covered": "We accept your claim {ref} and will pay you {paid}.",
        "covered_zero": "Your claim {ref} is covered, but there is nothing to pay: the repair costs no more than "
                        "your deductible ({deductible}).",
        "not_covered": "We cannot pay your claim {ref}: {why}.",
        "why_dates": "the incident on {day} is outside the dates of your contract ({start} to {end})",
        "why_excluded": "your contract does not cover {incident} without a collision",
        "why_not_bought": "your contract does not include {guarantee} cover",
        "why_person": "a claims handler reviewed it and found that your contract does not cover it",
        "claim": "Your claim",
        "policy": "- Policy {policy}",
        "plate": ", vehicle {plate}",
        "incident": "- {incident} on {day}",
        "place": " in {place}",
        "checked": "What we checked",
        "dates_ok": "- Your contract was valid on that day (from {start} to {end}) and includes {guarantee} cover.",
        "dates_out": "- Your contract runs from {start} to {end}; the incident was on {day}.",
        "photos": "- Your photos show the damage.",
        "estimate": "- Your repair estimate comes to {estimate}.",
        "declared": "- You declared {incident}, with no collision.",
        "coverage": "- Your contract covers: {coverage}.",
        "reason": "- Our claims handler's reason: {reason}",
        "amount": "How we worked out the amount",
        "claimed": "- Amount you claimed: {claimed}",
        "quote": "- Repair estimate: {estimate}",
        "lower": "- We take the lower of the two: {base}",
        "deductible": "- Minus your deductible: {deductible}",
        "paid": "- We pay: {paid}",
        "set": "- Amount set by our claims handler after reviewing your claim: {paid}",
        "clauses": "The clauses of your contract (general conditions, version {version})",
        "clause": '- {id} {title}: "{text}"',
        "how": "How we decided",
        "how_auto": "Our system checked your claim against your contract and accepted it automatically.",
        "how_person": "Our system checked your claim against your contract, and {signer}, claims handler, checked "
                      "this letter before it was sent.",
        "how_draft": "Our system checked your claim against your contract. A claims handler checks this letter "
                     "before it is sent.",
        "ask": "You can ask for a person to look at your claim again: reply to this email or write to {complaints}.",
        "disagree": "If you disagree",
        "complain": "- Reply to this email or write to {complaints}. A person will look at your claim again, and we "
                    "answer within 2 months.",
        "mediator": "- If our answer does not satisfy you, or you have none after 2 months, you can ask {mediator}, "
                    "free of charge.",
        "limit": "- Any legal action on your contract must be started within 2 years of the event (article L114-1 "
                 "of the French Insurance Code).",
        "track": "Follow your claim: {link}",
        "signed": "{signer}, claims handler, {day}\n{insurer}",
        "signed_auto": "{insurer}, {day}\n(sent automatically)",
        "unsigned": "To be signed by a claims handler\n{insurer}",
    },
    "fr": {
        "subject": "Votre sinistre {ref} : notre décision",
        "hello": "Bonjour,",
        "hello_name": "Bonjour {name},",
        "draft": "BROUILLON, non envoyé : un gestionnaire lit et signe ce courrier avant son envoi au client.",
        "covered": "Nous acceptons votre sinistre {ref} et vous verserons {paid}.",
        "covered_zero": "Votre sinistre {ref} est couvert, mais il n'y a rien à verser : la réparation ne coûte pas "
                        "plus que votre franchise ({deductible}).",
        "not_covered": "Nous ne pouvons pas prendre en charge votre sinistre {ref} : {why}.",
        "why_dates": "l'événement du {day} se situe en dehors des dates de votre contrat (du {start} au {end})",
        "why_excluded": "votre contrat ne couvre pas {incident} sans collision",
        "why_not_bought": "votre contrat n'inclut pas la garantie {guarantee}",
        "why_person": "un gestionnaire a examiné votre dossier et constaté que votre contrat ne le couvre pas",
        "claim": "Votre déclaration",
        "policy": "- Contrat {policy}",
        "plate": ", véhicule {plate}",
        "incident": "- {incident} le {day}",
        "place": " à {place}",
        "checked": "Ce que nous avons vérifié",
        "dates_ok": "- Votre contrat était valable ce jour-là (du {start} au {end}) et inclut la garantie "
                    "{guarantee}.",
        "dates_out": "- Votre contrat court du {start} au {end} ; l'événement date du {day}.",
        "photos": "- Vos photos montrent les dommages.",
        "estimate": "- Votre devis de réparation s'élève à {estimate}.",
        "declared": "- Vous avez déclaré {incident}, sans collision.",
        "coverage": "- Votre contrat couvre : {coverage}.",
        "reason": "- Motif indiqué par notre gestionnaire : {reason}",
        "amount": "Le calcul du montant",
        "claimed": "- Montant demandé : {claimed}",
        "quote": "- Devis de réparation : {estimate}",
        "lower": "- Nous retenons le plus bas des deux : {base}",
        "deductible": "- Moins votre franchise : {deductible}",
        "paid": "- Nous versons : {paid}",
        "set": "- Montant fixé par notre gestionnaire après examen de votre dossier : {paid}",
        "clauses": "Les clauses de votre contrat (conditions générales, version {version}, texte original)",
        "clause": "- {id} {title} : « {text} »",
        "how": "Comment nous avons décidé",
        "how_auto": "Notre système a comparé votre déclaration à votre contrat et l'a acceptée automatiquement.",
        "how_person": "Notre système a comparé votre déclaration à votre contrat, et {signer}, gestionnaire "
                      "sinistres, a vérifié ce courrier avant son envoi.",
        "how_draft": "Notre système a comparé votre déclaration à votre contrat. Un gestionnaire vérifie ce courrier "
                     "avant son envoi.",
        "ask": "Vous pouvez demander qu'une personne réexamine votre dossier : répondez à cet e-mail ou écrivez à "
               "{complaints}.",
        "disagree": "Si vous n'êtes pas d'accord",
        "complain": "- Répondez à cet e-mail ou écrivez à {complaints}. Une personne réexaminera votre dossier, et "
                    "nous vous répondrons sous 2 mois au plus.",
        "mediator": "- Si notre réponse ne vous satisfait pas, ou sans réponse après 2 mois, vous pouvez saisir "
                    "gratuitement {mediator}.",
        "limit": "- Toute action en justice liée à votre contrat doit être engagée dans les 2 ans suivant "
                 "l'événement (article L114-1 du Code des assurances).",
        "track": "Suivez votre dossier : {link}",
        "signed": "{signer}, gestionnaire sinistres, le {day}\n{insurer}",
        "signed_auto": "{insurer}, le {day}\n(envoyé automatiquement)",
        "unsigned": "À signer par un gestionnaire sinistres\n{insurer}",
    },
}
INCIDENT = {
    "en": {"collision": "a collision", "theft": "a theft", "glass": "glass damage",
           "mechanical_failure": "a mechanical failure"},
    "fr": {"collision": "une collision", "theft": "un vol", "glass": "un bris de glace",
           "mechanical_failure": "une panne mécanique"},
}
GUARANTEE = {
    "en": {"collision_damage": "collision damage", "theft": "theft", "glass": "glass breakage"},
    "fr": {"collision_damage": "dommages collision", "theft": "vol", "glass": "bris de glace"},
}
NEEDED = {"collision": "collision_damage", "theft": "theft", "glass": "glass"}  # as arbiter.GUARANTEE
MONTHS = {
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December"],
    "fr": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
           "novembre", "décembre"],
}


def money(amount: float, locale: str) -> str:
    """1550 -> '1,550.00 EUR' in English, '1 550,00 €' in French."""
    text = f"{amount:,.2f}"
    return f"{text.replace(',', ' ').replace('.', ',')} €" if locale == "fr" else f"{text} EUR"


def long_date(day: date | str | None, locale: str) -> str:
    """2026-11-17 -> '17 November 2026' or '17 novembre 2026'; the first of the month is '1er' in French."""
    if day is None:
        return "?"
    day = date.fromisoformat(day) if isinstance(day, str) else day
    number = "1er" if locale == "fr" and day.day == 1 else str(day.day)
    return f"{number} {MONTHS[locale][day.month - 1]} {day.year}"


@dataclass
class Outcome:
    """What the customer is told: the arbiter's decision, or the one a claims handler set in a review."""

    decision: DecisionRow
    review: ReviewRow | None  # the confirm or override it comes from; None for an automatic decision
    outcome: str  # covered | not_covered
    amount_eur: float | None


def outcome_of(session: Session, decision: DecisionRow) -> Outcome | None:
    """The outcome a letter tells, or None while nothing is settled (a person still has to act, or a confirmed
    suspicion sent the claim to an investigation).
    """
    reviews = reviews_of(session, decision.decision_id)
    settled = [r for r in reviews if r.action in ("confirm", "override")]
    if settled:
        r = settled[-1]
        return Outcome(decision, r, r.decision, r.eligible_amount_eur if r.decision == "covered" else None)
    if any(r.action == "confirm_suspicion" for r in reviews):
        return None
    if decision.route == "automatic" and decision.decision in ("covered", "not_covered"):
        return Outcome(decision, None, decision.decision, decision.record.get("eligible_amount_eur"))
    return None


@dataclass
class _Facts:
    """What a letter says, read from the decision's cited records (and the claim's fields, to name it)."""

    t: dict[str, str]
    locale: str
    o: Outcome
    claim: ClaimRow
    policy: PolicyRow | None
    citations: list[str]
    day: str
    kind: str
    incident: str
    start: str
    end: str
    guarantee: str
    deductible: float | None
    claimed: float | None
    estimate: float | None
    photos: bool
    coverage: list[str]

    @property
    def overridden(self) -> bool:
        return self.o.review is not None and self.o.review.action == "override"

    @property
    def rule(self) -> int | None:
        return self.o.decision.record.get("rule")

    def money(self, amount: float | None) -> str:
        return money(float(amount or 0), self.locale)


def _facts(session: Session, o: Outcome) -> _Facts:
    claim = session.get(ClaimRow, o.decision.claim_id)
    policy = session.get(PolicyRow, claim.policy_id) if claim.policy_id else None
    locale = claim.locale if claim.locale in TEXT else "en"
    citations: list[str] = list(o.decision.record.get("citations") or [])
    by_id = {e["evidence_id"]: e for e in o.decision.store.get("evidences", []) if e["evidence_id"] in citations}

    def attr(evidence_id: str, name: str) -> Any:
        return (by_id.get(evidence_id) or {}).get("attributes", {}).get(name)

    kind = attr("ev-form-incident-type", "type") or claim.incident_type or "collision"
    return _Facts(
        t=TEXT[locale], locale=locale, o=o, claim=claim, policy=policy, citations=citations,
        day=long_date(attr("ev-form-incident-date", "date") or claim.incident_date, locale), kind=kind,
        incident=INCIDENT[locale].get(kind, kind),
        start=long_date(attr("ev-policy-dates", "from"), locale), end=long_date(attr("ev-policy-dates", "to"), locale),
        guarantee=GUARANTEE[locale].get(NEEDED.get(kind, ""), NEEDED.get(kind, kind)),
        deductible=attr("ev-policy-deductible", "amount_eur"), claimed=attr("ev-form-claimed-amount", "amount_eur"),
        estimate=next((e["attributes"]["amount_eur"] for e in by_id.values()
                       if e["attributes"].get("amount_eur") is not None
                       and not e["evidence_id"].startswith(("ev-form-", "ev-policy-", "ev-contract-"))), None),
        photos=any(e["source_type"] == "image" and e["attributes"].get("level") == "damage" for e in by_id.values()),
        coverage=attr("ev-policy-coverage", "coverage") or [])


def _opening(f: _Facts) -> str:
    """The decision, in one sentence."""
    t, ref = f.t, f.claim.claim_id
    if f.o.outcome == "covered":
        if not f.o.amount_eur:
            return t["covered_zero"].format(ref=ref, deductible=f.money(f.deductible))
        return t["covered"].format(ref=ref, paid=f.money(f.o.amount_eur))
    if f.overridden:
        why = t["why_person"]
    elif f.rule == 2:
        why = t["why_dates"].format(day=f.day, start=f.start, end=f.end)
    elif f.kind == "mechanical_failure":
        why = t["why_excluded"].format(incident=f.incident)
    else:
        why = t["why_not_bought"].format(guarantee=f.guarantee)
    return t["not_covered"].format(ref=ref, why=why)


def _checked(f: _Facts) -> list[str]:
    """The facts the decision rests on (its cited records), or the reason of the person who overrode it."""
    t = f.t
    if f.overridden:
        return [t["reason"].format(reason=f.o.review.reason)]
    if f.o.outcome == "covered":
        return ([t["dates_ok"].format(start=f.start, end=f.end, guarantee=f.guarantee)]
                + ([t["photos"]] if f.photos else [])
                + ([t["estimate"].format(estimate=f.money(f.estimate))] if f.estimate is not None else []))
    if f.rule == 2:
        return [t["dates_out"].format(start=f.start, end=f.end, day=f.day)]
    if f.kind == "mechanical_failure":
        return [t["declared"].format(incident=f.incident)]
    return [t["coverage"].format(coverage=", ".join(GUARANTEE[f.locale].get(g, g) for g in f.coverage))]


def _amount(f: _Facts) -> list[str]:
    """How the amount is worked out (rule 7, clause C-05), or the amount the person set."""
    t = f.t
    if f.o.outcome != "covered":
        return []
    if f.overridden:
        claimed = [t["claimed"].format(claimed=f.money(f.claimed))] if f.claimed is not None else []
        return [t["amount"], *claimed, t["set"].format(paid=f.money(f.o.amount_eur)), ""]
    if f.claimed is None or f.estimate is None:
        return []
    return [t["amount"], t["claimed"].format(claimed=f.money(f.claimed)),
            t["quote"].format(estimate=f.money(f.estimate)),
            t["lower"].format(base=f.money(min(f.claimed, f.estimate))),
            t["deductible"].format(deductible=f.money(f.deductible)), t["paid"].format(paid=f.money(f.o.amount_eur)),
            ""]


def _clauses(session: Session, f: _Facts) -> list[str]:
    """The clauses, word for word, from the contract version the decision was made with."""
    version = f.o.decision.record.get("contract_version")
    if f.overridden:
        ids = ["C-01", "C-05"] if f.o.outcome == "covered" else []
    else:
        ids = [c for c in f.citations if CLAUSE_ID.fullmatch(c)]
    if version is None or not ids:
        return []
    found = {r.clause_id: r for r in session.scalars(select(ClauseRow).where(
        ClauseRow.version == version, ClauseRow.clause_id.in_(ids)))}
    if not found:
        return []
    return [f.t["clauses"].format(version=version),
            *[f.t["clause"].format(id=k, title=found[k].title, text=" ".join(found[k].text.split()))
              for k in ids if k in found], ""]


def render(session: Session, o: Outcome, signer: str | None, signed_on: date | None, *, automatic: bool = False,
           settings: Settings | None = None) -> tuple[str, str, str, list[str]]:
    """The letter's (locale, subject, body, cited record ids). `signer` None and not `automatic`: a draft."""
    settings = settings or get_settings()
    f = _facts(session, o)
    t, claim, policy = f.t, f.claim, f.policy
    name = policy.holder_name if policy is not None and policy.holder_name else None
    plate = t["plate"].format(plate=policy.vehicle_plate) if policy is not None and policy.vehicle_plate else ""
    place = t["place"].format(place=claim.incident_location) if claim.incident_location else ""
    how = t["how_auto"] if automatic else t["how_person"].format(signer=signer) if signer else t["how_draft"]
    if o.outcome == "covered":
        options = [t["ask"].format(complaints=settings.complaints_contact)]
    else:
        options = [t["disagree"], t["complain"].format(complaints=settings.complaints_contact),
                   t["mediator"].format(mediator=settings.mediator), t["limit"]]
    on = long_date(signed_on, locale=f.locale) if signed_on else ""
    if automatic:
        signature = t["signed_auto"].format(insurer=settings.insurer_name, day=on)
    elif signer:
        signature = t["signed"].format(signer=signer, day=on, insurer=settings.insurer_name)
    else:
        signature = t["unsigned"].format(insurer=settings.insurer_name)
    lines = [
        *([t["draft"], ""] if signer is None and not automatic else []),
        t["hello_name"].format(name=name) if name else t["hello"], "", _opening(f), "",
        t["claim"], t["policy"].format(policy=claim.policy_id) + plate,
        t["incident"].format(incident=f.incident[:1].upper() + f.incident[1:], day=f.day) + place, "",
        t["checked"], *_checked(f), "",
        *_amount(f), *_clauses(session, f),
        t["how"], how, "", *options, "",
        t["track"].format(link=track_link(claim.claim_id, settings)), "", signature,
    ]
    return f.locale, t["subject"].format(ref=claim.claim_id), "\n".join(lines) + "\n", f.citations


def _new_letter(session: Session, o: Outcome) -> LetterRow:
    """A draft for this outcome. The claim's older drafts go: only the latest outcome can be signed."""
    session.execute(delete(LetterRow).where(LetterRow.claim_id == o.decision.claim_id, LetterRow.status == "draft"))
    locale, subject, body, citations = render(session, o, None, None)
    row = LetterRow(claim_id=o.decision.claim_id, decision_id=o.decision.decision_id,
                    review_id=o.review.review_id if o.review else None, outcome=o.outcome, amount_eur=o.amount_eur,
                    locale=locale, subject=subject, body=body, citations=citations,
                    contract_version=o.decision.record.get("contract_version"), status="draft")
    session.add(row)
    session.flush()
    return row


def _send(session: Session, row: LetterRow, o: Outcome, signer: str | None) -> int | None:
    """Sign the letter (a person's name, or None for the system), and queue its email when the customer gave an
    address. Returns the email's id. The caller commits, then delivers.
    """
    now = datetime.now(UTC)
    _, row.subject, row.body, row.citations = render(session, o, signer, now.date(), automatic=signer is None)
    row.status, row.signed_by, row.signed_at = "signed", signer, now
    to = session.get(ClaimRow, row.claim_id).contact_email
    if to:
        row.email_id = queue_email(session, row.claim_id, to, row.subject, row.body)
    return row.email_id


def current_outcome(session: Session, claim_id: str) -> Outcome | None:
    from vericlaim.orchestrator import latest_decision  # the orchestrator imports this module

    decision = latest_decision(session, claim_id)
    return outcome_of(session, decision) if decision is not None else None


def _tells(row: LetterRow, o: Outcome) -> bool:
    """Whether a letter tells this outcome: a draft made for it, or a signed letter with the same outcome and amount
    (a claim decided again the same way is not told twice).
    """
    if row.status == "signed":
        return row.outcome == o.outcome and row.amount_eur == o.amount_eur
    return row.decision_id == o.decision.decision_id and row.review_id == (o.review.review_id if o.review else None)


def is_current(session: Session, row: LetterRow) -> bool:
    """Whether the letter tells the claim's latest outcome (the claim was not decided or reviewed again since)."""
    o = current_outcome(session, row.claim_id)
    return o is not None and _tells(row, o)


def _already_told(session: Session, o: Outcome) -> bool:
    """The customer's last letter already tells this outcome, or its draft is already written."""
    last = session.scalar(select(LetterRow).where(LetterRow.claim_id == o.decision.claim_id)
                          .order_by(LetterRow.letter_id.desc()).limit(1))
    return last is not None and _tells(last, o)


def after_decision(session: Session, decision: DecisionRow) -> int | None:
    """A new decision: an automatic acceptance is signed by the system and queued at once (returns its email id);
    an automatic refusal becomes a draft for a claims handler. Anything else waits for a person's review.
    """
    o = outcome_of(session, decision)
    if o is None or _already_told(session, o):
        return None
    row = _new_letter(session, o)
    return _send(session, row, o, None) if o.outcome == "covered" else None


def after_review(session: Session, review: ReviewRow) -> LetterRow | None:
    """A claims handler confirmed or overrode a decision: the letter for it, as a draft they read and sign."""
    o = outcome_of(session, session.get(DecisionRow, review.decision_id))
    if o is None or o.review is None or o.review.review_id != review.review_id or _already_told(session, o):
        return None
    return _new_letter(session, o)


def ensure_draft(session: Session, claim_id: str) -> None:
    """Draft the letter of the current outcome when it has none yet (a decision made before letters existed). Never
    sends anything.
    """
    o = current_outcome(session, claim_id)
    if o is not None and not _already_told(session, o):
        _new_letter(session, o)


def sign(session: Session, row: LetterRow, signer: str) -> int | None:
    """A claims handler signs the draft: it becomes the letter sent. Returns the email's id (None: no address)."""
    o = current_outcome(session, row.claim_id)
    assert o is not None and is_current(session, row)
    return _send(session, row, o, signer)


def latest_signed(session: Session, claim_id: str) -> LetterRow | None:
    """The last letter the customer was sent, for 'Track my claim'."""
    return session.scalar(select(LetterRow).where(LetterRow.claim_id == claim_id, LetterRow.status == "signed")
                          .order_by(LetterRow.letter_id.desc()).limit(1))
