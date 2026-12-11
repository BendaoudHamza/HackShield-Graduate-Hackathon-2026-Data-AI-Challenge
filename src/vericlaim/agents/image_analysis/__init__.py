from vericlaim.agents.image_analysis.agent import ImageAnalysisAgent
from vericlaim.agents.image_analysis.interfaces import ImageAnalysisBackend
from vericlaim.agents.image_analysis.models import (
    BoundingBox,
    ImageAnalysisConfig,
    ImageAnalysisOutput,
    ImageAnalysisStatus,
)
from vericlaim.agents.image_analysis.pretrained_backend import (
    DEFAULT_LOCAL_WEIGHTS_PATH,
    DEFAULT_MODEL_REPO_ID,
    DEFAULT_MODEL_REVISION,
    DEFAULT_WEIGHT_FILENAME,
    DEFAULT_WEIGHT_SHA256,
    DEFAULT_WEIGHTS_ENV_VAR,
    LICENSING_NOTICE,
    SUPPORTED_RASTER_EXTENSIONS,
    TARGET_DAMAGE_CLASSES,
    CompositeImageAnalysisBackend,
    PretrainedCarDamageBackend,
    PretrainedCarDamageConfig,
    build_default_multimodal_image_agent,
    clear_pretrained_model_cache,
    resolve_model_weights_path,
)
from vericlaim.agents.image_analysis.svg_backend import SVGFixtureImageBackend

__all__ = [
    "BoundingBox",
    "CompositeImageAnalysisBackend",
    "DEFAULT_LOCAL_WEIGHTS_PATH",
    "DEFAULT_MODEL_REPO_ID",
    "DEFAULT_MODEL_REVISION",
    "DEFAULT_WEIGHTS_ENV_VAR",
    "DEFAULT_WEIGHT_FILENAME",
    "DEFAULT_WEIGHT_SHA256",
    "ImageAnalysisAgent",
    "ImageAnalysisBackend",
    "ImageAnalysisConfig",
    "ImageAnalysisOutput",
    "ImageAnalysisStatus",
    "LICENSING_NOTICE",
    "PretrainedCarDamageBackend",
    "PretrainedCarDamageConfig",
    "SUPPORTED_RASTER_EXTENSIONS",
    "SVGFixtureImageBackend",
    "TARGET_DAMAGE_CLASSES",
    "build_default_multimodal_image_agent",
    "clear_pretrained_model_cache",
    "resolve_model_weights_path",
]
