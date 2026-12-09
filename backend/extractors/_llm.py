"""One structured call to the shared Gemini provider, with classified failures.

Every model-backed agent goes through `call_structured` so that:
- the key and model come from claimshield.provider (backend only);
- a missing key, timeout or quota error becomes ModelUnavailable;
- an answer that breaks the Pydantic schema becomes ModelOutputInvalid.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)

WorkflowFactory = Callable[[type[BaseModel]], Any]
ModelName = Callable[[], str]


class ModelUnavailable(Exception):
    """The model is not configured or not reachable."""


class ModelOutputInvalid(Exception):
    """The model answered, but the answer breaks the expected schema."""


async def call_structured(schema: type[T], content: list[dict], factory: WorkflowFactory | None,
                          model_name: ModelName | None) -> tuple[T, str]:
    """Send one human message and return (validated answer, model name)."""
    from langchain_core.messages import HumanMessage

    try:
        if factory is None:
            from claimshield.provider import structured_workflow, verified_model
            workflow, name = structured_workflow(schema), verified_model()
        else:
            workflow = factory(schema)
            name = model_name() if model_name else "test-model"
    except (RuntimeError, KeyError) as exc:  # missing key or no usable model
        raise ModelUnavailable(str(exc)) from exc

    try:
        answer = await workflow.ainvoke([HumanMessage(content=content)])
    except (ValidationError, ValueError) as exc:
        raise ModelOutputInvalid(str(exc)) from exc
    except Exception as exc:  # network, quota, timeout
        raise ModelUnavailable(type(exc).__name__) from exc

    if isinstance(answer, dict):
        try:
            answer = schema.model_validate(answer)
        except ValidationError as exc:
            raise ModelOutputInvalid(str(exc)) from exc
    if not isinstance(answer, schema):
        raise ModelOutputInvalid("unexpected model answer")
    return answer, name
