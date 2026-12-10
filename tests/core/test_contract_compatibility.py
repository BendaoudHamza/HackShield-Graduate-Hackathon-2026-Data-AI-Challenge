from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from backend.evidence.attributes import DocumentAttributes, VisionAttributes
from backend.evidence.models import AgentEvent, AgentEventType, PipelineErrorCode


def test_official_business_attributes_are_preserved() -> None:
    document = DocumentAttributes(document_type="repair_estimate", amount_eur=1850, currency="EUR")
    vision = VisionAttributes(zone="left_front_door", severity="moderate")
    assert document.model_dump(mode="json")["amount_eur"] == 1850
    assert vision.model_dump(mode="json")["severity"] == "moderate"


def test_invalid_normalized_bbox_is_rejected() -> None:
    with pytest.raises(ValidationError):
        VisionAttributes(zone="front_bumper", severity="minor", bbox_normalized=(0, 0, 1.2, 1))


def test_failed_agent_event_requires_error_code() -> None:
    with pytest.raises(ValidationError):
        AgentEvent(event_id="evt-test-failed", run_id="run-test", claim_id="CLM-1", agent_name="vision", event_type=AgentEventType.FAILED, timestamp=datetime.now(timezone.utc))
    event = AgentEvent(event_id="evt-test-failed", run_id="run-test", claim_id="CLM-1", agent_name="vision", event_type=AgentEventType.FAILED, error_code=PipelineErrorCode.LOW_QUALITY)
    assert event.error_code is PipelineErrorCode.LOW_QUALITY


def test_unknown_vision_zone_is_indeterminate_not_invalid() -> None:
    vision = VisionAttributes(zone="unknown", severity="unknown")
    assert vision.zone == "unknown"
