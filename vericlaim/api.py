"""HTTP entry point for the VeriClaim prototype.

Placeholder ingestion endpoint: it validates the upload and stores the files under UPLOAD_DIR.
The decision pipeline is not wired here yet.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

UPLOAD_DIR = Path(os.environ.get("UPLOAD_DIR", "uploads"))
CLAIM_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
CORS_ORIGINS = os.environ.get("CORS_ORIGINS", "http://localhost:3000").split(",")

app = FastAPI(title="VeriClaim API")
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])


def _safe_name(name: str | None, fallback: str) -> str:
    return Path(name or fallback).name or fallback


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/claims", status_code=201)
async def submit_claim(
    claim_id: str = Form(...),
    claim_form: UploadFile = File(...),
    images: list[UploadFile] = File(default=[]),
    documents: list[UploadFile] = File(default=[]),
) -> dict[str, str]:
    if not CLAIM_ID_RE.match(claim_id):
        raise HTTPException(status_code=422, detail="Invalid claim_id")

    target = UPLOAD_DIR / claim_id
    target.mkdir(parents=True, exist_ok=True)

    saved = 0
    for subdir, files in (("form", [claim_form]), ("images", images), ("documents", documents)):
        (target / subdir).mkdir(exist_ok=True)
        for i, upload in enumerate(files):
            data = await upload.read()
            (target / subdir / _safe_name(upload.filename, f"file-{i}")).write_bytes(data)
            saved += 1

    return {"claim_id": claim_id, "status": "received", "message": f"Stored {saved} file(s)."}
