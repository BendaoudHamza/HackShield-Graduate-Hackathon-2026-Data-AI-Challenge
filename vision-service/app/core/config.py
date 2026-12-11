from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    model_path: str = "/app/models/best.pt"
    image_size: int = Field(default=640, ge=320, le=1280)
    confidence_threshold: float = Field(default=0.2, ge=0, le=1, allow_inf_nan=False)
    nms_iou_threshold: float = Field(default=0.5, gt=0, le=1, allow_inf_nan=False)
    max_detections: int = Field(default=100, ge=1, le=100)
    max_upload_bytes: int = Field(default=12 * 1024 * 1024, ge=1024, le=32 * 1024 * 1024)
    max_image_pixels: int = Field(default=16_000_000, ge=1, le=40_000_000)
    max_concurrent_inferences: int = Field(default=1, ge=1, le=4)
    cpu_threads: int = Field(default=4, ge=1, le=16)
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
