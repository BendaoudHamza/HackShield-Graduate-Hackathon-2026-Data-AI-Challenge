import json
from decimal import Decimal
from pathlib import Path
from time import perf_counter

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from .claim_decision import build_store, decide
from .claim_validation import Claim
from .estimate_parser import extract
from .llm import recover
from .policy_rag import select_excerpt
from .policy_repository import DATA, ROOT, SYNTHETIC

app = FastAPI(title="VeriClaim CW9")


@app.get("/api/v1/health")
def health():
    return {"service": "vericlaim-cw9"}


@app.get("/api/v1/samples")
def samples():
    return json.loads((SYNTHETIC / "claims.json").read_text())


@app.get("/api/v1/samples/estimates/{kind}")
def sample_estimate(kind: str):
    if kind == "standard":
        path = DATA / "sample-claim/repair-estimate.txt"
    elif kind == "windshield":
        path = ROOT / "demo/windshield-estimate.txt"
    else:
        raise HTTPException(404, "Sample estimate not found.")
    from fastapi.responses import FileResponse
    return FileResponse(path, filename=path.name, media_type="text/plain")


@app.post("/api/v1/claims/analyze")
async def analyze(claim: str = Form(...), files: list[UploadFile] = File(default_factory=list)):
    started = perf_counter()
    if len(files) > 1:
        raise HTTPException(422, "Upload no more than one repair estimate.")
    try:
        parsed = Claim.model_validate(json.loads(claim, parse_float=Decimal))
    except (ValueError, ValidationError) as error:
        if isinstance(error, ValidationError):
            details = "; ".join(f"{'.'.join(map(str, item['loc']))}: {item['msg']}" for item in error.errors())
        else:
            details = "The claim field must contain valid JSON."
        raise HTTPException(422, details) from None
    estimate = None
    if files:
        filename = Path((files[0].filename or "").replace("\\", "/")).name
        if Path(filename).suffix.lower() not in {".txt", ".pdf"}:
            raise HTTPException(415, "Upload a TXT or text-based PDF estimate.")
        content = await files[0].read(5 * 1024 * 1024 + 1)
        if len(content) > 5 * 1024 * 1024:
            raise HTTPException(413, "The estimate exceeds 5 MB.")
        estimate = await run_in_threadpool(extract, content, filename)
        await run_in_threadpool(recover, estimate)
    result = decide(build_store(parsed, estimate))
    generated = await run_in_threadpool(select_excerpt, result)
    if generated:
        result["generated_explanation"] = generated
    result["processing_time_ms"] = round((perf_counter() - started) * 1000, 2)
    return result
