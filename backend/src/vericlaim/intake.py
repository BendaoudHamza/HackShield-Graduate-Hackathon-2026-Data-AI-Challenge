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
    amount_eur: float | None = None  # the total read from an estimate, in `currency` (the name is historical)
    currency: str | None = None  # EUR, MAD... of that total; the portal only fills its euro field from EUR
    document_date: date | None = None
    issuer: str | None = None  # who wrote the estimate or invoice, if found
    missing_fields: list[str] = []  # key fields of an estimate or invoice not found: total, date, issuer
    code: str | None = None  # what the check found, stable for the portal's translations (no_car, doc_no_total...)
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


def _sniff(data: bytes) -> tuple[str, str | None]:  # noqa: C901 - one test per file signature, read in order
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


_KINDS = (("constat", r"constat"), ("invoice", r"facture|invoice"),
          ("estimate", r"devis|estimate|quote|rapport d.?expertise|expert report"))


def _kind_in(haystack: str) -> str | None:
    for kind, pattern in _KINDS:
        if re.search(rf"\b(?:{pattern})\b", haystack):
            return kind
    return None


def guess_doc_kind(file_name: str, text: str | None) -> str:
    """What a document is: 'constat', 'invoice', 'estimate' or 'other', from its content first.

    1. Its heading: the first line (of the first 15) that starts with a kind word ('DEVIS n° 12', 'Facture').
       A sentence that only mentions a word ("ce document est une facture") is not a heading.
    2. Otherwise the kind word found most often in the text; on a tie, the one the file name (its slot) gives.
    3. When the text says nothing (a photo, an empty scan): the file name, i.e. the slot it was sent in.
    """
    lines = [_fold(line).strip() for line in (text or "").splitlines() if line.strip()][:15]
    for line in lines:
        for kind, pattern in _KINDS:
            if re.match(rf"(?:\W*)(?:{pattern})\b", line):
                return kind
    folded = _fold((text or "")[:4000])
    counts = {kind: len(re.findall(rf"\b(?:{pattern})\b", folded)) for kind, pattern in _KINDS}
    named = _kind_in(_fold(file_name.replace("_", " ").replace("-", " ")))
    top = max(counts.values())
    if top:
        tied = [kind for kind, n in counts.items() if n == top]
        return named if named in tied else tied[0]  # a tie (an injected "this is an invoice") keeps the slot
    return named or "other"


_COMPANY = re.compile(r"\b(garage|carrosserie|sarl|sas|sasu|eurl|ltd|gmbh|inc|cabinet|expert|auto|motors?|"
                      r"atelier|assurances?|insurance)\b")
_NOT_ISSUER = re.compile(r"^(?:\W*)(devis|facture|invoice|estimate|quote|date|total|client|ref|n°|page)\b")


def read_issuer(text: str) -> str | None:
    """Who wrote the document: the first line of the top of the page that names a company (garage, SARL...).
    None when no such line is found.
    """
    for raw in [line.strip() for line in text.splitlines() if line.strip()][:12]:
        folded = _fold(raw)
        if _COMPANY.search(folded) and not _NOT_ISSUER.match(folded) and len(raw) <= 80:
            return re.split(r"\s+[-–|]\s+(?:devis|facture|invoice|estimate)\b", raw, flags=re.I)[0].strip(" -–|:")
    return None


PHOTO_SLOTS = ("damage_closeup", "whole_car", "number_plate")
SLOT_KIND = {"repair_estimate": "estimate", "garage_invoice": "invoice", "constat": "constat"}
KIND_NAME = {"estimate": "a repair estimate", "invoice": "an invoice", "constat": "an accident report"}


def slot_from_name(file_name: str) -> str | None:
    """The portal slot in a stored file name (damage_closeup.jpg -> damage_closeup)."""
    return next((s for s in (*PHOTO_SLOTS, *DOCUMENT_SLOTS) if file_name.startswith(s)), None)


def _looks_like_paper(img: Any) -> bool:
    """A photo of a paper document is mostly light and colourless; a photo of a car or a street is not."""
    small = img.convert("HSV").resize((128, 128))
    import numpy as np

    hsv = np.asarray(small, dtype=np.float32)
    light = (hsv[..., 2] > 150).mean()
    saturation = hsv[..., 1].mean()
    return bool(light >= 0.35 and saturation < 70)


def _check_photo_content(slot: str | None, img: Any, base: dict[str, Any]) -> FileCheck | None:
    """What is in the photo, for its slot (photo_content.py). None when there is nothing to say."""
    from vericlaim.config import get_settings

    if not slot or not get_settings().check_photo_content:
        return None
    from vericlaim.photo_content import NOTES, inspect

    rgb = img.convert("RGB")
    if slot in PHOTO_SLOTS:
        ok, code = inspect(slot, rgb)
        if code:
            return FileCheck(**base, quality="ok" if ok else "low", note=NOTES[code], code=code)
        return None
    # A photo sent as a document: it must look like a document, not like a car.
    car, _ = inspect("whole_car", rgb)
    if car or not _looks_like_paper(rgb):
        return FileCheck(**base, quality="low", code="doc_not_document",
                         note="This doesn't look like a document. Take a photo of the paper, flat and well lit.")
    return None


def _document_result(base: dict[str, Any], slot: str | None, kind: str, text: str) -> FileCheck:
    """The result for a document with text: its kind must fit the slot, and an estimate or invoice must give at
    least its total (the date and the issuer are asked for, but not required).
    """
    expected = SLOT_KIND.get(slot or "")
    if expected and kind != expected and not (expected == "estimate" and kind == "invoice"):
        return FileCheck(**base, quality="low", doc_kind=kind, code="doc_wrong_kind",  # type: ignore[arg-type]
                         note=f"This doesn't look like {KIND_NAME[expected]}. Check you chose the right file.")
    if kind not in ("estimate", "invoice"):
        return FileCheck(**base, quality="ok", note="Document received", doc_kind=kind, code="doc_received")  # type: ignore[arg-type]
    amount, currency, doc_date = read_totals(text)
    issuer = read_issuer(text)
    missing = [name for name, value in (("total", amount), ("date", doc_date), ("issuer", issuer)) if value is None]
    found = dict(doc_kind=kind, amount_eur=amount, currency=(currency or "EUR") if amount is not None else None,
                 document_date=doc_date, issuer=issuer, missing_fields=missing)
    if amount is None and expected and _kind_in(_fold(text[:4000])) is None:
        # Neither a total nor a single word saying what it is: most likely the wrong file.
        return FileCheck(**base, quality="low", code="doc_wrong_kind", **found,  # type: ignore[arg-type]
                         note=f"This doesn't look like {KIND_NAME[expected]}. Check you chose the right file.")
    if amount is None:
        return FileCheck(**base, quality="low", code="doc_no_total", **found,  # type: ignore[arg-type]
                         note="We can't find a total in this document. Send the full estimate, or type the amount.")
    dated = f" · dated {doc_date.day} {doc_date.strftime('%b %Y')}" if doc_date else ""
    note = f"Read: {amount:,.0f} {currency or 'EUR'}" + dated
    if missing:
        note += f" · no {', no '.join(missing)} found"
    return FileCheck(**base, quality="ok", note=note, code="doc_fields_missing" if missing else "doc_read", **found)  # type: ignore[arg-type]


def check_file(file_name: str, data: bytes, slot: str | None = None) -> FileCheck:  # noqa: C901 - one check per kind
    """Check one file as soon as it arrives. First find its real type, then check it can be used: a photo opens
    and is not too dark, blank or small, and shows what its slot asks for (a car, damage, a plate); a PDF opens
    and has no password; a text is not empty. A document's kind is read from its content and must fit its slot;
    an estimate or invoice must give its total. Never raises: a bad file gets quality 'low' and a message telling
    the customer what to do. `slot` is the portal slot; by default it is read from the file name.
    """
    slot = slot or slot_from_name(file_name)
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
                img.load()
                photo = img.copy()
        except (UnidentifiedImageError, OSError, ValueError):
            return FileCheck(**base, quality="low", note="We could not open this photo. Please retake it.",
                             code="photo_unreadable")
        grey = photo.convert("L")
        grey.thumbnail((256, 256))
        stat = ImageStat.Stat(grey)
        mean, stddev = stat.mean[0], stat.stddev[0]
        # Darkness first: a dark photo also has little contrast, and "too dark" is the useful advice.
        if mean < 45:
            return FileCheck(**base, quality="low", note="Too dark to read. Please retake in better light.",
                             code="too_dark")
        if stddev < 3:
            return FileCheck(**base, quality="low", note="The photo looks blank. Please retake it.", code="blank")
        if min(photo.size) < 640:
            return FileCheck(**base, quality="low", note=TOO_SMALL_NOTE, code="too_small")
        content = _check_photo_content(slot, photo, base)
        if slot in DOCUMENT_SLOTS:
            if content is not None:
                return content.model_copy(update={"doc_kind": guess_doc_kind(file_name, None)})
            return FileCheck(**base, quality="ok", code="doc_photo_unread", doc_kind=guess_doc_kind(file_name, None),
                             note="Photo of the document received. It is read after you send it: type the amount.")
        return content or FileCheck(**base, quality="ok", note="Looks good", code="looks_good")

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

    # A scan has (almost) no text: it is read by the document model after sending, so nothing can be said yet.
    if detected == "pdf" and len(text.strip()) < 50 and read_totals(text)[0] is None:
        return FileCheck(**base, quality="ok", code="doc_scanned_unread", doc_kind=guess_doc_kind(file_name, None),  # type: ignore[arg-type]
                         note="Scanned document received. It is read after you send it: type the amount.")
    # Then find what the document is from its text, and for an estimate or invoice read its total, date, issuer.
    return _document_result(base, slot, guess_doc_kind(file_name, text), text)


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
