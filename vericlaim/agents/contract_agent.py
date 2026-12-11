"""Contract RAG agent (BUILD_GUIDE S5): clause loading, BM25 retrieval, applicability.

Pipeline position
-----------------
Runs AFTER the specialist agents (form / policy / document / image) and AFTER the
consistency check, because rule ``C-04`` reads ``store.consistency``.  It reads only
the ``EvidenceStore`` (never the claim file, never raw text), so the arbiter that
follows stays blind.

Two stages, on purpose
----------------------
1. **Retrieval (BM25)** ranks the clauses against a query built from the store's
   facts.  It is deterministic, has no dependency and returns scores that can be
   shown in a demo.  Retrieval only *suggests*.
2. **Applicability rules** decide which clauses may be cited.  A clause that BM25
   likes but whose rule is false is never returned (guide pitfall: "do not let the
   arbiter cite a clause just because BM25 retrieved it").

Applicability rules (``assess``)
--------------------------------
    C-01  collision incident AND incident inside the policy period AND the policy
          covers collision AND the evidence needed to judge the damage exists
    C-02  mechanical failure (without another covering guarantee), or an incident
          type the policy does not cover
    C-03  required evidence is missing or unusable (no estimate, no usable photo
          when photos were attached, no incident description)
    C-04  the consistency check reports a MATERIAL contradiction, and the evidence
          is complete (a gap is never turned into a fraud signal, see C-03 and S6b)
    C-05  the claim is acceptable (eligible, no review blocker) AND the policy states
          a deductible (a stated deductible of 0 counts: nothing to subtract, but the
          clause still governs the amount)

Output
------
* ``store.clause_ids``: applicable clause ids, sorted.
* ``ev-contract-coverage-assessment`` (``source_type="contract"``): a derived, citable
  fact ``{status: eligible|excluded|undetermined, reasons, review_blockers, accepted,
  applicable_clauses, basis_evidence_ids}``.  ``status`` is about *coverage*; whether
  the claim can be paid automatically is ``accepted``.
* ``retrieve_with_scores`` returns the BM25 score and the rule verdict of every clause,
  and ``retrieve`` logs them.

Unknown facts are never guessed: a missing policy period, coverage mapping or incident
type gives ``status="undetermined"`` and no coverage clause.
"""

from __future__ import annotations

import logging
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from vericlaim.schemas import Clause, ErrorState, Evidence, EvidenceStore, ExtractionError

__all__ = [
    "ASSESSMENT_ID",
    "Assessment",
    "BM25Index",
    "RetrievalHit",
    "assess",
    "build_query",
    "load_clauses",
    "retrieve",
    "retrieve_with_scores",
    "tokenize",
]

log = logging.getLogger(__name__)

ASSESSMENT_ID = "ev-contract-coverage-assessment"
BM25_K1 = 1.5
BM25_B = 0.75

# `## Clause C-01 - Collision damage` (hyphen, en dash or em dash between id and title)
_CLAUSE_HEADER = re.compile(r"^##[ \t]+Clause[ \t]+(C-\d+)[ \t]+[-–—][ \t]+(.+?)[ \t]*$", re.MULTILINE)
_ANY_H2 = re.compile(r"^##(?!#)", re.MULTILINE)


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #


def load_clauses(path: Path) -> list[Clause]:
    """Parse the contract markdown into ``Clause`` objects, in file order.

    Raises ``ExtractionError`` when the file is unreadable, has no clause, repeats a
    clause id or contains a clause the schema rejects: a contract that cannot be read
    must be an explicit failure, never an empty list the pipeline would treat as
    "no clause applies".
    """
    path = Path(path)
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise ExtractionError(
            f"contract unreadable: {type(exc).__name__}", state=ErrorState.extraction_failed, where="contract_agent"
        ) from exc

    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    headers = list(_CLAUSE_HEADER.finditer(text))
    if not headers:
        raise ExtractionError(
            "contract has no '## Clause C-xx - Title' section", state=ErrorState.extraction_failed, where="contract_agent"
        )

    boundaries = [m.start() for m in _ANY_H2.finditer(text)]
    clauses: list[Clause] = []
    seen: set[str] = set()
    for m in headers:
        clause_id, title = m.group(1), m.group(2).strip()
        if clause_id in seen:
            raise ExtractionError(
                f"contract repeats clause {clause_id}", state=ErrorState.extraction_failed, where="contract_agent"
            )
        seen.add(clause_id)
        end = next((b for b in boundaries if b > m.start()), len(text))
        body = text[m.end() : end].strip()
        try:
            clauses.append(Clause(clause_id=clause_id, title=title, text=body))
        except ValidationError as exc:
            raise ExtractionError(
                f"clause {clause_id} is invalid: {exc.errors()[0]['msg']}",
                state=ErrorState.extraction_failed,
                where="contract_agent",
            ) from exc
    return clauses


# --------------------------------------------------------------------------- #
# BM25
# --------------------------------------------------------------------------- #


def tokenize(text: str) -> list[str]:
    """Lowercase, accent-stripped alphanumeric tokens with a trivial plural strip.

    ``"Contradictions"`` and ``"contradiction"`` must match; nothing smarter than
    dropping one trailing ``s`` (not ``ss``) from words longer than three letters,
    applied identically to documents and queries.
    """
    decomposed = unicodedata.normalize("NFKD", text or "")
    plain = "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower()
    tokens = re.findall(r"[a-z0-9]+", plain)
    return [t[:-1] if len(t) > 3 and t.endswith("s") and not t.endswith("ss") else t for t in tokens]


class BM25Index:
    """Okapi BM25 over ``title + text`` of each clause (``k1=1.5``, ``b=0.75``).

    IDF is ``ln(1 + (N - df + 0.5) / (df + 0.5))`` (never negative, which matters with
    five tiny documents).  Ties are broken by clause id so the order is reproducible.
    """

    def __init__(self, clauses: list[Clause], *, k1: float = BM25_K1, b: float = BM25_B) -> None:
        self.clauses = list(clauses)
        self.k1, self.b = k1, b
        self._tf: list[Counter[str]] = [Counter(tokenize(f"{c.title} {c.text}")) for c in self.clauses]
        self._len = [sum(tf.values()) for tf in self._tf]
        n = len(self.clauses)
        self._avgdl = (sum(self._len) / n) if n else 0.0
        df: Counter[str] = Counter()
        for tf in self._tf:
            df.update(tf.keys())
        self._idf = {t: math.log(1.0 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}

    def score(self, query: str) -> list[tuple[Clause, float]]:
        """Every clause with its BM25 score (0.0 when nothing matches), best first."""
        terms = tokenize(query)
        out: list[tuple[Clause, float]] = []
        for clause, tf, dl in zip(self.clauses, self._tf, self._len, strict=True):
            s = 0.0
            for term in terms:  # repeated query terms count repeatedly (standard BM25)
                f = tf.get(term, 0)
                if not f:
                    continue
                norm = 1.0 - self.b + (self.b * dl / self._avgdl if self._avgdl else 0.0)
                s += self._idf[term] * (f * (self.k1 + 1.0)) / (f + self.k1 * norm)
            out.append((clause, s))
        out.sort(key=lambda pair: (-pair[1], pair[0].clause_id))
        return out


# --------------------------------------------------------------------------- #
# Facts read from the store
# --------------------------------------------------------------------------- #


def _attr(store: EvidenceStore, evidence_id: str, key: str) -> Any:
    ev = store.get(evidence_id)
    return None if ev is None else ev.attributes.get(key)


def _flag(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


@dataclass(frozen=True)
class _Facts:
    incident_type: str | None
    in_period: bool | None
    covers: bool | None
    deductible: float | None
    material_contradictions: bool
    integrity_issue: bool
    fraud_high: bool
    missing: tuple[str, ...]
    basis: tuple[str, ...]
    confidence: float


def _gather(store: EvidenceStore) -> _Facts:
    itype = _attr(store, "ev-policy-coverage", "incident_type") or _attr(store, "ev-form-incident-type", "incident_type")
    itype = itype.strip().lower() if isinstance(itype, str) and itype.strip() else None

    deductible_raw = _attr(store, "ev-policy-deductible", "deductible_eur")
    deductible = float(deductible_raw) if isinstance(deductible_raw, (int, float)) and not isinstance(deductible_raw, bool) else None

    # --- required evidence (clause C-03) ---
    missing: list[str] = []
    if store.get("ev-pdf-estimate-amount") is None:
        missing.append("estimate_missing")
    images = store.by_prefix("ev-image-")
    if images:
        usable = [
            e
            for e in images
            if e.evidence_id.endswith(("-damage", "-clear")) and not e.attributes.get("low_quality")
        ]
        if not usable:
            missing.append("images_unusable")
    description = store.get("ev-form-description")
    if description is None or description.attributes.get("description_provided") is not True:
        missing.append("description_missing")

    # --- material contradictions (clause C-04) ---
    c = store.consistency
    material = c.status == "inconsistent" or any(
        d.category == "contradiction" and d.severity == "major" for d in c.details
    )

    integrity = any(ev.attributes.get("integrity_issue") is True for ev in store.evidences)

    basis = tuple(
        i
        for i in ("ev-form-incident-type", "ev-policy-period", "ev-policy-coverage", "ev-policy-deductible")
        if store.get(i) is not None
    )
    confs = [store.get(i).confidence for i in basis if store.get(i) is not None]  # type: ignore[union-attr]
    return _Facts(
        incident_type=itype,
        in_period=_flag(_attr(store, "ev-policy-period", "incident_in_policy_period")),
        covers=_flag(_attr(store, "ev-policy-coverage", "coverage_includes_incident_type")),
        deductible=deductible,
        material_contradictions=material,
        integrity_issue=integrity,
        fraud_high=store.fraud.risk_level == "high",
        missing=tuple(missing),
        basis=basis,
        confidence=min(confs) if confs else 0.5,
    )


# --------------------------------------------------------------------------- #
# Applicability rules
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Assessment:
    status: str  # "eligible" | "excluded" | "undetermined"
    reasons: tuple[str, ...]
    review_blockers: tuple[str, ...]
    accepted: bool
    applicable: frozenset[str]
    facts: _Facts = field(repr=False, compare=False)


def assess(store: EvidenceStore) -> Assessment:
    """Pure function of the store: which clauses apply and why."""
    f = _gather(store)
    reasons: list[str] = []
    c02 = False

    # --- coverage status -------------------------------------------------- #
    if f.incident_type == "mechanical_failure" and f.covers is not True:
        c02 = True
        reasons.append("mechanical_failure_without_insured_collision")
    elif f.incident_type not in (None, "mechanical_failure") and f.covers is False:
        c02 = True
        reasons.append("incident_type_not_covered_by_policy")
    if f.in_period is False:
        reasons.append("incident_outside_policy_period")

    if reasons:
        status = "excluded"
    else:
        unknown: list[str] = []
        if f.incident_type is None:
            unknown.append("incident_type_unknown")
        if f.in_period is None:
            unknown.append("policy_period_unknown")
        if f.covers is None:
            unknown.append("coverage_unknown")
        if f.incident_type == "mechanical_failure" and f.covers is True:
            unknown.append("mechanical_failure_covered_by_other_guarantee")
        elif f.incident_type not in (None, "collision", "mechanical_failure"):
            unknown.append("incident_type_not_handled_by_contract")
        if unknown:
            status, reasons = "undetermined", unknown
        elif f.missing:
            status, reasons = "undetermined", list(f.missing)
        else:
            status, reasons = "eligible", ["collision_in_policy_period_and_covered"]

    # --- blockers: why an eligible claim may not be paid automatically ----- #
    blockers: list[str] = []
    if f.missing:
        blockers.append("missing_required_evidence")
    if f.material_contradictions:
        blockers.append("material_contradictions")
    if f.integrity_issue:
        blockers.append("integrity_issue")
    if f.fraud_high:
        blockers.append("fraud_risk_high")
    accepted = status == "eligible" and not blockers

    # --- clauses ----------------------------------------------------------- #
    applicable: set[str] = set()
    if status == "eligible":  # collision + period + coverage + evidence to judge the damage
        applicable.add("C-01")
    if c02:
        applicable.add("C-02")
    if f.missing:
        applicable.add("C-03")
    if f.material_contradictions and not f.missing:
        applicable.add("C-04")
    if accepted and f.deductible is not None:
        applicable.add("C-05")

    return Assessment(status, tuple(reasons), tuple(blockers), accepted, frozenset(applicable), f)


# --------------------------------------------------------------------------- #
# Query, retrieval
# --------------------------------------------------------------------------- #


def build_query(store: EvidenceStore) -> str:
    """Query text derived from the store's facts (no free text from the claimant)."""
    f = _gather(store)
    parts: list[str] = []
    if f.incident_type == "mechanical_failure":
        parts.append("mechanical failure excluded collision")
    elif f.incident_type is not None:
        parts.append("collision damage covered policy effective dates declared event")
    if f.covers is False:
        parts.append("excluded coverage")
    if f.missing:
        parts.append("missing evidence description evidence requirement human review")
    if f.material_contradictions:
        parts.append("contradiction declared date damage description repair estimate fraud review")
    if f.deductible is not None:
        parts.append("deductible policy subtracted repair amount accepted covered claim")
    return " ".join(parts)


@dataclass(frozen=True)
class RetrievalHit:
    clause: Clause
    score: float
    rank: int
    applicable: bool
    #: True when BM25 scored the clause above zero.  An applicable clause with
    #: ``retrieved=False`` signals a query-construction gap (it is still returned).
    retrieved: bool


def retrieve_with_scores(store: EvidenceStore, clauses: list[Clause]) -> tuple[Assessment, list[RetrievalHit]]:
    """BM25 ranking of every clause plus the rule verdict (does not modify the store)."""
    assessment = assess(store)
    ranked = BM25Index(clauses).score(build_query(store))
    hits = [
        RetrievalHit(
            clause=clause,
            score=score,
            rank=i + 1,
            applicable=clause.clause_id in assessment.applicable,
            retrieved=score > 0.0,
        )
        for i, (clause, score) in enumerate(ranked)
    ]
    return assessment, hits


def _assessment_evidence(store: EvidenceStore, a: Assessment, clause_ids: list[str]) -> Evidence:
    if a.status == "excluded":
        claim = "Evaluation contractuelle : sinistre exclu de la garantie (" + ", ".join(a.reasons) + ")."
    elif a.status == "eligible":
        tail = "acceptable" if a.accepted else "a verifier (" + ", ".join(a.review_blockers) + ")"
        claim = f"Evaluation contractuelle : sinistre eligible a la garantie collision, {tail}."
    else:
        claim = "Evaluation contractuelle : eligibilite non determinee (" + ", ".join(a.reasons) + ")."
    return Evidence(
        evidence_id=ASSESSMENT_ID,
        source_type="contract",
        source_ref="auto-policy-synthetic.md#coverage-assessment",
        claim=claim,
        confidence=a.facts.confidence,
        attributes={
            "status": a.status,
            "reasons": list(a.reasons),
            "review_blockers": list(a.review_blockers),
            "accepted": a.accepted,
            "applicable_clauses": clause_ids,
            "basis_evidence_ids": list(a.facts.basis),
        },
    )


def retrieve(store: EvidenceStore, clauses: list[Clause], *, emit_assessment: bool = True) -> list[Clause]:
    """Return the applicable clauses (sorted by id) and record them in the store.

    Side effects, both idempotent: ``store.clause_ids`` is replaced, and
    ``ev-contract-coverage-assessment`` is replaced (not duplicated) when
    ``emit_assessment`` is true.  A rule that fires for a clause missing from
    ``clauses`` adds an ``extraction_failed`` error rather than passing silently.
    """
    assessment, hits = retrieve_with_scores(store, clauses)
    by_id = {c.clause_id: c for c in clauses}

    for hit in hits:
        log.info(
            "contract retrieval claim=%s rank=%d %s score=%.3f applicable=%s",
            store.claim_id, hit.rank, hit.clause.clause_id, hit.score, hit.applicable,
        )
        if hit.applicable and not hit.retrieved:
            log.warning("clause %s applies by rule but BM25 scored 0: check build_query", hit.clause.clause_id)

    for cid in sorted(assessment.applicable - by_id.keys()):
        store.add_error(ErrorState.extraction_failed, "contract_agent", f"clause {cid} applies but is not in the loaded contract")

    selected = [by_id[cid] for cid in sorted(assessment.applicable) if cid in by_id]
    store.clause_ids = [c.clause_id for c in selected]

    if emit_assessment:
        store.evidences[:] = [e for e in store.evidences if e.evidence_id != ASSESSMENT_ID]
        store.add(_assessment_evidence(store, assessment, store.clause_ids))
    return selected