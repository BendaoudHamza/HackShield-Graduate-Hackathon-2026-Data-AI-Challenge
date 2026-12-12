"""The blind arbiter: the routing table of the plan (section 4), first match wins, applied to one EvidenceStore and
the clause ids of the policy's general conditions. It never receives a file, a path or a database row.

    1 invalid claim or unknown policy           -> undetermined, human_review, invalid_input
    2 incident outside the policy dates         -> not_covered, automatic (C-01)
    3 excluded type or guarantee not bought     -> not_covered, automatic (C-02 for mechanical failure)
    4 required evidence missing or unreadable   -> undetermined, human_review (C-03)
      and rule 5 applies too                    -> undetermined, fraud_review (C-03, C-04)
    5 fraud score >= 0.5 or inconsistent        -> undetermined, fraud_review (C-01, C-04)
    6 no clause, unclear amount, an estimate
      without tax, a claim or an estimate
      > 10,000 EUR, ambiguous, low confidence,
      hidden text, or a clause not found or not
      met (RAG)                                 -> undetermined, human_review
    7 otherwise                                 -> covered, automatic (C-01, C-05)

Fraud is weighed from rule 5 on (spec 003, D1), and on rule 4 when rule 5 applies too: a missing document must not
let a claim with review signals reach a claims handler before the fraud analyst. A decision's confidence is that of
its weakest cited record (D2).
When the policy RAG ran (spec 005), a decision also cites the ev-contract-* records of its clauses, and a claim that
would be paid goes to a person when the search found no clause for it or found one of its conditions not met. Those
records can only make a route stricter: rules 1 to 5 do not read them.
Explanations are built from the cited records only, and say "review", never that anyone cheated (clause C-04).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection
from datetime import date

from vericlaim.evidence import Evidence
from vericlaim.fraud import estimates, fraud_label
from vericlaim.models import REVIEW_THRESHOLD, DecisionRecord, ErrorState, EvidenceStore

MIN_CONFIDENCE = 0.5  # below it a person decides (rule 6); the bar the image agent uses to call a box damage
MAX_AUTOMATIC_EUR = 10_000.0
GUARANTEE = {"collision": "collision_damage", "theft": "theft", "glass": "glass"}
EXCLUDED = {"mechanical_failure": "C-02"}  # incident types the general conditions exclude, and the clause
NO_CLAUSE = {"theft", "glass"}  # covered by a guarantee, but no clause of the general conditions describes them


def _eur(amount: float) -> str:
    return f"{amount:,.2f} EUR"


class _Claim:
    """The records the rules look at, found once."""

    def __init__(self, store: EvidenceStore):
        self.store = store
        self.by_id = {e.evidence_id: e for e in store.evidences}
        self.records = store.evidences
        self.type = self.attr("ev-form-incident-type", "type")
        day = self.attr("ev-form-incident-date", "date")
        self.day = date.fromisoformat(day) if day else None
        self.missing = [e for e in self.records if e.evidence_id.startswith("ev-missing-")]
        self.contract = [e for e in self.records if e.evidence_id.startswith("ev-contract-")]  # policy RAG
        self.unreadable = [e for e in self.records if e.attributes.get("error_state") == "extraction_failed"
                           or (e.source_type == "image" and e.attributes.get("error"))]
        images = [e for e in self.records if e.source_type == "image" and not e.attributes.get("error")]
        self.damage_images = [e for e in images if e.attributes.get("level") == "damage"]
        self.other_images = [e for e in images if e.attributes.get("level") in ("clear", "possible")]
        self.estimate_amounts = estimates(self.records, "amount_incl_tax") + [
            e for e in estimates(self.records, "amount_excl_tax") if e.attributes.get("amount_incl_tax") is None]

    def get(self, *ids: str) -> list[Evidence]:
        return [self.by_id[i] for i in ids if i in self.by_id]

    def attr(self, evidence_id: str, name: str):
        record = self.by_id.get(evidence_id)
        return record.attributes.get(name) if record else None


def _contract_reasons(c: _Claim, clauses: list[str]) -> tuple[list[str], list[Evidence]]:
    """Why the claim cannot be paid automatically on the clauses the policy RAG found (spec 005), and the records
    that say so. Nothing when the search did not run. Each clause a payment rests on must be found and not checked
    as not applying; no exclusion found may be checked as applying. Only the clause-level answer (`clause_applies`)
    is read: the single conditions are named by the model, so their true or false has no fixed meaning. An unknown
    answer changes nothing.
    """
    if not c.contract or not clauses:
        return [], []
    by_clause: dict[str, list[Evidence]] = defaultdict(list)
    for e in c.contract:
        if e.attributes.get("clause_id"):
            by_clause[e.attributes["clause_id"]].append(e)
    reasons, cited = [], []
    for k in clauses:
        if k not in by_clause:
            reasons.append(f"the search of the general conditions found no clause {k} for this claim")
            cited += [e for e in c.contract if e.attributes.get("error_state")]
            continue
        verdict = _applies(by_clause[k][0])
        if verdict and verdict["value"] == "false":
            reasons.append(f"the condition check found that clause {k} does not apply to this claim "
                           f"({', '.join(verdict['evidence_ids'])})")
            cited += by_clause[k][:1] + c.get(*verdict["evidence_ids"])
    for k, records in by_clause.items():
        verdict = _applies(records[0])
        if records[0].attributes.get("kind") == "exclusion" and verdict and verdict["value"] == "true":
            reasons.append(f"the condition check found that the exclusion {k} applies to this claim "
                           f"({', '.join(verdict['evidence_ids'])})")
            cited += records[:1] + c.get(*verdict["evidence_ids"])
    return reasons, list({e.evidence_id: e for e in cited}.values())


def _applies(record: Evidence) -> dict | None:
    """The clause-level answer of the condition check stored on a contract record, if it ran."""
    return next((x for x in record.attributes.get("conditions") or [] if x["condition"] == "clause_applies"), None)


def decide(store: EvidenceStore, clause_ids: Collection[str],  # noqa: C901 - the routing table, read top to bottom
           contract_version: int | None = None) -> DecisionRecord:
    """The decision for one claim, from its EvidenceStore only. `clause_ids` are the clauses the policy's general
    conditions contain; a clause that is not there is never cited.
    """
    c = _Claim(store)

    def record(rule: int, decision: str, route: str, cited: list[Evidence], clauses: list[str], explanation: str,
               eligible: float | None = None, error_state: ErrorState | None = None) -> DecisionRecord:
        weighed = rule >= 5 or route == "fraud_review"
        score = store.fraud.score if weighed else 0.0
        if not weighed and store.fraud.signals and rule in (2, 3):
            explanation += (f" Nothing is paid, so the {len(store.fraud.signals)} review signal(s) found in the "
                            "evidence are not weighed; they stay in the EvidenceStore for an analyst.")
        known_clauses = [k for k in clauses if k in clause_ids]
        found = [e for e in c.contract if e.attributes.get("clause_id") in known_clauses]
        ids = list(dict.fromkeys([e.evidence_id for e in cited] + [e.evidence_id for e in found]))
        return DecisionRecord(
            claim_id=store.claim_id, decision=decision, route=route, fraud_score=score,
            fraud_risk=fraud_label(score) if weighed else ("unknown" if rule in (1, 4) else "low"),
            fraud_signals=list(store.fraud.signals) if weighed else [], eligible_amount_eur=eligible,
            citations=ids + known_clauses or (["C-03"] if "C-03" in clause_ids else sorted(clause_ids)[:1]),
            confidence=round(min((e.confidence for e in cited), default=0.0), 2),
            needs_human_review=route != "automatic", explanation=explanation, error_state=error_state,
            review_threshold=REVIEW_THRESHOLD, rule=rule, contract_version=contract_version)

    # 1. The claim or its policy cannot be used.
    failures = c.get("ev-form-invalid-input", "ev-policy-not-found")
    policy_known = "ev-policy-coverage" in c.by_id and "ev-policy-dates" in c.by_id
    if failures or c.day is None or c.type not in (*GUARANTEE, *EXCLUDED) or not policy_known:
        reasons = [e.claim for e in failures] or ["The claim has no usable incident date, type or policy."]
        return record(1, "undetermined", "human_review", failures, [],
                      "A person must check this claim before anything else: " + " ".join(reasons),
                      error_state="invalid_input")

    incident, kind = c.by_id["ev-form-incident-date"], c.by_id["ev-form-incident-type"]
    coverage, dates = c.by_id["ev-policy-coverage"], c.by_id["ev-policy-dates"]
    start, end = date.fromisoformat(dates.attributes["from"]), date.fromisoformat(dates.attributes["to"])

    # 2. Outside the policy dates (C-01: covered when the incident occurs between the effective dates).
    if not start <= c.day <= end:
        return record(2, "not_covered", "automatic", [incident, dates], ["C-01"],
                      f"Not covered (C-01): the incident date {c.day} is outside the policy dates ({start} to {end}).")

    # 3. Excluded, or the guarantee was not bought.
    guarantees = coverage.attributes["coverage"]
    if c.type in EXCLUDED:
        return record(3, "not_covered", "automatic", [kind, coverage], [EXCLUDED[c.type]],
                      f"Not covered ({EXCLUDED[c.type]}): the declared incident is a {c.type.replace('_', ' ')} "
                      f"without a collision, which the general conditions exclude; the policy covers "
                      f"{', '.join(guarantees)}.")
    if GUARANTEE[c.type] not in guarantees:
        return record(3, "not_covered", "automatic", [kind, coverage], ["C-01"] if c.type == "collision" else [],
                      f"Not covered: the declared incident is a {c.type}, and the policy does not include "
                      f"{GUARANTEE[c.type]} (it covers {', '.join(guarantees)}).")

    # 4. Required evidence missing or unreadable (C-03: missing evidence requires human review, it proves nothing).
    # Step 1 only flags a photo it finds too small; the image agent still reads it and decides (spec 001, decision
    # 3). A damage it finds there is the evidence C-03 asks for, so the photo no longer counts as missing.
    missing = [e for e in c.missing if not (e.evidence_id == "ev-missing-damage-image" and c.damage_images)]
    reasons = [e.claim for e in missing + c.unreadable]
    cited = missing + c.unreadable
    if c.type == "collision" and not c.damage_images and "ev-missing-damage-image" not in c.by_id:
        possible = [e for e in c.other_images if e.attributes.get("level") == "possible"]
        reasons.append(f"No image clearly shows damage: the damage on {len(possible)} photo(s) is only possible "
                       f"(below {MIN_CONFIDENCE})." if possible else "No image shows damage.")
        cited += c.other_images
    if c.type == "collision" and not c.estimate_amounts and "ev-missing-estimate" not in c.by_id:
        reasons.append("No amount could be read from a repair estimate.")
    fraud, consistency = store.fraud, store.consistency
    flagged = fraud.score >= REVIEW_THRESHOLD or consistency.status == "inconsistent"  # rule 5
    signals = c.get(*fraud.evidence_ids, *consistency.evidence_ids)
    review = (f"review score {fraud.score} (threshold {REVIEW_THRESHOLD}): "
              + "; ".join(line.rsplit(" (", 1)[0] for line in fraud.signals + consistency.issues)  # without the ids
              + ". A signal is not proof: nobody is accused, and a person decides.")
    if reasons:
        low = any(e.attributes.get("low_quality_files") for e in missing)
        text = ("A person must review this claim (C-03): " + " ".join(reasons)
                + " Missing evidence is not a sign of anything; it only means the claim cannot be settled yet.")
        error_state = "extraction_failed" if c.unreadable else "low_quality" if low else None
        if flagged:  # the signals are reviewed first, before a claims handler decides (C-04)
            return record(4, "undetermined", "fraud_review", cited + signals, ["C-03", "C-04"],
                          f"{text} The evidence also requires a review before any payment (C-04), {review}",
                          error_state=error_state)
        return record(4, "undetermined", "human_review", cited, ["C-03"], text, error_state=error_state)

    # 5. Contradictions or review signals (C-04: a signal is not proof).
    if flagged:
        return record(5, "undetermined", "fraud_review", signals, ["C-01", "C-04"],
                      f"Requires a review before any payment (C-04), {review}")

    # What a covered decision would rest on (rules 6 and 7).
    claimed, deductible = c.get("ev-form-claimed-amount"), c.get("ev-policy-deductible")
    eur = [e for e in c.estimate_amounts if e.attributes.get("amount_eur") is not None]
    basis = [incident, dates, kind, coverage, *c.damage_images, *claimed, *eur[:1], *deductible]
    weakest = min(basis, key=lambda e: e.confidence)

    # 6. A person decides: no clause, an unclear amount, a large amount, or a weak fact.
    reasons, clauses = [], ["C-01", "C-05"]
    if c.type in NO_CLAUSE:
        reasons.append(f"no clause of the general conditions describes a {c.type} claim")
        clauses = []
    elif not eur or len(eur) < len(c.estimate_amounts):
        currency = next((e.attributes.get("currency") for e in c.estimate_amounts), None)
        reasons.append(f"the repair estimate is not in EUR ({currency or 'no currency'})")
    elif pretax := [e for e in eur if e.attributes.get("amount_incl_tax") is None]:
        reasons.append("the repair estimate gives no total with tax, only "
                       + ", ".join(f"{_eur(e.attributes['amount_eur'])} excl. tax" for e in pretax)
                       + "; whether the customer gets the VAT back is for a person to say")
    elif len({e.attributes["amount_eur"] for e in eur}) > 1:
        reasons.append("the repair estimates give different totals: "
                       + ", ".join(_eur(e.attributes["amount_eur"]) for e in eur))
    if not claimed:  # step 1 requires it; a claim loaded another way may lack it, and rule 7 cannot pay without it
        reasons.append("the claim gives no claimed amount")
    elif claimed[0].attributes["amount_eur"] > MAX_AUTOMATIC_EUR:
        reasons.append(f"the claimed amount is above {_eur(MAX_AUTOMATIC_EUR)}")
    if eur and (largest := max(e.attributes["amount_eur"] for e in eur)) > MAX_AUTOMATIC_EUR:
        reasons.append(f"the repair estimate ({_eur(largest)}) is above {_eur(MAX_AUTOMATIC_EUR)}")
    unclear = []
    if consistency.status == "ambiguous":
        reasons.append("the sources do not clearly agree: "
                       + "; ".join(line.rsplit(" (", 1)[0] for line in consistency.issues))
        unclear = c.get(*consistency.evidence_ids)
    if weakest.confidence < MIN_CONFIDENCE:
        reasons.append(f"the weakest fact ({weakest.evidence_id}) has confidence {weakest.confidence}, below "
                       f"{MIN_CONFIDENCE}")
    hidden = list({(e.attributes["document_type"], e.attributes["hidden_text"]): e  # one per document
                   for e in c.records if e.attributes.get("hidden_text")}.values())
    for e in hidden:
        reasons.append(f"the {e.attributes['document_type'].replace('_', ' ')} holds text that cannot be seen on the "
                       f"page ({e.attributes['hidden_text']}); a person compares it with what the page shows")
    searched, contract_cited = _contract_reasons(c, clauses)
    reasons += searched
    if reasons:
        return record(6, "undetermined", "human_review",
                      basis + c.estimate_amounts + hidden + unclear + contract_cited, clauses,
                      "A person must decide this claim: " + "; ".join(reasons) + ".", error_state="needs_human_review")

    # 7. Covered (C-01), minus the deductible (C-05).
    claimed_eur, estimate_eur = claimed[0].attributes["amount_eur"], eur[0].attributes["amount_eur"]
    deductible_eur = deductible[0].attributes["amount_eur"] if deductible else 0.0
    eligible = round(max(0.0, min(claimed_eur, estimate_eur) - deductible_eur), 2)
    return record(7, "covered", "automatic", basis, ["C-01", "C-05"],
                  f"Covered (C-01): a collision on {c.day}, within the policy dates ({start} to {end}), with "
                  f"collision_damage in the policy and damage shown on {len(c.damage_images)} image(s). Eligible "
                  f"amount (C-05): the lower of the claimed amount ({_eur(claimed_eur)}) and the repair estimate "
                  f"({_eur(estimate_eur)}), minus the deductible of {_eur(deductible_eur)}: {_eur(eligible)}."
                  + (" The repair costs no more than the deductible, so nothing is paid." if eligible == 0 else ""),
                  eligible=eligible)
