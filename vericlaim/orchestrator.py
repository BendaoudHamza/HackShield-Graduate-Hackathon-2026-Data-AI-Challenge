"""S8 - Deterministic orchestrator.

Plain Python, no LLM decides which step runs. ``Pipeline.run`` / ``Pipeline.run_raw`` always end
with a usable ``Decision``: every failure becomes an explicit error state in the store and the
claim goes to a human, never to an automatic approval.

Flow (BUILD_GUIDE S8)
---------------------
1. ``intake``      ``IntakeError`` -> ``ev-intake-validation`` + ``invalid_input``; the specialists,
                   consistency, contract and fraud steps are skipped, the arbiter runs on that store.
2. specialists     form, policy, document, image run in parallel (``ThreadPoolExecutor``). Each is
                   isolated: an exception -> ``extraction_failed`` (or the state carried by an
                   ``ExtractionError``) + an explicit "missing" evidence. Results are merged in the
                   FIXED order form, policy, document, image, whatever order the threads finish in.
                   An agent may only create evidence with its own id prefix (``ev-form-`` ...).
3. lifting         evidence flagged ``low_quality`` becomes a ``low_quality`` error, evidence flagged
                   ``integrity_issue`` becomes a ``needs_human_review`` error (agents only flag, the
                   orchestrator owns the error states).
4. consistency -> contract -> fraud, sequential, each in ``try/except`` (failure -> error state).
5. arbiter (rules, or the optional LLM wrapper) -> ``validate_decision``. Any violation ->
   ``citation_invalid`` and a safe fallback (undetermined / human_review / confidence 0.0).
6. final guard: ``covered`` never leaves while ``store.errors`` is not empty.
7. draft letter. Per-step timings with ``time.perf_counter()``.

The arbiter and the validator receive the APPLICABLE clauses only (loaded AND in
``store.clause_ids``), so a clause that was merely retrieved can never be cited.

Nothing here puts a file path or raw document text in the store: error messages are reduced to an
exception type name or a sanitized one-liner, because the store is what the arbiter (and the
optional LLM) reads.

``overrides`` (tests, demos): a dict ``{step: callable}`` that replaces one step. Keys and call
signatures: ``form|policy|document|image(claim, base_dir)``, ``consistency(store)``,
``contract(store, clauses)``, ``fraud(store)``, ``arbiter(store, clauses)``,
``validator(decision, store, clauses)``, ``letter(decision, store, clauses)``.

``vericlaim.letter`` (S9) is expected to expose ``draft_letter(decision, store, clauses) -> str``.
Until it exists a small neutral French fallback letter is used.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vericlaim import arbiter, intake, validator
from vericlaim.agents import (
    consistency_agent,
    contract_agent,
    document_agent,
    form_agent,
    fraud_agent,
    image_agent,
    policy_agent,
)
from vericlaim.schemas import (
    Claim,
    Clause,
    Conclusion,
    Decision,
    DuplicateEvidenceError,
    ErrorState,
    Evidence,
    EvidenceStore,
    ExtractionError,
    IntakeError,
)

__all__ = ["CONTRACT_FILE_NAME", "Pipeline", "RunResult", "SPECIALIST_ORDER"]

log = logging.getLogger(__name__)

CONTRACT_FILE_NAME = "auto-policy-synthetic.md"
INTAKE_EVIDENCE_ID = "ev-intake-validation"
UNKNOWN_CLAIM_ID = "UNKNOWN"

#: (name, evidence id prefix the agent is allowed to create). The tuple order IS the merge order.
SPECIALIST_ORDER: tuple[tuple[str, str], ...] = (
    ("form", "ev-form-"),
    ("policy", "ev-policy-"),
    ("document", "ev-pdf-"),
    ("image", "ev-image-"),
)
_SPECIALIST_MODULES = {
    "form": form_agent,
    "policy": policy_agent,
    "document": document_agent,
    "image": image_agent,
}

#: Explicit "missing" evidence inserted when a specialist fails: (id, source_type, sentence).
_FAILURE_EVIDENCE: dict[str, tuple[str, str, str]] = {
    "form": (
        "ev-form-extraction-failed",
        "form",
        "Le formulaire de declaration n'a pas pu etre lu : les informations declarees sont indisponibles.",
    ),
    "policy": (
        "ev-policy-extraction-failed",
        "form",
        "Les conditions de la police n'ont pas pu etre lues : la couverture ne peut pas etre verifiee.",
    ),
    "document": (
        "ev-pdf-missing-estimate",
        "pdf",
        "Le devis de reparation n'a pas pu etre lu : il est considere comme indisponible.",
    ),
    "image": (
        "ev-image-extraction-failed",
        "image",
        "Les photos du sinistre n'ont pas pu etre analysees : leur contenu est indisponible.",
    ),
}

_PATH_LIKE = re.compile(r"\S*[\\/]\S*")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_REASON = re.compile(r"^[a-z0-9_-]{1,40}$")
_MAX_MESSAGE = 200
_MAX_PROBLEMS = 10


# --------------------------------------------------------------------------- #
# Result
# --------------------------------------------------------------------------- #


@dataclass
class RunResult:
    """Everything one run produced."""

    claim_id: str
    store: EvidenceStore
    #: The APPLICABLE clauses (the ones the arbiter and the validator were given).
    clauses: list[Clause]
    decision: Decision
    letter: str
    #: Seconds per step (``intake``, ``form`` ... ``arbiter``, ``validator``, ``letter``, ``total``).
    timings: dict[str, float] = field(default_factory=dict)
    #: ``"rules"`` or ``"llm"`` (which arbiter produced the decision), ``"fallback"`` if replaced.
    arbiter_source: str = "rules"
    #: Non-fatal notes (e.g. the letter template failed and the fallback letter was used).
    warnings: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #


def _safe_text(text: object, limit: int = _MAX_MESSAGE) -> str:
    """One short line, no control characters, path-looking tokens replaced."""
    line = " ".join(_CONTROL.sub(" ", str(text)).split())
    return _PATH_LIKE.sub("<path>", line)[:limit]


def _exc_message(exc: BaseException) -> str:
    """A message safe to store: controlled text for our own errors, only the type name otherwise."""
    if isinstance(exc, (ExtractionError, IntakeError)):
        return _safe_text(exc)
    return f"unexpected {type(exc).__name__}"


def _claim_id_of(value: object) -> str:
    if isinstance(value, str):
        cleaned = " ".join(_CONTROL.sub(" ", value).split())[:120]
        if cleaned:
            return cleaned
    return UNKNOWN_CLAIM_ID


@contextmanager
def _timed(timings: dict[str, float], key: str) -> Iterator[None]:
    start = time.perf_counter()
    try:
        yield
    finally:
        timings[key] = round(timings.get(key, 0.0) + time.perf_counter() - start, 6)


def _unique_states(store: EvidenceStore, *extra: ErrorState) -> list[ErrorState]:
    states: list[ErrorState] = []
    for state in [*(e.state for e in store.errors), *extra]:
        if state not in states:
            states.append(state)
    return states


def _anchor_ids(store: EvidenceStore) -> list[str]:
    """One evidence id that exists, preferring the one that explains why a human must look."""
    for evidence_id in (INTAKE_EVIDENCE_ID, "ev-form-incident-date", "ev-form-incident-type"):
        if store.get(evidence_id) is not None:
            return [evidence_id]
    flagged = [
        e.evidence_id
        for e in store.evidences
        if e.attributes.get("integrity_issue") is True or e.attributes.get("missing") is True
    ]
    if flagged:
        return flagged[:1]
    return [e.evidence_id for e in store.evidences[:1]]


def _safe_decision(store: EvidenceStore, explanation: str, *extra: ErrorState) -> Decision:
    """The decision used whenever anything is wrong: undetermined, human review, confidence 0.0.

    It cites an evidence that exists, so it passes the validator itself."""
    cited = _anchor_ids(store)
    return Decision(
        claim_id=store.claim_id,
        decision="undetermined",
        route="human_review",
        fraud_score=store.fraud.score,
        fraud_signals=list(store.fraud.signals),
        eligible_amount_eur=None,
        citations=list(cited),
        confidence=0.0,
        needs_human_review=True,
        explanation=explanation,
        reasoning=[
            Conclusion(
                kind="human_review",
                statement="Le dossier est transmis a un gestionnaire pour verification.",
                citations=list(cited),
            )
        ],
        error_states=_unique_states(store, *extra, ErrorState.needs_human_review),
    )


# --------------------------------------------------------------------------- #
# Fallback letter (replaced by vericlaim.letter in S9)
# --------------------------------------------------------------------------- #

_LETTER_HEADER = "PROJET - a valider par un gestionnaire"


def _fallback_letter(decision: Decision, store: EvidenceStore, clauses: Sequence[Clause]) -> str:
    if decision.decision == "covered":
        body = (
            "Votre declaration est acceptee. "
            f"Le montant eligible est de {decision.eligible_amount_eur:g} EUR."
            if decision.eligible_amount_eur is not None
            else "Votre declaration est acceptee."
        )
    elif decision.decision == "not_covered":
        body = "Votre declaration ne peut pas etre prise en charge au titre de votre contrat."
    elif decision.route == "fraud_review":
        body = "Des elements de votre dossier necessitent une verification complementaire."
    else:
        body = "Votre dossier necessite une verification complementaire par un gestionnaire."
    cited_clauses = sorted(c for c in decision.citations if c.startswith("C-"))
    cited_evidence = [c for c in decision.citations if not c.startswith("C-")]
    return "\n".join(
        [
            _LETTER_HEADER,
            "",
            f"Dossier : {store.claim_id}",
            "",
            body,
            "",
            decision.explanation,
            "",
            "Clauses citees : " + (", ".join(cited_clauses) or "aucune"),
            "Elements cites : " + (", ".join(cited_evidence) or "aucun"),
        ]
    )


def _load_draft_letter() -> Callable[..., str] | None:
    """The S9 letter function, or None if it is missing or broken (the fallback letter is used)."""
    try:
        from vericlaim.letter import draft_letter  # type: ignore[import-not-found]
    except Exception as exc:  # ModuleNotFoundError, ImportError (name missing), or an error inside letter.py
        log.warning("vericlaim.letter unavailable: %s", type(exc).__name__)
        return None
    return draft_letter if callable(draft_letter) else None


# --------------------------------------------------------------------------- #
# Pipeline
# --------------------------------------------------------------------------- #


class Pipeline:
    """Deterministic claim pipeline. One instance can be reused for many claims."""

    def __init__(
        self,
        *,
        contract_path: Path | str | None = None,
        policies_path: Path | str | None = None,
        use_llm: bool = False,
        llm_config: Any = None,
        llm_completion: Callable[..., Any] | None = None,
        overrides: Mapping[str, Callable[..., Any]] | None = None,
        max_workers: int = 4,
    ) -> None:
        self.contract_path = Path(contract_path) if contract_path else None
        self.policies_path = Path(policies_path) if policies_path else None
        self.use_llm = use_llm
        self.llm_config = llm_config
        self.llm_completion = llm_completion
        self.overrides: dict[str, Callable[..., Any]] = dict(overrides or {})
        self.max_workers = max(1, int(max_workers))

    # ------------------------------------------------------------------ entry points

    def run(self, claim_path: Path | str, claim_id: str | None = None) -> RunResult:
        """Load a claims file (one object or a list) and run one claim. Never raises."""
        started = time.perf_counter()
        claim_path = Path(claim_path)
        timings: dict[str, float] = {}
        try:
            with _timed(timings, "load"):
                raw, policies = self._load_inputs(claim_path, claim_id)
        except IntakeError as exc:
            return self._intake_failure(
                _claim_id_of(claim_id), exc, claim_path.parent, timings, started, self.overrides
            )
        except Exception as exc:  # defensive: loading must never raise to the caller
            log.exception("unexpected error while loading claim inputs")
            return self._intake_failure(
                _claim_id_of(claim_id),
                IntakeError(f"unexpected {type(exc).__name__} while loading the claim file"),
                claim_path.parent,
                timings,
                started,
                self.overrides,
            )
        result = self.run_raw(raw, claim_path.parent, policies)
        result.timings = {**timings, **result.timings}
        return result

    def run_raw(
        self,
        raw: dict,
        base_dir: Path | str,
        policies: dict | None = None,
        overrides: Mapping[str, Callable[..., Any]] | None = None,
    ) -> RunResult:
        """Run one raw claim dict. Never raises: any failure ends in an explicit error state."""
        started = time.perf_counter()
        base = Path(base_dir)
        steps = {**self.overrides, **(overrides or {})}
        claim_id = _claim_id_of(raw.get("claim_id") if isinstance(raw, dict) else None)
        timings: dict[str, float] = {}
        try:
            return self._run_raw(raw, base, policies, steps, timings, started)
        except Exception:  # last line of defence: a bug here must not lose the claim
            log.exception("unexpected orchestrator failure for claim %s", claim_id)
            store = EvidenceStore(claim_id=claim_id)
            store.add_error(ErrorState.needs_human_review, "orchestrator", "unexpected internal failure")
            self._add_gap_evidence(store, "orchestrator")
            return self._finish_with_safe_decision(store, [], timings, started, steps)

    # ------------------------------------------------------------------ main flow

    def _run_raw(
        self,
        raw: dict,
        base_dir: Path,
        policies: dict | None,
        steps: Mapping[str, Callable[..., Any]],
        timings: dict[str, float],
        started: float,
    ) -> RunResult:
        # 1. intake
        try:
            with _timed(timings, "intake"):
                claim = intake.validate_claim(raw, base_dir, policies)
        except IntakeError as exc:
            claim_id = _claim_id_of(raw.get("claim_id") if isinstance(raw, dict) else None)
            return self._intake_failure(claim_id, exc, base_dir, timings, started, steps)

        store = EvidenceStore(claim_id=_claim_id_of(claim.claim_id))

        # 2. specialists (parallel), merged in a fixed order
        with _timed(timings, "specialists"):
            self._run_specialists(claim, base_dir, store, steps, timings)
        self._lift_flags(store)

        # 3. consistency -> contract -> fraud
        self._guarded(store, timings, "consistency", lambda: steps.get("consistency", consistency_agent.audit)(store))
        all_clauses = self._load_clauses(base_dir, store, timings)
        self._guarded(
            store,
            timings,
            "contract",
            lambda: steps.get("contract", contract_agent.retrieve)(store, all_clauses),
        )
        self._guarded(store, timings, "fraud", lambda: steps.get("fraud", fraud_agent.aggregate)(store))

        applicable = [c for c in all_clauses if c.clause_id in set(store.clause_ids)]
        return self._decide_and_finish(store, applicable, timings, started, steps)

    # ------------------------------------------------------------------ intake failure

    def _intake_failure(
        self,
        claim_id: str,
        exc: IntakeError,
        base_dir: Path,
        timings: dict[str, float],
        started: float,
        steps: Mapping[str, Callable[..., Any]],
    ) -> RunResult:
        store = EvidenceStore(claim_id=claim_id)
        problems = [_safe_text(p) for p in (exc.problems or ["invalid input"])]
        shown = problems[:_MAX_PROBLEMS]
        store.add(
            Evidence(
                evidence_id=INTAKE_EVIDENCE_ID,
                source_type="form",
                source_ref="claim.json#intake",
                claim=(
                    f"Le dossier n'a pas passe la validation d'entree ({len(problems)} probleme(s)) : "
                    + " ; ".join(shown)
                )[:900],
                confidence=1.0,
                attributes={"invalid_input": True, "problem_count": len(problems), "problems": shown},
            )
        )
        store.add_error(ErrorState.invalid_input, "intake", "; ".join(shown)[:500] or "invalid input")
        return self._decide_and_finish(store, [], timings, started, steps)

    # ------------------------------------------------------------------ specialists

    def _run_specialists(
        self,
        claim: Claim,
        base_dir: Path,
        store: EvidenceStore,
        steps: Mapping[str, Callable[..., Any]],
        timings: dict[str, float],
    ) -> None:
        def job(name: str, fn: Callable[..., Any]) -> tuple[Any, BaseException | None, float]:
            begin = time.perf_counter()
            try:
                return fn(claim, base_dir), None, time.perf_counter() - begin
            except Exception as exc:  # isolation: one agent must not take the others down
                return None, exc, time.perf_counter() - begin

        with ThreadPoolExecutor(max_workers=self.max_workers, thread_name_prefix="vericlaim") as pool:
            futures = [
                (name, pool.submit(job, name, steps.get(name) or _SPECIALIST_MODULES[name].run))
                for name, _ in SPECIALIST_ORDER
            ]
            outcomes = {name: future.result() for name, future in futures}

        # Merge in the fixed order: the store (and the tests) never depend on thread timing.
        for name, prefix in SPECIALIST_ORDER:
            result, exc, seconds = outcomes[name]
            timings[name] = round(seconds, 6)
            self._merge(store, name, prefix, result, exc)

    def _merge(
        self, store: EvidenceStore, name: str, prefix: str, result: Any, exc: BaseException | None
    ) -> None:
        added = 0
        failed = False
        if exc is not None:
            state = exc.state if isinstance(exc, ExtractionError) else ErrorState.extraction_failed
            store.add_error(state, name, _exc_message(exc))
            failed = True
            log.warning("specialist %s failed: %s", name, type(exc).__name__)
        elif not isinstance(result, (list, tuple)):
            store.add_error(ErrorState.extraction_failed, name, "the agent did not return a list of evidence")
            failed = True
        else:
            for item in result:
                if not isinstance(item, Evidence):
                    store.add_error(ErrorState.extraction_failed, name, "the agent returned something that is not evidence")
                    failed = True
                elif not item.evidence_id.startswith(prefix):
                    store.add_error(
                        ErrorState.extraction_failed, name, f"evidence id {item.evidence_id!r} is outside this agent's prefix"
                    )
                    failed = True
                else:
                    try:
                        store.add(item)
                        added += 1
                    except DuplicateEvidenceError:
                        store.add_error(ErrorState.extraction_failed, name, f"duplicate evidence id {item.evidence_id!r}")
                        failed = True
        if failed and added == 0:
            self._add_gap_evidence(store, name)

    @staticmethod
    def _add_gap_evidence(store: EvidenceStore, name: str) -> None:
        evidence_id, source_type, sentence = _FAILURE_EVIDENCE.get(
            name,
            ("ev-form-extraction-failed", "form", "Une etape de traitement a echoue : des informations sont indisponibles."),
        )
        if store.get(evidence_id) is not None:
            return
        store.add(
            Evidence(
                evidence_id=evidence_id,
                source_type=source_type,  # type: ignore[arg-type]
                source_ref="orchestrator#extraction-failed",
                claim=sentence,
                confidence=1.0,
                attributes={"missing": True, "reason": "extraction_failed", "low_quality": True, "agent": name},
            )
        )

    @staticmethod
    def _lift_flags(store: EvidenceStore) -> None:
        """Agents only flag; the orchestrator turns flags into explicit error states."""
        already = {e.where for e in store.errors}
        for ev in list(store.evidences):
            attrs = ev.attributes
            if ev.evidence_id in already:
                continue
            if attrs.get("integrity_issue") is True:
                store.add_error(
                    ErrorState.needs_human_review,
                    ev.evidence_id,
                    "instruction-like text was detected and withheld; a handler must check the file",
                )
            elif attrs.get("low_quality") is True and attrs.get("agent") is None:
                reason = attrs.get("reason")
                reason = reason if isinstance(reason, str) and _REASON.match(reason) else "unknown"
                store.add_error(ErrorState.low_quality, ev.evidence_id, f"input unreadable or unusable ({reason})")

    # ------------------------------------------------------------------ reasoning steps

    @staticmethod
    def _guarded(store: EvidenceStore, timings: dict[str, float], name: str, call: Callable[[], Any]) -> None:
        try:
            with _timed(timings, name):
                call()
        except Exception as exc:
            log.warning("step %s failed: %s", name, type(exc).__name__)
            state = exc.state if isinstance(exc, ExtractionError) else ErrorState.needs_human_review
            store.add_error(state, name, _exc_message(exc))

    def _load_clauses(self, base_dir: Path, store: EvidenceStore, timings: dict[str, float]) -> list[Clause]:
        try:
            with _timed(timings, "contract_load"):
                path = self._contract_file(base_dir)
                return contract_agent.load_clauses(path)
        except Exception as exc:
            state = exc.state if isinstance(exc, ExtractionError) else ErrorState.extraction_failed
            store.add_error(state, "contract_load", _exc_message(exc))
            return []

    def _contract_file(self, base_dir: Path) -> Path:
        if self.contract_path is not None:
            return self.contract_path
        candidates = (
            base_dir / "contracts" / CONTRACT_FILE_NAME,
            base_dir.parent / "synthetic-dataset" / "contracts" / CONTRACT_FILE_NAME,
            Path("data") / "synthetic-dataset" / "contracts" / CONTRACT_FILE_NAME,
        )
        for candidate in candidates:
            if candidate.is_file():
                return candidate
        raise ExtractionError("contract file not found", where="contract_load")

    # ------------------------------------------------------------------ decision

    def _arbitrate(
        self, store: EvidenceStore, clauses: list[Clause], steps: Mapping[str, Callable[..., Any]]
    ) -> tuple[Decision, str]:
        custom = steps.get("arbiter")
        if custom is not None:
            return custom(store, clauses), "rules"
        if self.use_llm:
            from vericlaim.llm_arbiter import llm_arbitrate  # lazy: needs neither litellm nor a key

            run = llm_arbitrate(store, clauses, config=self.llm_config, completion=self.llm_completion)
            return run.decision, run.source
        return arbiter.arbitrate(store, clauses), "rules"

    def _decide_and_finish(
        self,
        store: EvidenceStore,
        clauses: list[Clause],
        timings: dict[str, float],
        started: float,
        steps: Mapping[str, Callable[..., Any]],
    ) -> RunResult:
        source = "rules"
        try:
            with _timed(timings, "arbiter"):
                decision, source = self._arbitrate(store, clauses, steps)
        except Exception as exc:
            log.warning("arbiter failed: %s", type(exc).__name__)
            store.add_error(ErrorState.needs_human_review, "arbiter", _exc_message(exc))
            decision, source = _safe_decision(store, _FALLBACK_TEXT), "fallback"

        if source != "fallback":
            try:
                with _timed(timings, "validator"):
                    violations = list(steps.get("validator", validator.validate_decision)(decision, store, clauses))
            except Exception as exc:
                log.warning("validator failed: %s", type(exc).__name__)
                violations = [f"validator could not run ({type(exc).__name__})"]
            if violations:
                store.add_error(ErrorState.citation_invalid, "validator", _safe_text("; ".join(violations), 500))
                decision = _safe_decision(store, _FALLBACK_TEXT, ErrorState.citation_invalid)
                source = "fallback"

        # Final guard: nothing is paid automatically while an error is open.
        if decision.decision == "covered" and (
            store.errors or decision.route != "automatic" or decision.needs_human_review
        ):
            decision = _safe_decision(store, _FALLBACK_TEXT)
            source = "fallback"

        return self._finish(store, clauses, decision, source, timings, started, steps)

    def _finish_with_safe_decision(
        self,
        store: EvidenceStore,
        clauses: list[Clause],
        timings: dict[str, float],
        started: float,
        steps: Mapping[str, Callable[..., Any]],
    ) -> RunResult:
        decision = _safe_decision(store, _FALLBACK_TEXT)
        return self._finish(store, clauses, decision, "fallback", timings, started, steps)

    def _finish(
        self,
        store: EvidenceStore,
        clauses: list[Clause],
        decision: Decision,
        source: str,
        timings: dict[str, float],
        started: float,
        steps: Mapping[str, Callable[..., Any]],
    ) -> RunResult:
        warnings: list[str] = []
        letter_fn = steps.get("letter") or _load_draft_letter() or _fallback_letter
        try:
            with _timed(timings, "letter"):
                letter = letter_fn(decision, store, clauses)
            if not isinstance(letter, str) or not letter.strip():
                raise ValueError("empty letter")
        except Exception as exc:
            log.warning("letter failed: %s", type(exc).__name__)
            warnings.append(f"letter template failed ({type(exc).__name__}); fallback letter used")
            letter = _fallback_letter(decision, store, clauses)
        timings["total"] = round(time.perf_counter() - started, 6)
        return RunResult(
            claim_id=store.claim_id,
            store=store,
            clauses=list(clauses),
            decision=decision,
            letter=letter,
            timings=dict(timings),
            arbiter_source=source,
            warnings=warnings,
        )

    # ------------------------------------------------------------------ loading

    def _load_inputs(self, claim_path: Path, claim_id: str | None) -> tuple[dict, dict | None]:
        raws = intake.load_raw_claims(claim_path)
        if claim_id is None:
            if len(raws) != 1:
                raise IntakeError(f"the claims file holds {len(raws)} claims: pass a claim_id")
            raw = raws[0]
        else:
            matches = [r for r in raws if r.get("claim_id") == claim_id]
            if not matches:
                raise IntakeError(f"claim {_safe_text(claim_id, 60)!r} not found in the claims file")
            raw = matches[0]
        policies_file = self.policies_path or claim_path.parent / "policies.json"
        policies = intake.load_policies(policies_file) if policies_file.is_file() else None
        return raw, policies


_FALLBACK_TEXT = (
    "Decision indeterminee : le traitement automatique n'a pas pu etre mene a terme de maniere fiable. "
    "Le dossier est transmis a un gestionnaire pour verification."
)