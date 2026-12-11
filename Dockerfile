# VeriClaim local demo container
# Build: docker build -t vericlaim .
# Run:   docker run --rm -p 8501:8501 vericlaim
# API:   docker run --rm -p 8000:8000 vericlaim vericlaim serve --host 0.0.0.0 --port 8000
# Optional vision stack: --build-arg EXTRAS=ocr,audio,demo,vision

FROM python:3.12-slim

ARG EXTRAS="ocr,audio,demo"
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    VAR_DIR=/app/var \
    STREAMLIT_SERVER_HEADLESS=true \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ffmpeg \
        libgl1 \
        libglib2.0-0 \
        libgomp1 \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --uid 1000 appuser
WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --upgrade pip \
    && pip install -e ".[${EXTRAS}]"

COPY demo ./demo
COPY data ./data
COPY results ./results
COPY contracts ./contracts
COPY docs ./docs

RUN mkdir -p /app/var && chown -R appuser:appuser /app
USER appuser

EXPOSE 8501 8000
CMD ["streamlit", "run", "demo/app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
