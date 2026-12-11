"""Step 1: intake + validation.

    Pydantic schema, dates, required files present
    invalid_input -> HUMAN

A claim is validated against the claims.json schema. A broken claim never raises: it is
stored with status "human_review" and error_state "invalid_input", with each failing field
named. A missing required file is not an input error: it is listed in missing_documents
for the later steps.
"""

from __future__ import annotations

import hashlib
import io
import re
import unicodedata
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

IncidentType = Literal["collision", "theft", "glass", "mechanical_failure"]

# Required documents per incident type (claim must still be accepted if one is missing).
REQUIRED_DOCUMENTS: dict[str, tuple[str, ...]] = {
    "collision": ("damage_photo", "repair_estimate"),
    "mechanical_failure": ("repair_estimate",),
}

# Portal file names that hold a document. A photo sent under one of them is a photo of that document, not of the
# damage: it counts as the document, and the document agent reads it.
DOCUMENT_SLOTS = ("repair_estimate", "constat", "garage_invoice")

# Which policy guarantee covers which incident type. Mechanical failure without a
# collision is excluded from collision_damage (clause C-02), so no guarantee covers it.
COVERAGE_FOR_TYPE: dict[str, str | None] = {
    "collision": "collision_damage",
    "theft": "theft",
    "glass": "glass",
    "mechanical_failure": None,
}


# --------------------------------------------------------------------------- schemas


class Incident(BaseModel):
    """The `incident` part of a claim: the date, the kind of event, what happened, and where (where is optional).
    """
    model_config = ConfigDict(str_strip_whitespace=True)

    date: date
    type: IncidentType
    description: str = Field(min_length=1, max_length=5000)
    location: str | None = Field(default=None, max_length=300)


class ClaimIn(BaseModel):
    """One claim, in the shape of claims.json. Pydantic checks every field: if one is missing or wrong,
    validation fails and says which field.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    claim_id: str = Field(pattern=r"^[A-Z0-9][A-Z0-9-]{2,63}$")
    policy_id: str = Field(min_length=1, max_length=64)
    incident: Incident
    estimated_amount_eur: float = Field(gt=0, le=10_000_000)
    attachments: list[str] = Field(default_factory=list, max_length=20)
    reported_by: str = Field(default="policyholder", max_length=50)


class Policy(BaseModel):
    """One policy of policies.json: when it is active, what it covers, and the deductible."""

    policy_id: str
    product: str | None = None
    effective_from: date
    effective_to: date
    coverage: list[str]
    deductible_eur: float = Field(ge=0)


# The note of a photo whose only problem is its size. It stays quality "low", but the image agent still analyses
# it, and finds it by this note.
TOO_SMALL_NOTE = "The photo is too small. Please retake it closer."


class FileCheck(BaseModel):
    """What step 1 learned about one file: its real type, whether it can be used, a short message for the
    customer, and for an estimate the amount and date read from it.
    """

    detected_type: Literal["photo", "svg", "pdf", "text", "audio", "unsupported"]
    content_type: str | None
    quality: Literal["ok", "low"]
    note: str  # one short sentence for the customer
    doc_kind: Literal["estimate", "invoice", "constat", "other"] | None = None
    amount_eur: float | None = None  # read from an estimate, if found
    document_date: date | None = None
    sha256: str
    size_bytes: int


class ValidationIssue(BaseModel):
    """One problem found in a claim: which field, and what is wrong with it."""
    field: str
    message: str


class IntakeResult(BaseModel):
    """The result of step 1 for one claim: the status, the error_state, the problems found, and the required
    documents that are missing.
    """
    claim: ClaimIn | None
    status: Literal["received", "human_review"]
    error_state: Literal["invalid_input"] | None
    validation_errors: list[ValidationIssue]
    missing_documents: list[str]


# --------------------------------------------------------------------------- file checks


def _fold(value: str) -> str:
    """Put the text in lower case and remove the accents ('Facturé' -> 'facture'), so French words match the
    searches with or without accents.
    """
    norm = unicodedata.normalize("NFKD", value)
    return "".join(c for c in norm if not unicodedata.combining(c)).lower()


def _sniff(data: bytes) -> tuple[str, str | None]:
    """Find the real type of a file from its first bytes (its 'magic number'), not from its name: a photo renamed
    to .pdf is still seen as a photo. Returns (kind, content type), for example ('pdf', 'application/pdf').
    """
    head = data[:64]
    if head.startswith(b"\xff\xd8\xff"):
        return "photo", "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "photo", "image/png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "photo", "image/webp"
    if head[4:8] == b"ftyp" and head[8:12] in {b"heic", b"heix", b"mif1", b"msf1"}:
        return "photo", "image/heic"
    if head[4:8] == b"ftyp" and head[8:12] in {b"M4A ", b"M4B "}:
        return "audio", "audio/mp4"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "audio", "audio/wav"
    if head.startswith(b"OggS"):
        return "audio", "audio/ogg"
    if head.startswith(b"\x1a\x45\xdf\xa3"):  # WebM, what browsers record
        return "audio", "audio/webm"
    if head.startswith(b"ID3") or (len(head) > 1 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0):
        return "audio", "audio/mpeg"
    if b"%PDF-" in data[:1024]:
        return "pdf", "application/pdf"
    # Archives and programs are never claim evidence, even when their bytes look like text.
    if head.startswith((b"PK\x03\x04", b"PK\x05\x06", b"MZ", b"\x7fELF", b"Rar!", b"7z\xbc\xaf", b"\x1f\x8b")):
        return "unsupported", None
    if b"\x00" in data[:8192]:
        return "unsupported", None
    try:
        decoded = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return "unsupported", None
    if decoded.lstrip().startswith("<") and "<svg" in decoded[:4096].lower():
        return "svg", "image/svg+xml"
    return "text", "text/plain"


def parse_amount(raw: str) -> float | None:
    """Turn an amount written in French or English style into a number: '1 850,00' -> 1850.0, '1850.00' ->
    1850.0, '1,850.00' -> 1850.0. Returns None if it is not a number.
    """
    s = re.sub(r"[\s  ]", "", raw).strip(".,")
    if not s:
        return None
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", "") if len(s.rsplit(",", 1)[1]) == 3 else s.replace(",", ".")
    elif s.count(".") == 1 and len(s.rsplit(".", 1)[1]) == 3:
        s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


# A total label, then the amount, then the currency. "total estimatif ttc" and "total ttc" both count as TTC.
_AMOUNT_RE = re.compile(
    r"(?<![a-z-])(montant\s+total\s+ttc|total[a-z\s]{0,25}?\bt\.?t\.?c\b\.?(?:\s+[a-z]+){0,2}?|total\s+due|amount\s+due|"
    r"net\s+a\s+payer|montant\s+total|grand\s+total|total)[\s.]*[:=]?[\s.]*"  # not inside sous-total/subtotal
    r"([0-9][0-9\s.,  ]*)\s*(eur\b|€|mad\b|dh\b|usd\b|\$|gbp\b|£|chf\b)"
)
_CURRENCY = {"eur": "EUR", "€": "EUR", "mad": "MAD", "dh": "MAD", "usd": "USD", "$": "USD", "gbp": "GBP", "£": "GBP",
             "chf": "CHF"}
_DATE_RE = re.compile(
    r"date(?:\s+du\s+devis|\s+de\s+la\s+facture|\s+d\W?expertise|\s+de\s+l\W?expertise|\s+of\s+(?:estimate|invoice))?"
    r"\s*[:=]?\s*(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})"
)


def read_totals(text: str) -> tuple[float | None, str | None, date | None]:
    """Find the total amount, its currency and the document date in the text of an estimate, invoice or expert
    report, with simple rules (no model). The total 'TTC' (tax included) is preferred. A date like 18/11/2026 is
    read as day/month/year. Returns (amount, currency, date); each one is None when not found. Used as a second
    opinion next to the document model.
    """
    folded = _fold(text)
    amount = currency = None
    matches = [m for m in _AMOUNT_RE.finditer(folded) if parse_amount(m.group(2)) is not None]
    ttc = [m for m in matches if "ttc" in re.sub(r"[.\s]", "", m.group(1))]  # 'total t.t.c.' counts too
    best = (ttc or matches)[-1] if matches else None
    if best:
        amount = parse_amount(best.group(2))
        currency = _CURRENCY.get(best.group(3))
    doc_date = None
    found = _DATE_RE.search(folded)
    if found:
        value = found.group(1)
        try:
            if "/" in value:  # French documents are day/month/year
                day, month, year = (int(p) for p in value.split("/"))
                doc_date = date(year, month, day)
            else:
                doc_date = date.fromisoformat(value)
        except ValueError:
            doc_date = None
    return amount, currency, doc_date


def read_estimate(text: str) -> tuple[float | None, date | None]:
    """Find the total amount and the date in the text of a repair estimate or invoice (see read_totals).
    Returns (amount, date); each one is None when not found.
    """
    amount, _currency, doc_date = read_totals(text)
    return amount, doc_date


def guess_doc_kind(file_name: str, text: str | None) -> str:
    """Guess what a document is: 'constat', 'invoice', 'estimate' or 'other'. The file name decides first, since it
    is the slot the customer chose; the text only when the name says nothing. So a line written inside an estimate
    ("ce document est une facture") cannot change what the customer sent.
    """
    for haystack in (_fold(file_name.replace("_", " ").replace("-", " ")), _fold((text or "")[:4000])):
        if re.search(r"constat", haystack):
            return "constat"
        if re.search(r"\bfacture\b|\binvoice\b", haystack):
            return "invoice"
        if re.search(r"\bdevis\b|\bestimate\b|\bquote\b", haystack):
            return "estimate"
    return "other"


def check_file(file_name: str, data: bytes) -> FileCheck:
    """Check one file as soon as it arrives. First find its real type, then check it can be used: a photo opens
    and is not too dark, blank or small; a PDF opens and has no password; a text is not empty. For an estimate
    or invoice, also read the amount and the date. Never raises: a bad file gets quality 'low' and a message
    telling the customer what to do.
    """
    detected, content_type = _sniff(data)
    sha = hashlib.sha256(data).hexdigest()
    base: dict[str, Any] = {"detected_type": detected, "content_type": content_type, "sha256": sha,
                            "size_bytes": len(data)}

    # Archives, programs, unknown binary files: refused.
    if detected == "unsupported":
        return FileCheck(**base, quality="low", note="This file type is not supported.")

    # Photos: open it, then measure its brightness (mean), contrast (stddev) and size.
    if detected == "photo":
        from PIL import Image, ImageStat, UnidentifiedImageError

        try:
            with Image.open(io.BytesIO(data)) as img:
                grey = img.convert("L")
                grey.thumbnail((256, 256))
                stat = ImageStat.Stat(grey)
                mean, stddev = stat.mean[0], stat.stddev[0]
                short_side = min(img.size)
        except (UnidentifiedImageError, OSError, ValueError):
            return FileCheck(**base, quality="low", note="We could not open this photo. Please retake it.")
        # Darkness first: a dark photo also has little contrast, and "too dark" is the useful advice.
        if mean < 45:
            return FileCheck(**base, quality="low", note="Too dark to read. Please retake in better light.")
        if stddev < 3:
            return FileCheck(**base, quality="low", note="The photo looks blank. Please retake it.")
        if short_side < 640:
            return FileCheck(**base, quality="low", note=TOO_SMALL_NOTE)
        if file_name.startswith(DOCUMENT_SLOTS):
            return FileCheck(**base, quality="ok", note="Photo of the document received. We will read it for you.",
                             doc_kind=guess_doc_kind(file_name, None))
        return FileCheck(**base, quality="ok", note="Looks good")

    # Drawings (the sample claim photos are SVG) and voice recordings are kept as they are.
    if detected == "svg":
        return FileCheck(**base, quality="ok", note="Looks good")

    if detected == "audio":
        return FileCheck(**base, quality="ok", note="Voice statement received")

    # Documents: get their text (from the PDF, or the text file itself).
    text = ""
    if detected == "pdf":
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError

        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                return FileCheck(**base, quality="low", note="This PDF is password protected.")
            from vericlaim.documents import pdf_page_texts  # the visible text only (documents imports intake)

            text = "\n".join(pdf_page_texts(data)[:5])
        except (PdfReadError, OSError, ValueError, KeyError):
            return FileCheck(**base, quality="low", note="We could not open this PDF.")
    else:
        text = data.decode("utf-8-sig", errors="replace")
        if not text.strip():
            return FileCheck(**base, quality="low", note="This document is empty.")

    # Then find what the document is, and for an estimate or invoice read its amount and date.
    kind = guess_doc_kind(file_name, text)
    amount, currency, doc_date = read_totals(text) if kind in ("estimate", "invoice") else (None, None, None)
    if amount is not None:
        dated = f" · dated {doc_date.day} {doc_date.strftime('%b %Y')}" if doc_date else ""
        note = f"Read: {amount:,.0f} {currency or 'EUR'}" + dated
    elif detected == "pdf" and len(text.strip()) < 50:
        note = "Scanned document received. We will read it for you."
    else:
        note = "Document received"
    return FileCheck(**base, quality="ok", note=note, doc_kind=kind, amount_eur=amount, document_date=doc_date)


# --------------------------------------------------------------------------- claim validation


def validate_claim(
    raw: dict[str, Any],
    policies: dict[str, Policy],
    files: dict[str, FileCheck],
    today: date,
) -> IntakeResult:
    """Step 1 for one claim. (1) Check the fields with the Pydantic schema. (2) Check the policy exists, the date
    is not in the future and no file has an unsupported type. (3) List the required documents that are missing
    (damage photo, repair estimate). Any problem in (1) or (2) gives status 'human_review' and error_state
    'invalid_input'. Missing documents are not an error: the claim goes on and a later step decides. `files`
    maps each attachment path to its check; a path that is not in `files` was not found.
    """
    # (1) Pydantic schema: every field that fails becomes one issue.
    errors: list[ValidationIssue] = []
    claim: ClaimIn | None = None
    try:
        claim = ClaimIn.model_validate(raw)
    except ValidationError as exc:
        for err in exc.errors(include_url=False):
            errors.append(ValidationIssue(field=".".join(str(p) for p in err["loc"]) or "claim",
                                          message=err["msg"]))

    # (2) Checks that need more than the claim itself: the policies, today's date, the files.
    if claim is not None:
        if claim.policy_id not in policies:
            errors.append(ValidationIssue(field="policy_id", message=f"Policy {claim.policy_id} does not exist."))
        if claim.incident.date > today:
            errors.append(ValidationIssue(field="incident.date",
                                          message=f"The incident date {claim.incident.date} is in the future."))
        for path in claim.attachments:
            check = files.get(path)
            if check is not None and check.detected_type == "unsupported":
                errors.append(ValidationIssue(field="attachments", message=f"{path}: file type not supported."))

    # (3) Required documents, counting only the files that are usable (quality "ok").
    missing: list[str] = []
    if claim is not None:
        usable = [files[p] for p in claim.attachments if p in files and files[p].quality == "ok"]
        present = {
            "damage_photo": any(f.detected_type in ("photo", "svg") and f.doc_kind is None for f in usable),
            "repair_estimate": any(f.doc_kind == "estimate" for f in usable),
        }
        missing = [doc for doc in REQUIRED_DOCUMENTS.get(claim.incident.type, ()) if not present[doc]]

    invalid = bool(errors)
    return IntakeResult(
        claim=claim,
        status="human_review" if invalid else "received",
        error_state="invalid_input" if invalid else None,
        validation_errors=errors,
        missing_documents=missing,
    )
