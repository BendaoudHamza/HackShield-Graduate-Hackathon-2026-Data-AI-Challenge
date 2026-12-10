# VeriClaim container (Azure Container Apps): FastAPI + the committed web/dist + YOLO11s on CPU (+ optional voice).
# Built from a clean staging folder made by deploy/azure/deploy.ps1 (never from the whole repo).
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    HF_HOME=/app/.cache/huggingface

# libgl1 / libglib2.0-0: needed by OpenCV (pulled in by ultralytics)
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# CPU-only torch first (no CUDA wheels); requirements.txt pins torch==2.11.0, which 2.11.0+cpu satisfies.
COPY requirements.txt requirements-voice.txt ./
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch==2.11.0 torchvision==0.26.0 \
 && pip install -r requirements.txt

# Voice (faster-whisper small, CPU int8). WITH_VOICE=0 builds a smaller image without it.
ARG WITH_VOICE=1
RUN if [ "$WITH_VOICE" = "1" ]; then \
      pip install -r requirements-voice.txt \
      && python -c "from faster_whisper import WhisperModel; WhisperModel('small', device='cpu', compute_type='int8')"; \
    fi

COPY . .

# The container filesystem is not persistent: runtime/ (submissions, audit log) is lost on restart.
RUN mkdir -p runtime && useradd -u 1000 -m app && chown -R app:app /app
USER app

ENV VERICLAIM_LLM=off VERICLAIM_DEVICE=cpu VERICLAIM_WHISPER_DEVICE=cpu VERICLAIM_WHISPER_MODEL=small
# Port 8080 (or $PORT). serve_app.py builds the app with the YOLO model warmed up.
CMD ["sh", "-c", "exec python -m uvicorn serve_app:app --host 0.0.0.0 --port ${PORT:-8080} --workers 1"]
