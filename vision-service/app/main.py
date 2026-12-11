import logging
from contextlib import asynccontextmanager
import time

from fastapi import FastAPI

from app.api.health import router as health_router
from app.api.predict import router as predict_router
from app.core.config import get_settings
from app.inference.engine import ModelLoadError, load_inference_engine

@asynccontextmanager
async def lifespan(application: FastAPI):
    settings = get_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    application.state.inference_engine = None
    application.state.model_error_code = None
    application.state.model_load_ms = None
    model_started = time.perf_counter()
    try:
        application.state.inference_engine = load_inference_engine(settings)
        application.state.model_load_ms = (time.perf_counter() - model_started) * 1000
        logging.getLogger(__name__).info("Vision model loaded on CPU; model_load_ms=%.3f", application.state.model_load_ms)
    except ModelLoadError as exc:
        application.state.model_error_code = exc.code
        logging.getLogger(__name__).error("Vision model startup failed; code=%s", exc.code)
    yield


app = FastAPI(
    title="VeriClaim Vision Service",
    version="0.1.0",
    description="CPU vehicle damage detection using the pinned VeriClaim V6 model.",
    lifespan=lifespan,
)
app.include_router(health_router)
app.include_router(predict_router)
