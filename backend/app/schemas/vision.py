from enum import Enum
import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StrictInt, field_validator, model_validator


class VisionDamageClass(str, Enum):
    PAINT_SCRATCH = "paint_scratch"
    DENT = "dent"
    TEAR = "tear"
    MISSING_PART = "missing_part"
    BROKEN_LIGHT = "broken_light"
    PUNCTURE = "puncture"
    BROKEN_GLASS = "broken_glass"


VISION_CLASS_NAMES = tuple(item.value for item in VisionDamageClass)


class VisionDetection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    class_id: StrictInt = Field(ge=0, lt=len(VISION_CLASS_NAMES))
    class_name: VisionDamageClass
    confidence: FiniteFloat = Field(ge=0, le=1)
    bbox_xyxy: tuple[FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat]

    @field_validator("confidence", mode="before")
    @classmethod
    def confidence_must_be_numeric(cls, value: object) -> object:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("confidence must be a JSON number")
        return value

    @field_validator("bbox_xyxy", mode="before")
    @classmethod
    def coordinates_must_be_finite_numbers(cls, value: object) -> object:
        if not isinstance(value, (list, tuple)) or len(value) != 4:
            raise ValueError("bbox_xyxy must contain four coordinates")
        if any(isinstance(item, bool) or not isinstance(item, (int, float)) or not math.isfinite(item) for item in value):
            raise ValueError("bbox_xyxy coordinates must be finite numbers")
        return value

    @model_validator(mode="after")
    def detection_must_be_consistent(self) -> "VisionDetection":
        if VISION_CLASS_NAMES[self.class_id] != self.class_name.value:
            raise ValueError("class_name does not match class_id")
        x1, y1, x2, y2 = self.bbox_xyxy
        if x1 < 0 or y1 < 0 or x2 <= x1 or y2 <= y1:
            raise ValueError("bbox_xyxy must have positive area and non-negative origin")
        return self


class VisionPrediction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["success"]
    model_version: str = Field(min_length=1, max_length=64)
    image_width: StrictInt = Field(ge=1)
    image_height: StrictInt = Field(ge=1)
    inference_ms: FiniteFloat = Field(ge=0)
    detections: list[VisionDetection] = Field(max_length=100)

    @field_validator("inference_ms", mode="before")
    @classmethod
    def inference_time_must_be_numeric(cls, value: object) -> object:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("inference_ms must be a JSON number")
        return value

    @model_validator(mode="after")
    def boxes_must_fit_image(self) -> "VisionPrediction":
        for detection in self.detections:
            x1, y1, x2, y2 = detection.bbox_xyxy
            if x2 > self.image_width or y2 > self.image_height:
                raise ValueError("bbox_xyxy exceeds image dimensions")
        return self
