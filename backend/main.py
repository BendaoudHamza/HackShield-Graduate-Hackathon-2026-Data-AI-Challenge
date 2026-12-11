import asyncio
from datetime import date
from io import BytesIO
import json
import os
from pathlib import Path
import re
import warnings

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
import httpx
from PIL import Image
from pydantic import BaseModel, Field, ValidationError
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from starlette.concurrency import run_in_threadpool

from .providers import PROVIDER_ERRORS, explain_policy, inspect_photo

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
DATA = ROOT / "data"
SYNTHETIC = DATA / "synthetic-dataset"
POLICIES = {item["policy_id"]: item for item in json.loads((SYNTHETIC / "policies.json").read_text())}
SAMPLE = json.loads((DATA / "sample-claim/claim.json").read_text())
POLICIES[SAMPLE["policy"]["policy_id"]] = {
    "effective_from": None, "effective_to": None, "coverage": ["collision_damage"],
    "deductible_eur": SAMPLE["policy"]["deductible_eur"],
}
CLAUSE_FILE = SYNTHETIC / "contracts/auto-policy-synthetic.md"
CLAUSES = {
    clause: f"{title}: {body.strip()}"
    for clause, title, body in re.findall(r"^## Clause (C-\d+) - (.+)\n\s*([^\n]+)", CLAUSE_FILE.read_text(), re.M)
}
MAX_FILE = 5 * 1024 * 1024
MAX_PHOTOS = 3
PHOTO_TYPES = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
app = FastAPI(title="VeriClaim")


class Incident(BaseModel):
    date: date
    type: str = Field(default="unspecified", min_length=1, max_length=80)
    description: str = Field(min_length=1, max_length=2000)


class Claim(BaseModel):
    claim_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    policy_id: str = Field(min_length=1, max_length=80)
    incident: Incident
    estimated_amount_eur: float | None = Field(default=None, ge=0, le=1_000_000_000)


async def read_file(upload, limit):
    content = await upload.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(413, "An uploaded file exceeds its size limit.")
    if not content:
        raise HTTPException(422, "An uploaded file is empty.")
    return content


def parse_claim(content):
    try:
        payload = json.loads(content)
        if isinstance(payload, dict):
            policy, incident = payload.get("policy"), payload.get("incident")
            if isinstance(policy, dict):
                payload.setdefault("policy_id", policy.get("policy_id"))
            if isinstance(incident, dict):
                payload.setdefault("estimated_amount_eur", incident.get("estimated_amount_eur"))
        return Claim.model_validate(payload)
    except (ValueError, UnicodeError) as error:
        location = ".".join(map(str, error.errors()[0]["loc"])) if isinstance(error, ValidationError) else "JSON"
        raise HTTPException(422, f"Invalid claim form: check {location or 'the JSON object'}.") from None


def estimate_amount(content, suffix):
    if suffix == ".pdf" and content.startswith(b"%PDF-"):
        reader = PdfReader(BytesIO(content))
        if reader.is_encrypted or len(reader.pages) > 10:
            return None
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    elif suffix == ".txt":
        text = content.decode("utf-8-sig")
    else:
        return None
    totals = re.findall(
        r"(?:montant total(?: TTC)?|grand total|total(?: TTC)?)\s*[:=]\s*"
        r"(\d+(?:[ \u00a0]\d{3})*(?:[.,]\d{1,2})?)\s*(?:EUR|€)(?![\w.,])", text, re.I
    )
    amounts = {float(value.replace(" ", "").replace("\u00a0", "").replace(",", ".")) for value in totals}
    if len(amounts) == 1:
        amount = amounts.pop()
        if 0 < amount <= 1_000_000_000:
            return amount
    return None


def normalize_photo(content):
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(BytesIO(content)) as image:
            if image.format not in PHOTO_TYPES or image.width * image.height > 16_000_000:
                raise ValueError("Unsupported image")
            image.thumbnail((1280, 1280))
            buffer = BytesIO()
            image.convert("RGB").save(buffer, format="JPEG", quality=85)
            return buffer.getvalue()


def evidence(identifier, kind, reference, statement, **attributes):
    return {
        "evidence_id": f"ev-{identifier}", "source_type": kind, "source_ref": reference,
        "claim": statement, "confidence": 0.7 if kind == "image" else 1.0, "attributes": attributes,
    }


def decide(claim_id, extracted, issues):
    by_id = {item["evidence_id"]: item for item in extracted}
    form = by_id["ev-form"]["attributes"]
    repair = by_id.get("ev-estimate", {}).get("attributes", {}).get("amount_eur")
    policy = by_id.get("ev-policy", {}).get("attributes", {})
    amount = form["estimated_amount_eur"]
    incident = form["type"]
    score, signals = 0.0, []
    if incident == "collision" and repair and amount is not None and abs(amount - repair) > max(500, repair * 0.35):
        score = 0.8
        signals.append(f"Declared amount (€{amount:,.2f}) differs materially from the repair estimate (€{repair:,.2f}).")
    active = policy.get("active")
    if score >= 0.7:
        decision, route, clauses = "undetermined", "fraud_review", ["C-04"]
        if incident == "collision":
            clauses.insert(0, "C-01")
        reason = signals[0]
    elif incident == "mechanical_failure" and policy and active is not None:
        decision, route, clauses = "not_covered", "automatic", ["C-02"]
        reason = "The declared mechanical failure is outside the synthetic collision coverage."
    elif incident != "collision" or active is None:
        decision, route, clauses = "undetermined", "human_review", ["C-03"]
        reason = "The incident type or policy terms need verification."
    elif not active or "collision_damage" not in policy["coverage"]:
        decision, route, clauses = "not_covered", "automatic", ["C-01"]
        reason = "The policy does not provide collision coverage on the incident date."
    elif repair is None or issues or not form["description"].strip():
        decision, route, clauses = "undetermined", "human_review", ["C-03"]
        reason = "Required evidence is missing or could not be verified."
    else:
        decision, route, clauses = "covered", "automatic", ["C-01", "C-05"]
        reason = "The reported collision falls within active policy coverage and has a readable repair estimate."
    eligible = round(max(0, repair - policy["deductible_eur"]), 2) if decision == "covered" else None
    risk = "high" if score else "unknown" if route == "human_review" else "low"
    result = {
        "claim_id": claim_id, "coverage_decision": decision, "route": route, "fraud_risk": risk,
        "required_citations": clauses, "evidence_citations": list(by_id), "explanation": reason,
        "eligible_amount_eur": eligible,
    }
    store = {
        "claim_id": claim_id, "domain": "auto", "evidences": extracted,
        "fraud": {"score": score, "signals": signals},
        "consistency": {
            "status": "inconsistent" if signals else "ambiguous" if issues or route == "human_review" else "consistent",
            "issues": signals + issues,
        },
    }
    return result, store


@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse("/frontend/")


@app.get("/api/health")
def health():
    return {"service": "vericlaim", "gemini_configured": bool(os.getenv("GEMINI_API_KEY")),
            "groq_configured": bool(os.getenv("GROQ_API_KEY"))}


@app.get("/api/claims/example")
def example_claim():
    return json.loads((SYNTHETIC / "claims.json").read_text())[0]


@app.post("/api/claims/analyze")
async def analyze(
    claim_file: UploadFile = File(...),
    estimate: UploadFile | None = File(None),
    photos: list[UploadFile] = File(default_factory=list),
):
    claim = parse_claim(await read_file(claim_file, 128 * 1024))
    if len(photos) > MAX_PHOTOS:
        raise HTTPException(422, f"Upload up to {MAX_PHOTOS} photos.")
    incident = claim.incident
    evidence_items = [evidence("form", "form", "claim.json#/incident",
        f"Declared incident on {incident.date.isoformat()}. {incident.description}",
        type=incident.type, description=incident.description, estimated_amount_eur=claim.estimated_amount_eur)]
    issues = []
    policy = POLICIES.get(claim.policy_id)
    if policy:
        effective_from, effective_to = policy["effective_from"], policy["effective_to"]
        active = effective_from <= incident.date.isoformat() <= effective_to if effective_from and effective_to else None
        evidence_items.append(evidence("policy", "contract", claim.policy_id,
            f"Policy coverage: {', '.join(policy['coverage'])}.",
            active=active, coverage=policy["coverage"], deductible_eur=policy["deductible_eur"]))
        if active is None:
            issues.append("The supplied policy record has no effective dates.")
    else:
        issues.append("Policy ID was not found in the local policy library.")
    if estimate:
        filename = Path(estimate.filename or "estimate").name
        document = await read_file(estimate, MAX_FILE)
        try:
            amount = await run_in_threadpool(estimate_amount, document, Path(filename).suffix.lower())
        except (PdfReadError, UnicodeError, ValueError, OSError, TypeError):
            amount = None
        if amount is None:
            issues.append("The repair estimate contains no unambiguous readable EUR total.")
        else:
            evidence_items.append(evidence("estimate", "pdf", filename, f"Repair estimate total: €{amount:,.2f}.", amount_eur=amount))
    elif incident.type == "collision":
        issues.append("A readable repair estimate is required for an automatic collision decision.")
    images = []
    for index, photo in enumerate(photos, start=1):
        content = await read_file(photo, MAX_FILE)
        try:
            normalized = await run_in_threadpool(normalize_photo, content)
        except (OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
            issues.append(f"Photo {index} is unreadable or unsupported. Use JPEG, PNG or WebP.")
            continue
        images.append((index, Path(photo.filename or f"photo-{index}").name, normalized))

    async with httpx.AsyncClient(timeout=18, trust_env=False) as client:
        photo_tasks = [inspect_photo(client, content, "image/jpeg") for _, _, content in images]
        observations = await asyncio.gather(*photo_tasks, return_exceptions=True)
        for (index, filename, _), observation in zip(images, observations):
            if isinstance(observation, PROVIDER_ERRORS):
                issues.append(f"Photo {index} could not be analyzed by Gemini.")
                continue
            if isinstance(observation, BaseException):
                raise observation
            evidence_items.append(evidence(f"photo-{index}", "image", filename,
                observation.observation, assessment=observation.assessment))
            if observation.assessment != "damage_visible" and incident.type == "collision":
                issues.append(f"Photo {index} did not corroborate the reported collision damage.")
        result, store = decide(claim.claim_id, evidence_items, issues)
        retrieved = {clause: CLAUSES[clause] for clause in result["required_citations"]}
        try:
            note = await explain_policy(client, retrieved, result)
        except PROVIDER_ERRORS:
            note = None
            result["provider_notice"] = "Groq policy explanation unavailable. The rule explanation is shown."
        if note:
            result["policy_note"] = note.model_dump()
    return {"claim": claim.model_dump(mode="json"), "result": result, "evidence_store": store}


app.mount("/frontend", StaticFiles(directory=ROOT / "frontend", html=True), name="frontend")
app.mount("/data/upload-demo", StaticFiles(directory=DATA / "upload-demo"), name="upload-demo")
app.mount("/data/sample-claim", StaticFiles(directory=DATA / "sample-claim"), name="sample-claim")
app.mount("/data/synthetic-dataset", StaticFiles(directory=SYNTHETIC), name="synthetic-dataset")
