"""Deterministic Kleene strong three-valued logic (K3) and outcome-invariance helpers."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from enum import Enum
from itertools import product

from pydantic import BaseModel, ConfigDict, Field

DEFAULT_MAX_UNKNOWN_PREDICATES = 12


class TriBool(str, Enum):
    """Kleene strong three-valued truth value."""

    TRUE = "TRUE"
    FALSE = "FALSE"
    UNKNOWN = "UNKNOWN"


def from_optional_bool(value: bool | None) -> TriBool:
    """Convert a Python bool or None into a TriBool without conflating None with False."""
    if value is True:
        return TriBool.TRUE
    if value is False:
        return TriBool.FALSE
    if value is None:
        return TriBool.UNKNOWN
    raise TypeError(f"Expected bool or None, got {type(value).__name__}.")


def tri_not(value: TriBool) -> TriBool:
    """Kleene negation: NOT TRUE=FALSE, NOT FALSE=TRUE, NOT UNKNOWN=UNKNOWN."""
    if not isinstance(value, TriBool):
        raise TypeError(f"Expected TriBool, got {type(value).__name__}.")
    if value is TriBool.TRUE:
        return TriBool.FALSE
    if value is TriBool.FALSE:
        return TriBool.TRUE
    return TriBool.UNKNOWN


def tri_and(*values: TriBool) -> TriBool:
    """Kleene conjunction: FALSE dominates UNKNOWN; UNKNOWN dominates TRUE."""
    has_unknown = False
    for value in values:
        if not isinstance(value, TriBool):
            raise TypeError(f"Expected TriBool, got {type(value).__name__}.")
        if value is TriBool.FALSE:
            return TriBool.FALSE
        if value is TriBool.UNKNOWN:
            has_unknown = True
    return TriBool.UNKNOWN if has_unknown else TriBool.TRUE


def tri_or(*values: TriBool) -> TriBool:
    """Kleene disjunction: TRUE dominates UNKNOWN; UNKNOWN dominates FALSE."""
    has_unknown = False
    for value in values:
        if not isinstance(value, TriBool):
            raise TypeError(f"Expected TriBool, got {type(value).__name__}.")
        if value is TriBool.TRUE:
            return TriBool.TRUE
        if value is TriBool.UNKNOWN:
            has_unknown = True
    return TriBool.UNKNOWN if has_unknown else TriBool.FALSE


class OutcomeInvarianceResult(BaseModel):
    """Result of testing whether an outcome is invariant across all unknown predicate assignments.

    Known limitations of exhaustive boolean assignment enumeration:
    - Treats each UNKNOWN predicate as independently assignable to {False, True} unless
      inter-predicate constraints are enforced inside ``evaluator``.
    - Caps exhaustive enumeration at ``max_unknown_predicates`` (default 12, i.e., 4,096
      assignments); above the cap, fails safely to ``is_invariant=False`` and
      ``exhaustive=False`` rather than risking exponential blowup.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    is_invariant: bool
    invariant_outcome: str | None = None
    possible_outcomes: tuple[str, ...] = ()
    unknown_predicates: tuple[str, ...] = ()
    sensitive_predicates: tuple[str, ...] = ()
    assignments_evaluated: int = Field(ge=0)
    exhaustive: bool = True


def check_outcome_invariance(
    predicates: Mapping[str, TriBool],
    evaluator: Callable[[dict[str, bool]], str],
    *,
    max_unknown_predicates: int = DEFAULT_MAX_UNKNOWN_PREDICATES,
) -> OutcomeInvarianceResult:
    """Determine whether every boolean assignment to UNKNOWN predicates yields the same outcome.

    Args:
        predicates: Mapping of predicate names to ``TriBool`` values.
        evaluator: Pure deterministic function mapping concrete ``dict[str, bool]``
            predicate assignments to an outcome string (e.g., ``"covered"`` or ``"not_covered"``).
        max_unknown_predicates: Maximum number of UNKNOWN predicates to enumerate exhaustively.

    Returns:
        An immutable ``OutcomeInvarianceResult`` recording whether the outcome is invariant
        and which specific unknown predicates are outcome-sensitive.
    """
    if max_unknown_predicates < 0:
        raise ValueError("max_unknown_predicates must be >= 0.")

    fixed: dict[str, bool] = {}
    unknown_keys: list[str] = []
    for name in sorted(predicates.keys()):
        val = predicates[name]
        if not isinstance(val, TriBool):
            raise TypeError(f"Predicate {name!r} must be TriBool, got {type(val).__name__}.")
        if val is TriBool.UNKNOWN:
            unknown_keys.append(name)
        else:
            fixed[name] = val is TriBool.TRUE

    if len(unknown_keys) > max_unknown_predicates:
        return OutcomeInvarianceResult(
            is_invariant=False,
            invariant_outcome=None,
            possible_outcomes=(),
            unknown_predicates=tuple(unknown_keys),
            sensitive_predicates=tuple(unknown_keys),
            assignments_evaluated=0,
            exhaustive=False,
        )

    if not unknown_keys:
        outcome = str(evaluator(dict(fixed)))
        return OutcomeInvarianceResult(
            is_invariant=True,
            invariant_outcome=outcome,
            possible_outcomes=(outcome,),
            unknown_predicates=(),
            sensitive_predicates=(),
            assignments_evaluated=1,
            exhaustive=True,
        )

    outcome_by_bits: dict[tuple[bool, ...], str] = {}
    for bits in product((False, True), repeat=len(unknown_keys)):
        assignment = dict(fixed)
        for key, bit in zip(unknown_keys, bits):
            assignment[key] = bit
        outcome_by_bits[bits] = str(evaluator(assignment))

    unique_outcomes = tuple(sorted(set(outcome_by_bits.values())))
    is_invariant = len(unique_outcomes) == 1

    sensitive: list[str] = []
    if not is_invariant:
        for idx, key in enumerate(unknown_keys):
            for bits, outcome_false in outcome_by_bits.items():
                if bits[idx] is False:
                    flipped = bits[:idx] + (True,) + bits[idx + 1 :]
                    if outcome_by_bits[flipped] != outcome_false:
                        sensitive.append(key)
                        break

    return OutcomeInvarianceResult(
        is_invariant=is_invariant,
        invariant_outcome=unique_outcomes[0] if is_invariant else None,
        possible_outcomes=unique_outcomes,
        unknown_predicates=tuple(unknown_keys),
        sensitive_predicates=tuple(sensitive),
        assignments_evaluated=len(outcome_by_bits),
        exhaustive=True,
    )
