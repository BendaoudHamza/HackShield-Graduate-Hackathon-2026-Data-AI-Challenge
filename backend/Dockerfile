FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY claimshield ./claimshield
COPY extractors ./extractors
COPY alembic.ini .
COPY migrations ./migrations
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn claimshield.api:app --no-access-log --host 0.0.0.0 --port 8000"]
