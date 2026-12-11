"""Langfuse traces, one per claim: each pipeline step (the image agent, the document reader, the side reader, the
decision) with what it read and the records it wrote, and the policy search (spec 005, T022) with every question, the
clauses each reader found with their scores, and the condition answers.

Off unless VERICLAIM_LANGFUSE_PUBLIC_KEY, VERICLAIM_LANGFUSE_SECRET_KEY and VERICLAIM_LANGFUSE_HOST are all set, and
the extra `tracing` is installed (uv sync --extra tracing): no claim leaves the machine by default. The trace id is
made from the claim id, so a later step of the same claim lands in the same trace. A failing trace never stops a
decision: it is logged and dropped.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import ExitStack, contextmanager
from typing import Any

from vericlaim.config import Settings, get_settings
from vericlaim.evidence import Evidence

log = logging.getLogger(__name__)
_CLIENTS: dict[tuple[str, str], Any] = {}


def client(settings: Settings) -> Any | None:
    """The Langfuse client of these settings, or None when tracing is off or the extra is not installed."""
    if not (settings.langfuse_public_key and settings.langfuse_secret_key and settings.langfuse_host):
        return None
    key = (settings.langfuse_public_key, settings.langfuse_host)
    if key not in _CLIENTS:
        try:
            from langfuse import Langfuse
        except ImportError:
            log.warning("Langfuse keys are set but the extra 'tracing' is not installed: uv sync --extra tracing")
            return None
        _CLIENTS[key] = Langfuse(public_key=settings.langfuse_public_key, secret_key=settings.langfuse_secret_key,
                                 base_url=settings.langfuse_host)
    return _CLIENTS[key]


def trace_id(claim_id: str) -> str:
    """The trace id of a claim: the same claim id always gives the same trace."""
    from langfuse import Langfuse

    return Langfuse.create_trace_id(seed=claim_id)


def _hit(e: Evidence) -> dict[str, Any]:
    keep = ("clause_id", "title", "kind", "rank", "reader", "score", "scores", "found_by", "in_policy", "conditions",
            "conditions_error", "error_state")
    return {"evidence_id": e.evidence_id} | {k: e.attributes[k] for k in keep if k in e.attributes}


def search_summary(records: Sequence[Evidence]) -> list[dict[str, Any]]:
    """The search of one claim, question by question: its text, the records that fill it, and the clauses found
    (or the `-none` record).
    """
    questions: dict[str, dict[str, Any]] = {}
    for e in records:
        aspect = e.attributes.get("aspect")
        if aspect is None:
            continue
        question = questions.setdefault(aspect, {"aspect": aspect, "query": e.attributes.get("query"),
                                                 "filled_from": e.attributes.get("filled_from"),
                                                 "retrieval": e.attributes.get("retrieval"), "hits": []})
        question["hits"].append(_hit(e))
    return list(questions.values())


def trace_policy_search(claim_id: str, records: Sequence[Evidence], errors: Sequence[str], model: str,
                        seconds: float, settings: Settings | None = None, langfuse: Any | None = None) -> bool:
    """Send the search of one claim to Langfuse: one `policy_rag` observation, one child per question. Returns
    whether a trace was sent.
    """
    langfuse = langfuse or client(settings or get_settings())
    if langfuse is None:
        return False
    try:
        from langfuse import propagate_attributes

        questions = search_summary(records)
        with langfuse.start_as_current_observation(
                trace_context={"trace_id": trace_id(claim_id)}, name="policy_rag", as_type="retriever",
                input={"claim_id": claim_id, "questions": [q["query"] for q in questions]},
                metadata={"model": model, "seconds": seconds}) as root, \
                propagate_attributes(session_id=claim_id, trace_name=f"claim {claim_id}",
                                     metadata={"claim_id": claim_id}):
            for q in questions:
                found = [h for h in q["hits"] if h.get("clause_id")]
                with root.start_as_current_observation(
                        name=f"question {q['aspect']}", as_type="retriever",
                        input={"query": q["query"], "filled_from": q["filled_from"]},
                        output={"clauses": found, "none": not any(h["reader"] != "rule" for h in found)},
                        metadata={"retrieval": q["retrieval"]},
                        level="DEFAULT" if found else "WARNING"):
                    pass
            root.update(output={"records": [e.evidence_id for e in records], "errors": list(errors)},
                        level="ERROR" if errors else "DEFAULT")
        langfuse.flush()
        return True
    except Exception as exc:  # noqa: BLE001 - a trace never stops a decision
        log.warning("Langfuse trace of %s dropped: %s", claim_id, exc)
        return False


class StepTrace:
    """One step of a claim in Langfuse, open while the step runs so its duration is right. With tracing off it holds
    no observation and does nothing.
    """

    def __init__(self, observation: Any | None = None) -> None:
        self.observation = observation

    def finish(self, describe: Callable[[], Mapping[str, Any]]) -> None:
        """Write what the step read and wrote. `describe()` is only called when tracing is on, and gives `input`,
        `output`, `model`, `metadata` and `errors` (any error makes it an ERROR observation). Never raises.
        """
        if self.observation is None:
            return
        try:
            fields = dict(describe())
            errors = list(fields.pop("errors", None) or [])
            fields |= {"level": "ERROR" if errors else "DEFAULT", "status_message": "; ".join(errors) or None}
            self.observation.update(**{k: v for k, v in fields.items() if v is not None})
        except Exception as exc:  # noqa: BLE001 - a trace never stops a step
            log.warning("Langfuse step not written: %s", exc)


@contextmanager
def step(claim_id: str, name: str, as_type: str = "span", *, flush: bool = False, settings: Settings | None = None,
         langfuse: Any | None = None) -> Iterator[StepTrace]:
    """Trace one step of a claim under the claim's trace (and its session, the claim id). Tracing off or a broken
    Langfuse gives a StepTrace that does nothing: the step runs the same, and its own exceptions pass through (the
    step is then an ERROR observation). `flush` sends the claim's trace at once (the last step of a claim).
    """
    langfuse = langfuse or client(settings or get_settings())
    stack = ExitStack()
    observation = None
    if langfuse is not None:
        try:
            from langfuse import propagate_attributes

            observation = stack.enter_context(langfuse.start_as_current_observation(
                trace_context={"trace_id": trace_id(claim_id)}, name=name, as_type=as_type))
            stack.enter_context(propagate_attributes(session_id=claim_id, trace_name=f"claim {claim_id}",
                                                     metadata={"claim_id": claim_id}))
        except Exception as exc:  # noqa: BLE001 - a trace never stops a step
            log.warning("Langfuse trace of %s (%s) not started: %s", claim_id, name, exc)
            _close(stack, langfuse, flush=False)
            observation = None
    trace = StepTrace(observation)
    try:
        yield trace
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        trace.finish(lambda: {"errors": [error]})
        raise
    finally:
        _close(stack, langfuse, flush=flush and observation is not None)


def _close(stack: ExitStack, langfuse: Any | None, flush: bool) -> None:
    """End the step's observation, and send the trace when asked. Never raises."""
    try:
        stack.close()
        if flush:
            langfuse.flush()
    except Exception as exc:  # noqa: BLE001 - a trace never stops a step
        log.warning("Langfuse step not closed: %s", exc)
