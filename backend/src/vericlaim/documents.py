"""Step 2 for documents: read each document of a claim with NuExtract3 and store its fields in Postgres.

    attachment_files (Postgres) -> page images or text -> NuExtract3 (Ollama) -> checks -> document_extractions

The model only reads. Every answer is checked before it is stored:
  - each field must have the right type (Pydantic), a wrong value becomes null with a note;
  - placeholders such as "MASQUÉE / NON FOURNIE" are not kept as a number plate;
  - excl. tax + VAT must give incl. tax, and the line items must add up to the total;
  - a second reader made of simple rules (no model) reads the total, currency and date from the text, and the
    two answers are compared.
A document that cannot be read is stored with status "extraction_failed" and the reason: it never stops a claim.

Run on the claims in Postgres:  uv run vericlaim-extract [--claim CLM-SYN-001] [--force]
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import io
import json
import re
import threading
import time
import unicodedata
from datetime import date
from typing import Any, Literal, Protocol

import httpx
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from vericlaim.config import Settings, get_settings
from vericlaim.db import AttachmentFileRow, ClaimRow, DocumentExtractionRow
from vericlaim.evidence import Evidence as EvidenceRecord
from vericlaim.intake import DOCUMENT_SLOTS, read_totals

DocumentType = Literal["repair_estimate", "invoice", "expert_report", "constat", "other"]

# What we ask the model to fill. NuExtract3 types: "string", "verbatim-string" (copied exactly as written),
# "number", "date", "currency", a list of choices (one of them), and [...] for a list.
TEMPLATE: dict[str, Any] = {
    "title": "verbatim-string",  # copied exactly: the document type is decided from it (see type_from_title)
    "document_type": ["repair_estimate", "invoice", "expert_report", "constat", "other"],
    "document_date": "date",
    "incident_date": "date",
    "reference": "verbatim-string",
    "issuer": "string",
    "location": "string",
    "vehicle": {"make_model": "string", "plate": "verbatim-string"},
    "third_party": {"plate": "verbatim-string", "insurer": "string"},
    "damage_zone": "string",
    "damaged_parts": ["verbatim-string"],  # copied exactly, then checked against the document's words
    "line_items": [{"label": "string", "amount_excl_tax": "number"}],
    "total_excl_tax": "number",
    "vat": "verbatim-string",  # copied as written: a number field made the model compute a VAT that is not there
    "total_incl_tax": "number",
    "currency": "currency",
}

INSTRUCTIONS = (
    "This is a car insurance document. title is the main heading at the top, copied exactly. document_type: "
    "'invoice' when it is a bill for work already done (Invoice, Facture), 'repair_estimate' when it is a quote "
    "before the work (Devis, Estimate, Quote), "
    "'expert_report' for an expert's assessment (Rapport d'expertise), 'constat' for an accident report "
    "(Constat amiable). Amounts are numbers without thousands separators; total_incl_tax is the final total with "
    "taxes (TTC). damaged_parts lists the damaged car parts only: never labour, paint or supplies. "
    "vat is the whole VAT line copied with its amount, e.g. 'TVA 20 % : 447,47 EUR'. "
    "Copy only values that are written in the document: never compute a value (for example do not "
    "compute the VAT from two totals) and return null for anything that is not written."
)

# Words that mean "no plate given" in French or English.
_NO_VALUE = re.compile(r"masqu|non\s*fourni|not\s*provided|n/?a\b|inconnu|unknown|none|aucun|^[-\s.]*$", re.I)

# The portal slot a customer put the file in, and the document types the model may find for it. An expert report
# also contains the repair estimate, so it is accepted in the estimate slot.
DECLARED_TYPE = {"repair_estimate": "repair_estimate", "garage_invoice": "invoice", "constat": "constat"}
ACCEPTED_TYPES = {"repair_estimate": {"repair_estimate", "expert_report"}, "invoice": {"invoice"},
                  "constat": {"constat"}}


# --------------------------------------------------------------------------- what is stored


class LineItem(BaseModel):
    """One line of an estimate or invoice: what is done, and its price without tax."""

    label: str
    amount_excl_tax: float | None = None


class DocumentFields(BaseModel):
    """The fields read from one document, after cleaning. Every field can be null: null means 'not written in the
    document' (or not readable), never a guess.
    """

    title: str | None = None
    document_type: DocumentType | None = None
    document_date: date | None = None
    incident_date: date | None = None
    reference: str | None = None
    issuer: str | None = None
    location: str | None = None
    vehicle_make_model: str | None = None
    vehicle_plate: str | None = None
    third_party_plate: str | None = None
    third_party_insurer: str | None = None
    damage_zone: str | None = None
    damaged_parts: list[str] = Field(default_factory=list)
    line_items: list[LineItem] = Field(default_factory=list)
    total_excl_tax: float | None = Field(default=None, ge=0)
    vat: float | None = Field(default=None, ge=0)
    total_incl_tax: float | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")


class Check(BaseModel):
    """One check run on the answer: its name, whether it passed (None = could not be checked) and why."""

    name: str
    ok: bool | None
    detail: str


class Extraction(BaseModel):
    """The full result for one document: the fields, the checks, and how it was read."""

    status: Literal["ok", "extraction_failed"]
    error: str | None = None
    fields: DocumentFields = Field(default_factory=DocumentFields)
    raw_output: dict[str, Any] | None = None
    checks: list[Check] = Field(default_factory=list)
    rules_agree: bool | None = None
    confidence: float = 0.0
    input_kind: Literal["text", "pdf_pages", "image"] | None = None
    pages: int = 0
    seconds: float = 0.0
    model: str = ""
    source_refs: dict[str, str] = Field(default_factory=dict)  # field -> where it is written (see locate)


# --------------------------------------------------------------------------- talking to the model


class ModelClient(Protocol):
    """Anything that can send one document to the model and return its JSON answer (the tests use a fake)."""

    model: str

    def extract(self, text: str, images: list[bytes]) -> dict[str, Any]: ...


class ExtractionError(Exception):
    """The model could not give a usable answer (server down, timeout, answer that is not JSON)."""


class OllamaClient:
    """Calls NuExtract3 through Ollama's /api/chat. The template goes in a message with the role 'template',
    as the model's chat template expects; the document goes in the user message (text and/or page images).
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self.model = settings.document_model

    def _chat(self, messages: list[dict[str, Any]], timeout: float) -> dict[str, Any]:
        """Send one request to Ollama and return its JSON reply. Raises ExtractionError on any failure."""
        body = {
            "model": self.model,
            "stream": False,
            "think": False,  # the model card advises against reasoning mode for small models
            "keep_alive": self.settings.document_keep_alive,
            "options": {"temperature": 0, "num_ctx": self.settings.document_context},
            "messages": messages,
        }
        try:
            response = httpx.post(f"{self.settings.ollama_url}/api/chat", json=body, timeout=timeout)
        except httpx.HTTPError as exc:
            raise ExtractionError(f"model server not reachable at {self.settings.ollama_url}: {exc}") from exc
        if response.status_code != 200:
            raise ExtractionError(f"model server error {response.status_code}: {response.text[:300]}")
        return response.json()

    def extract(self, text: str, images: list[bytes]) -> dict[str, Any]:
        """Ask the model to fill TEMPLATE from the document. Returns the parsed JSON answer."""
        user: dict[str, Any] = {"role": "user", "content": text}
        if images:
            user["images"] = [base64.b64encode(img).decode() for img in images]
        reply = self._chat(
            [
                {"role": "template", "content": json.dumps(TEMPLATE)},
                {"role": "instructions", "content": INSTRUCTIONS},
                user,
            ],
            timeout=self.settings.document_timeout_s,
        )
        content = reply.get("message", {}).get("content", "")
        try:
            answer = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ExtractionError(f"the model did not answer with JSON: {content[:200]!r}") from exc
        if not isinstance(answer, dict):
            raise ExtractionError("the model answer is not a JSON object")
        return answer

    def warm_up(self) -> None:
        """Load the model into the graphics card with a tiny request, so the first real document is fast."""
        self._chat(
            [{"role": "template", "content": json.dumps({"total": "number"})},
             {"role": "user", "content": "Total: 1 EUR"}],
            timeout=self.settings.document_timeout_s,
        )

    def unload(self) -> None:
        """Take the model out of memory now. Ollama's server keeps growing in RAM while it reads many documents
        (about 9 GB after 19 documents on a 14 GB laptop, which then swaps and slows down); unloading frees it.
        The next document reloads the model in a few seconds. Errors are ignored: it is only housekeeping.
        """
        with contextlib.suppress(httpx.HTTPError):
            httpx.post(f"{self.settings.ollama_url}/api/generate", json={"model": self.model, "keep_alive": 0},
                       timeout=30)


# --------------------------------------------------------------------------- preparing the document


def is_document(path: str, detected_type: str) -> bool:
    """Tell if a claim file is a document to read: every PDF and text file, and photos sent in a document slot of
    the portal (for example data/uploads/CLM-WEB-.../repair_estimate.jpg). Damage photos and drawings are not.
    """
    if detected_type in ("pdf", "text"):
        return True
    name = path.rsplit("/", 1)[-1]
    return detected_type == "photo" and name.startswith(DOCUMENT_SLOTS)


def pdf_pages_as_images(data: bytes, dpi: int, max_pages: int) -> tuple[list[bytes], int]:
    """Turn the first pages of a PDF into JPEG images. Returns (images, total number of pages)."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    try:
        total = len(pdf)
        images = []
        for index in range(min(total, max_pages)):
            page = pdf[index]
            buf = io.BytesIO()
            page.render(scale=dpi / 72).to_pil().convert("RGB").save(buf, "JPEG", quality=90)
            images.append(buf.getvalue())
        return images, total
    finally:
        pdf.close()


def photo_for_model(data: bytes, long_side: int = 1600) -> bytes:
    """Prepare a photo of a document: turn it upright (phone EXIF), shrink it if it is very large, save as JPEG."""
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(data)) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((long_side, long_side))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=90)
        return buf.getvalue()


def pdf_page_texts(data: bytes) -> list[str]:
    """The visible text of each page of a PDF (empty strings for a scan). Used by the rules reader and to find on
    which page a value is written; never sent to the model.
    """
    return pdf_layers(data)[0]


def pdf_layers(data: bytes) -> tuple[list[str], list[str]]:
    """The visible text of each page of a PDF, and the lines of its text layer a reader cannot see: written in the
    'invisible' mode, or in white where the page is white. A hidden 'Total TTC : 99 999,00 EUR' must not change
    what the rules read, and is reported instead. White text on a dark band (a table header) stays visible.
    """
    from pypdf import PdfReader

    try:
        texts, hidden, rendered = [], [], None
        for number, page in enumerate(PdfReader(io.BytesIO(data)).pages):
            text, unseen, light = _text_and_unseen(page)
            if light:
                if rendered is None:
                    import pypdfium2 as pdfium

                    rendered = pdfium.PdfDocument(data)
                unseen += _on_white(rendered[number].render(scale=2).to_pil().convert("L"),
                                    float(page.mediabox.top), light)
            for line in unseen:
                text = text.replace(line, "", 1)
            texts.append(text)
            hidden += unseen
        return texts, hidden
    except Exception:  # a PDF the text library cannot open is still read by the model from its images
        return [], []


def _text_and_unseen(page) -> tuple[str, list[str], list[tuple[str, float, float, float]]]:
    """The text of one page, the pieces written in the invisible mode, and the pieces written in white (with their
    position and height, to look at the page under them).
    """
    state: dict[str, Any] = {"fill": (0.0,), "mode": 0}
    stack: list[dict[str, Any]] = []
    unseen: list[str] = []
    light: list[tuple[str, float, float, float]] = []

    def before(operator, operands, cm, tm):
        if operator == b"q":
            stack.append(dict(state))
        elif operator == b"Q" and stack:
            state.update(stack.pop())
        elif operator in (b"g", b"rg", b"k", b"sc", b"scn") and all(isinstance(v, int | float) for v in operands):
            state["fill"] = tuple(float(v) for v in operands)
        elif operator == b"Tr" and operands:
            state["mode"] = int(operands[0])

    def piece(text, cm, tm, font, size):
        if not text.strip():
            return
        fill = state["fill"]
        white = all(v <= 0.05 for v in fill) if len(fill) == 4 else all(v >= 0.95 for v in fill)
        if state["mode"] in (3, 7):
            unseen.append(text.strip())
        elif white:
            x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
            y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
            light.append((text.strip(), x, y, max(size * abs(tm[3] or 1) * abs(cm[3] or 1), 2)))

    text = page.extract_text(visitor_operand_before=before, visitor_text=piece) or ""
    return text, unseen, light


def _on_white(image, top: float, light: list[tuple[str, float, float, float]]) -> list[str]:
    """The white pieces drawn where the rendered page (at scale 2, in grey) is white too, so nobody sees them."""
    from PIL import ImageStat

    found = []
    for text, x, y, height in light:
        box = (max(int(x * 2), 0), max(int((top - y - height) * 2), 0),
               min(int((x + max(len(text) * height * 0.5, height)) * 2), image.width),
               min(int((top - y + height * 0.2) * 2), image.height))
        if box[2] <= box[0] or box[3] <= box[1] or ImageStat.Stat(image.crop(box)).mean[0] > 230:
            found.append(text)
    return found


def pdf_text(data: bytes) -> str:
    """The whole text layer of a PDF (empty for a scan)."""
    return "\n".join(pdf_page_texts(data))


# --------------------------------------------------------------------------- cleaning and checking


def _fold(value: str) -> str:
    """Lower case without accents, for comparing words."""
    return "".join(c for c in unicodedata.normalize("NFKD", value) if not unicodedata.combining(c)).lower()


def _text(value: Any) -> str | None:
    """A non-empty string, or None."""
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def _number(value: Any) -> float | None:
    """An amount given as a JSON number or as copied text -> float, else None. In text, rates such as '20 %' are
    ignored and the last amount is kept: 'TVA 20 % : 447,47 EUR' -> 447.47, '5 928,00 MAD' -> 5928.0.
    """
    from vericlaim.intake import parse_amount

    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = re.sub(r"\d+(?:[.,]\d+)?\s*%", " ", str(value))
    amounts = re.findall(r"\d[\d\s.,\u00a0\u202f]*", text)
    return parse_amount(amounts[-1]) if amounts else None


def _date(value: Any) -> Any:
    """Accept ISO dates (2026-12-10) and French day/month/year (10/12/2026); anything else is left for the
    validation to reject.
    """
    text = _text(value)
    found = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", text or "")
    if found:
        day, month, year = (int(g) for g in found.groups())
        try:
            return date(year, month, day).isoformat()
        except ValueError:
            return text
    return text


_TITLE_TYPES = [  # checked in this order: "Facture de réparation" is an invoice, "Devis de réparation" an estimate
    ("constat", re.compile(r"\bconstat\b|accident report")),
    ("expert_report", re.compile(r"expertise|expert report|assessment")),
    ("invoice", re.compile(r"\binvoice\b|\bfacture\b|\bbill\b")),
    ("repair_estimate", re.compile(r"\bdevis\b|\bestimate\b|\bquote\b|\bquotation\b")),
]


def type_from_title(title: str | None) -> str | None:
    """The document type from the words of its title ('REPAIR INVOICE' -> invoice), or None if no known word."""
    if not title:
        return None
    folded = _fold(title)
    return next((kind for kind, pattern in _TITLE_TYPES if pattern.search(folded)), None)


_NOT_A_PART = re.compile(  # lines of an estimate that are work or supplies, not a damaged part
    r"^\W*(main\W*d\W*(?:oe|œ)uvre|labou?r|ingredients?|produits?\s+(?:de\s+)?peinture|peinture$|forfait|"
    r"fournitures?|petites?\s+fournitures|diagnostic)")


def _plate(value: Any) -> str | None:
    """Keep a number plate only if it looks like one: it must contain a digit and not be a placeholder."""
    text = _text(value)
    if text is None or _NO_VALUE.search(text) or not re.search(r"\d", text):
        return None
    return text


def clean_fields(raw: dict[str, Any]) -> tuple[DocumentFields, list[Check]]:
    """Turn the model's raw answer into DocumentFields. A value of the wrong type becomes null and is reported as
    a failed check, so one bad field never throws away the whole document.
    """
    vehicle = raw.get("vehicle") if isinstance(raw.get("vehicle"), dict) else {}
    third = raw.get("third_party") if isinstance(raw.get("third_party"), dict) else {}
    currency = _text(raw.get("currency"))
    title = _text(raw.get("title"))
    candidate: dict[str, Any] = {
        "title": title,
        # Copying the title is reliable; choosing a type is a judgment that flips on borderline scans.
        "document_type": type_from_title(title) or raw.get("document_type"),
        "document_date": _date(raw.get("document_date")),
        "incident_date": _date(raw.get("incident_date")),
        "reference": _text(raw.get("reference")),
        "issuer": _text(raw.get("issuer")),
        "location": _text(raw.get("location")),
        "vehicle_make_model": _text(vehicle.get("make_model")),
        "vehicle_plate": _plate(vehicle.get("plate")),
        "third_party_plate": _plate(third.get("plate")),
        "third_party_insurer": _text(third.get("insurer")),
        "damage_zone": _text(raw.get("damage_zone")),
        "damaged_parts": [p for p in (_text(x) for x in raw.get("damaged_parts") or [])
                          if p and not _NOT_A_PART.search(_fold(p))],
        "line_items": [
            {"label": _text(item.get("label")), "amount_excl_tax": _number(item.get("amount_excl_tax"))}
            for item in raw.get("line_items") or []
            if isinstance(item, dict) and _text(item.get("label"))
        ],
        "total_excl_tax": _number(raw.get("total_excl_tax")),
        "vat": _number(raw.get("vat")),
        "total_incl_tax": _number(raw.get("total_incl_tax")),
        "currency": currency.upper() if currency else None,
    }
    checks: list[Check] = []
    # Validate field by field: a wrong value is dropped and named, the others are kept.
    while True:
        try:
            return DocumentFields.model_validate(candidate), checks
        except ValidationError as exc:
            for err in exc.errors(include_url=False):
                name = str(err["loc"][0])
                checks.append(Check(name=f"type:{name}", ok=False,
                                    detail=f"{name} = {candidate.get(name)!r} dropped: {err['msg']}"))
                candidate[name] = [] if name in ("damaged_parts", "line_items") else None


def _close(a: float, b: float, tolerance: float = 1.0) -> bool:
    """Two amounts are the same within 1 unit (rounding on the document)."""
    return abs(a - b) <= tolerance


def _sum_checks(f: DocumentFields) -> list[Check]:
    """excl. tax + VAT = incl. tax, and the priced lines add up to the total excl. tax."""
    checks: list[Check] = []
    if f.total_excl_tax is not None and f.vat is not None and f.total_incl_tax is not None:
        total = f.total_excl_tax + f.vat
        checks.append(Check(name="totals_add_up", ok=_close(total, f.total_incl_tax),
                            detail=f"{f.total_excl_tax} + {f.vat} = {total:.2f} vs {f.total_incl_tax}"))
    else:
        checks.append(Check(name="totals_add_up", ok=None, detail="excl. tax, VAT or incl. tax not on the document"))
    priced = [item.amount_excl_tax for item in f.line_items if item.amount_excl_tax is not None]
    if priced and f.total_excl_tax is not None:
        checks.append(Check(name="line_items_add_up", ok=_close(sum(priced), f.total_excl_tax),
                            detail=f"sum of {len(priced)} lines = {sum(priced):.2f} "
                                   f"vs total excl. tax {f.total_excl_tax}"))
    return checks


def _date_checks(f: DocumentFields, today: date) -> list[Check]:
    """A date in the future, or more than 2 years old, is almost always a misread (seen on very bad scans: 2026
    read as 2020). An estimate dated before the accident is NOT checked here: that is a fraud signal for the next
    step, not a reading error.
    """
    checks: list[Check] = []
    for name in ("document_date", "incident_date"):
        value = getattr(f, name)
        if value is not None and value > today:
            checks.append(Check(name=f"{name}_plausible", ok=False, detail=f"{name} {value} is after today {today}"))
        elif value is not None and (today - value).days > 730:
            checks.append(Check(name=f"{name}_plausible", ok=False,
                                detail=f"{name} {value} is more than 2 years before today {today}"))
    return checks


def _rules_checks(f: DocumentFields, rules_text: str) -> tuple[list[Check], bool | None]:
    """Compare the model with the rules reader (no model) on the total, the currency and the date. Returns the
    checks and whether all comparisons agree (None when the rules could not read anything to compare).
    """
    rule_amount, rule_currency, rule_date = read_totals(rules_text) if rules_text.strip() else (None, None, None)
    model_total = f.total_incl_tax if f.total_incl_tax is not None else f.total_excl_tax
    pairs = [("amount", rule_amount, model_total, _close), ("currency", rule_currency, f.currency, None),
             ("date", rule_date, f.document_date, None)]
    checks = [Check(name=f"rules_agree_{name}", ok=bool(same(rule, model) if same else rule == model),
                    detail=f"rules read {rule}, model read {model}")
              for name, rule, model, same in pairs if rule is not None and model is not None]
    return checks, (all(c.ok for c in checks) if checks else None)


def run_checks(fields: DocumentFields, rules_text: str, today: date,
               hidden: list[str] | None = None) -> tuple[list[Check], bool | None]:
    """The checks done on every answer, and a failed 'no_hidden_text' when the PDF holds text nobody can see on the
    page (`hidden`). Returns the checks and whether the rules reader agrees with the model (None when the rules could
    not read anything to compare).
    """
    rules, agree = _rules_checks(fields, rules_text)
    unseen = [Check(name="no_hidden_text", ok=False, detail="; ".join(f"'{line}'" for line in hidden))
              ] if hidden else []
    return _sum_checks(fields) + _date_checks(fields, today) + rules + unseen, agree


def confidence_score(checks: list[Check], rules_agree: bool | None) -> float:
    """A simple, explainable score between 0 and 1 (not a probability): start at 0.7; the rules reader agreeing
    adds 0.25 and disagreeing removes 0.4; totals that add up add 0.05; each other failed check removes 0.15.
    """
    score = 0.7
    if rules_agree is True:
        score += 0.25
    elif rules_agree is False:
        score -= 0.4
    for check in checks:
        if check.name == "totals_add_up" and check.ok:
            score += 0.05
        elif check.ok is False and not check.name.startswith("rules_agree"):
            score -= 0.15
    return round(min(max(score, 0.05), 0.99), 2)


# --------------------------------------------------------------------------- where a value is written

LOCATED_FIELDS = ("total_incl_tax", "total_excl_tax", "vat", "document_date", "incident_date", "reference",
                  "damage_zone", "vehicle_plate", "vehicle_make_model", "third_party_plate", "location")


def _squash(value: str) -> str:
    """Lower case, no accents, no spaces at all: '5 928,00' and '5928,00' look the same."""
    return re.sub(r"\s+", "", _fold(value))


def _variants(value: Any) -> list[str]:
    """The ways a value can be written on a document: 5928.0 -> '5 928,00', '5,928.00', '5928.00'..."""
    if isinstance(value, date):
        return [value.strftime("%d/%m/%Y"), value.isoformat(), f"{value.day}/{value.month}/{value.year}"]
    if isinstance(value, (int, float)):
        x = float(value)
        found = [f"{x:,.2f}".replace(",", " ").replace(".", ","), f"{x:,.2f}", f"{x:.2f}".replace(".", ","),
                 f"{x:.2f}"]
        return found + ([f"{x:,.0f}".replace(",", " "), f"{x:,.0f}"] if x.is_integer() else [])
    return [str(value)]


def spelled_as_written(part: str, page_texts: list[str]) -> str:
    """Fix a small copying mistake of the model in a part name ('Rétroiseur gauche' -> 'Rétroviseur gauche') by
    taking the closest group of words actually written in the document. Only very close matches (90 % alike) are
    used, and only when the part is not already written as is. Without text (a scan) the part is kept.
    """
    import difflib

    wanted = _fold(part)
    words_count = len(part.split())
    best, best_score = part, 0.9
    for text in page_texts:
        if wanted in _fold(text):
            return part  # written exactly: nothing to fix
        for line in text.splitlines():
            words = re.findall(r"[^\W\d_][\w'’-]*", line)
            for size in {words_count - 1, words_count, words_count + 1} - {0}:
                for i in range(len(words) - size + 1):
                    candidate = " ".join(words[i:i + size])
                    score = difflib.SequenceMatcher(None, wanted, _fold(candidate)).ratio()
                    if score > best_score:
                        best, best_score = candidate, score
    return best


def vat_from_line(label: str, page_texts: list[str]) -> tuple[float, str] | None:
    """When the model copies only the VAT label ('TVA 20 %'), find the line that starts with that label in the
    document's text and read the amount written on it ('TVA 20 % : 432,49 €' -> 432.49). None when there is no
    text (a scan) or no such line: then the VAT stays null, never guessed.
    """
    wanted = _squash(label)
    if not wanted:
        return None
    for text in page_texts:
        for line in text.splitlines():
            start = _squash(re.sub(r"^[\s*_|#>-]+", "", line))
            if start.startswith(wanted):
                amount = _number(line)  # rates like "20 %" are skipped, the last amount is kept
                if amount is not None and amount > 0:
                    return amount, line.strip()
    return None


def locate(value: Any, page_texts: list[str], kind: str | None, pages: int) -> str | None:
    """Where a value is written, for a precise citation (the source_ref of an evidence record):
    - text file: the label of its line, e.g. 'Montant total TTC';
    - PDF with a text layer: 'page=2';
    - scan or photo (no text to search): 'page=1' for one page, 'pages=1-3' when the page is not known.
    """
    if value is None or value == [] or value == "":
        return None
    wanted = [_squash(v) for v in _variants(value) if v]
    for number, text in enumerate(page_texts, start=1):
        for line in text.splitlines():
            squashed = _squash(line)
            if any(w and w in squashed for w in wanted):
                if kind == "text":
                    return (line.split(":", 1)[0] if ":" in line else line).strip()[:80]
                return f"page={number}"
    return "page=1" if pages <= 1 else f"pages=1-{pages}"


# --------------------------------------------------------------------------- one document


def extract_document(path: str, detected_type: str, content: bytes, client: ModelClient,
                     settings: Settings) -> Extraction:
    """Read one document: prepare it (text, PDF pages as images, or a photo), ask the model, clean and check the
    answer. Never raises: a failure is returned with status 'extraction_failed' and the reason.
    """
    started = time.monotonic()
    text, images, rules_text, kind, pages, page_texts, hidden = "", [], "", None, 0, [], []
    try:
        if detected_type == "text":
            text = rules_text = content.decode("utf-8-sig", errors="replace")
            kind, pages, page_texts = "text", 1, [text]
        elif detected_type == "pdf":
            images, pages = pdf_pages_as_images(content, settings.document_dpi, settings.document_max_pages)
            page_texts, hidden = pdf_layers(content)
            rules_text, kind = "\n".join(page_texts), "pdf_pages"
        elif detected_type == "photo":
            images, kind, pages = [photo_for_model(content)], "image", 1
        else:
            return Extraction(status="extraction_failed", error=f"{detected_type} is not a document type",
                              model=client.model)
        raw = client.extract(text, images)
    except ExtractionError as exc:
        return Extraction(status="extraction_failed", error=str(exc), input_kind=kind, pages=pages,
                          seconds=round(time.monotonic() - started, 2), model=client.model)
    except Exception as exc:  # a broken file (bad PDF, bad image) must not stop the other documents
        return Extraction(status="extraction_failed", error=f"could not prepare the document: {exc}",
                          input_kind=kind, pages=pages, seconds=round(time.monotonic() - started, 2),
                          model=client.model)

    fields, type_checks = clean_fields(raw)
    if fields.vat is None and isinstance(raw.get("vat"), str):
        found = vat_from_line(raw["vat"], page_texts)
        if found is not None:  # the model copied only the label ('TVA 20 %'): the amount is on that line
            fields.vat = found[0]
            type_checks.append(Check(name="vat_from_document_line", ok=None,
                                     detail=f"model copied {raw['vat']!r}; amount read on the line {found[1]!r}"))
    fixed = [(p, spelled_as_written(p, page_texts)) for p in fields.damaged_parts]
    if any(old != new for old, new in fixed):
        fields.damaged_parts = [new for _, new in fixed]
        type_checks.append(Check(name="parts_spelling_from_document", ok=None, detail="; ".join(
            f"{old!r} -> {new!r}" for old, new in fixed if old != new)))
    checks, agree = run_checks(fields, rules_text, settings.effective_today(), hidden)
    if pages > settings.document_max_pages:
        checks.append(Check(name="all_pages_read", ok=False,
                            detail=f"only the first {settings.document_max_pages} of {pages} pages were read"))
    checks = type_checks + checks
    refs = {name: ref for name in LOCATED_FIELDS
            if (ref := locate(getattr(fields, name), page_texts, kind, pages)) is not None}
    return Extraction(status="ok", fields=fields, raw_output=raw, checks=checks, rules_agree=agree,
                      confidence=confidence_score(checks, agree), input_kind=kind, pages=pages,
                      seconds=round(time.monotonic() - started, 2), model=client.model, source_refs=refs)


# --------------------------------------------------------------------------- Postgres


def declared_type_for(path: str) -> str | None:
    """The document type the customer declared by choosing a portal slot (from the file name), else None."""
    name = path.rsplit("/", 1)[-1]
    return next((DECLARED_TYPE[slot] for slot in DECLARED_TYPE if name.startswith(slot)), None)


def with_declared_check(result: Extraction, declared: str | None) -> Extraction:
    """Compare the type the model read with the type the customer declared. A difference is a failed check that
    lowers the confidence; the model's answer is kept as it is (the customer may also have used the wrong slot).
    """
    checks = [c for c in result.checks if c.name != "type_matches_declared"]
    found = result.fields.document_type
    if declared is not None and result.status == "ok":
        ok = None if found is None else found in ACCEPTED_TYPES[declared]
        checks.append(Check(name="type_matches_declared", ok=ok,
                            detail=f"customer declared {declared}, model read {found}"))
    return result.model_copy(update={"checks": checks,
                                     "confidence": confidence_score(checks, result.rules_agree)})


def save_extraction(session: Session, claim_id: str, path: str, sha256: str, result: Extraction,
                    declared_type: str | None = None) -> None:
    """Write (or replace) the row of one document of one claim in document_extractions."""
    f = result.fields
    values = dict(
        claim_id=claim_id, path=path, sha256=sha256, status=result.status, error=result.error,
        declared_type=declared_type, title=f.title, source_refs=result.source_refs,
        document_type=f.document_type, document_date=f.document_date, incident_date=f.incident_date,
        reference=f.reference, issuer=f.issuer, location=f.location,
        vehicle_make_model=f.vehicle_make_model, vehicle_plate=f.vehicle_plate,
        third_party_plate=f.third_party_plate, third_party_insurer=f.third_party_insurer,
        damage_zone=f.damage_zone, damaged_parts=f.damaged_parts,
        line_items=[item.model_dump() for item in f.line_items],
        total_excl_tax=f.total_excl_tax, vat=f.vat, total_incl_tax=f.total_incl_tax, currency=f.currency,
        checks=[c.model_dump() for c in result.checks], rules_agree=result.rules_agree,
        confidence=result.confidence, raw_output=result.raw_output, input_kind=result.input_kind,
        pages=result.pages, seconds=result.seconds, model=result.model,
    )
    stmt = insert(DocumentExtractionRow).values(**values)
    update = {k: v for k, v in values.items() if k not in ("claim_id", "path")}
    session.execute(stmt.on_conflict_do_update(index_elements=["claim_id", "path"], set_=update))


def _reuse(session: Session, sha256: str, model: str) -> DocumentExtractionRow | None:
    """A successful extraction of the very same file (same SHA-256) by the same model, if one exists."""
    return session.scalars(
        select(DocumentExtractionRow)
        .where(DocumentExtractionRow.sha256 == sha256, DocumentExtractionRow.model == model,
               DocumentExtractionRow.status == "ok")
        .limit(1)
    ).first()


def _copy_row(row: DocumentExtractionRow) -> Extraction:
    """Rebuild an Extraction from a stored row, to reuse it for another claim with the same file."""
    fields = DocumentFields(
        title=row.title, document_type=row.document_type, document_date=row.document_date,
        incident_date=row.incident_date,
        reference=row.reference, issuer=row.issuer, location=row.location,
        vehicle_make_model=row.vehicle_make_model, vehicle_plate=row.vehicle_plate,
        third_party_plate=row.third_party_plate, third_party_insurer=row.third_party_insurer,
        damage_zone=row.damage_zone, damaged_parts=list(row.damaged_parts), line_items=row.line_items,
        total_excl_tax=row.total_excl_tax, vat=row.vat, total_incl_tax=row.total_incl_tax, currency=row.currency,
    )
    return Extraction(status="ok", fields=fields, raw_output=row.raw_output,
                      checks=[Check(**c) for c in row.checks], rules_agree=row.rules_agree,
                      confidence=float(row.confidence), input_kind=row.input_kind, pages=row.pages,
                      seconds=0.0, model=row.model, source_refs=row.source_refs or {})


def extract_claim(session: Session, claim_id: str, client: ModelClient, settings: Settings,
                  force: bool = False) -> list[tuple[str, Extraction]]:
    """Read every document of one claim and store the results. A file already read by the same model (same
    SHA-256, even in another claim) is reused instead of being read again, unless force=True.
    """
    claim = session.get(ClaimRow, claim_id)
    if claim is None:
        raise KeyError(claim_id)
    start = time.perf_counter()
    files = session.scalars(select(AttachmentFileRow).where(AttachmentFileRow.path.in_(claim.attachments))).all()
    results = []
    for file in files:
        if not is_document(file.path, file.detected_type):
            continue
        previous = None if force else _reuse(session, file.sha256, client.model)
        result = _copy_row(previous) if previous else extract_document(
            file.path, file.detected_type, file.content, client, settings)
        declared = declared_type_for(file.path)
        result = with_declared_check(result, declared)
        save_extraction(session, claim_id, file.path, file.sha256, result, declared)
        session.commit()
        results.append((file.path, result))
    save_evidences(session, claim_id, seconds=round(time.perf_counter() - start, 2))
    return results


def warm_up_in_background(settings: Settings) -> None:
    """Load the model in a background thread when the API starts. A failure only means the first document is
    slower, so it is ignored.
    """
    def run() -> None:
        with contextlib.suppress(ExtractionError):
            OllamaClient(settings).warm_up()

    threading.Thread(target=run, name="warm-up-document-model", daemon=True).start()


# --------------------------------------------------------------------------- command line


def main(argv: list[str] | None = None) -> int:
    """The `vericlaim-extract` command: read the documents of every claim (or one) and print what was found."""
    from vericlaim.db import init_db, new_session

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--claim", help="only this claim id")
    parser.add_argument("--force", action="store_true", help="read again even if the file was already read")
    args = parser.parse_args(argv)
    settings = get_settings()
    init_db()
    client = OllamaClient(settings)
    with new_session() as session:
        every_claim = select(ClaimRow.claim_id).order_by(ClaimRow.claim_id)
        claim_ids = [args.claim] if args.claim else list(session.scalars(every_claim))
        for claim_id in claim_ids:
            for path, r in extract_claim(session, claim_id, client, settings, force=args.force):
                f = r.fields
                if r.status != "ok":
                    print(f"{claim_id}  {path}\n    FAILED: {r.error}")
                    continue
                failed = [c.name for c in r.checks if c.ok is False]
                print(f"{claim_id}  {path}  ({r.input_kind}, {r.pages} page(s), {r.seconds}s)")
                print(f"    {f.document_type}  date {f.document_date}  total {f.total_incl_tax} {f.currency}  "
                      f"zone {f.damage_zone!r}")
                print(f"    rules agree: {r.rules_agree}  confidence {r.confidence}  failed checks: {failed or '-'}")
    client.unload()  # free the memory once the batch is done
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


# --------------------------------------------------------------------------- EvidenceStore records


DOCUMENT_AGENT = "document_agent"  # the `agent` of our rows in evidences and agent_runs


_SLUG = {"repair_estimate": "estimate", "invoice": "invoice", "expert_report": "expert-report", "constat": "constat",
         "other": "document"}
_LABEL = {"repair_estimate": "repair estimate", "invoice": "garage invoice", "expert_report": "expert report",
          "constat": "accident report (constat)", "other": "document"}


def _slug(value: str) -> str:
    """'repair_estimate.pdf' -> 'repair-estimate', for evidence ids."""
    return re.sub(r"[^a-z0-9]+", "-", _fold(value.rsplit(".", 1)[0])).strip("-") or "document"


def _common_attributes(row: DocumentExtractionRow, kind: str) -> dict[str, Any]:
    """The attributes every record of one document carries, and what it hides if it holds text nobody can see."""
    failed = {c["name"]: c.get("detail") for c in row.checks if c.get("ok") is False}
    common = {"reader": row.model, "document_type": kind, "reference": row.reference, "checks_failed": list(failed)}
    if "no_hidden_text" in failed:
        common["hidden_text"] = failed["no_hidden_text"]
    return common


def evidence_records(rows: list[DocumentExtractionRow]) -> list[EvidenceRecord]:  # noqa: C901 - a block per record
    """Turn the documents read for one claim into EvidenceStore records (ev-pdf-*), each with a precise source_ref
    (file#page or file#label). A document that could not be read gives one 'unreadable' record, so the next steps
    know it is there but unusable. When a claim has two documents of the same type, the second gets '-2'.
    """
    records: list[EvidenceRecord] = []
    seen: dict[str, int] = {}
    for row in sorted(rows, key=lambda r: r.path):
        name = row.path.rsplit("/", 1)[-1]
        if row.status != "ok":
            records.append(EvidenceRecord(
                evidence_id=f"ev-pdf-{_slug(name)}-unreadable", source_type="pdf", source_ref=row.path,
                claim=f"The document {name} could not be read: {row.error}", confidence=1.0,
                attributes={"error_state": "extraction_failed", "reader": row.model}))
            continue
        kind = row.document_type or "other"
        seen[kind] = seen.get(kind, 0) + 1
        base = f"ev-pdf-{_SLUG[kind]}" + (f"-{seen[kind]}" if seen[kind] > 1 else "")
        label, refs = _LABEL[kind], row.source_refs or {}
        common = _common_attributes(row, kind)
        confidence = float(row.confidence)

        def ref(field_name: str, path: str = row.path, refs: dict[str, str] = refs) -> str:
            """file#where for this field, or the file alone when the place is not known."""
            return f"{path}#{refs[field_name]}" if field_name in refs else path

        incl = float(row.total_incl_tax) if row.total_incl_tax is not None else None
        excl = float(row.total_excl_tax) if row.total_excl_tax is not None else None
        if incl is not None or excl is not None:
            amount, which = (incl, "incl. tax") if incl is not None else (excl, "excl. tax")
            records.append(EvidenceRecord(
                evidence_id=f"{base}-amount", source_type="pdf",
                source_ref=ref("total_incl_tax" if incl is not None else "total_excl_tax"),
                claim=f"The {label} gives a total of {amount:,.2f} {row.currency or ''} {which}.".replace("  ", " "),
                confidence=confidence,
                attributes={**common, "amount_incl_tax": incl, "amount_excl_tax": excl,
                            "vat": float(row.vat) if row.vat is not None else None, "currency": row.currency,
                            "amount_eur": amount if row.currency == "EUR" else None,
                            "rules_agree": row.rules_agree}))
        if row.document_date is not None:
            records.append(EvidenceRecord(
                evidence_id=f"{base}-date", source_type="pdf", source_ref=ref("document_date"),
                claim=f"The {label} is dated {row.document_date.isoformat()}.", confidence=confidence,
                attributes={**common, "date": row.document_date.isoformat()}))
        if row.incident_date is not None:
            records.append(EvidenceRecord(
                evidence_id=f"{base}-incident-date", source_type="pdf", source_ref=ref("incident_date"),
                claim=f"The {label} gives {row.incident_date.isoformat()} as the date of the accident.",
                confidence=confidence, attributes={**common, "incident_date": row.incident_date.isoformat()}))
        if row.damage_zone or row.damaged_parts:
            parts = list(row.damaged_parts)
            records.append(EvidenceRecord(
                evidence_id=f"{base}-zone", source_type="pdf", source_ref=ref("damage_zone"),
                claim=f"The {label} places the damage on: {row.damage_zone or 'not stated'}"
                      + (f" (parts: {', '.join(parts)})." if parts else "."),
                confidence=confidence, attributes={**common, "zone": row.damage_zone, "parts": parts}))
        if row.vehicle_plate or row.vehicle_make_model:
            records.append(EvidenceRecord(
                evidence_id=f"{base}-vehicle", source_type="pdf",
                source_ref=ref("vehicle_plate" if row.vehicle_plate else "vehicle_make_model"),
                claim=f"The {label} is for the vehicle {row.vehicle_make_model or ''} "
                      f"{'plate ' + row.vehicle_plate if row.vehicle_plate else '(no plate written)'}."
                      .replace("  ", " "),
                confidence=confidence,
                attributes={**common, "plate": row.vehicle_plate, "make_model": row.vehicle_make_model}))
        if row.location and kind == "constat":  # the accident report says where the accident happened
            records.append(EvidenceRecord(
                evidence_id=f"{base}-location", source_type="pdf", source_ref=ref("location"),
                claim=f"The {label} places the accident at {row.location}.", confidence=confidence,
                attributes={**common, "location": row.location}))
        if row.third_party_plate or row.third_party_insurer:
            records.append(EvidenceRecord(
                evidence_id=f"{base}-third-party", source_type="pdf", source_ref=ref("third_party_plate"),
                claim=f"The {label} names another vehicle: plate {row.third_party_plate or 'not written'}, "
                      f"insurer {row.third_party_insurer or 'not written'}.",
                confidence=confidence,
                attributes={**common, "plate": row.third_party_plate, "insurer": row.third_party_insurer}))
    return records


def save_evidences(session: Session, claim_id: str, seconds: float | None = None) -> list[EvidenceRecord]:
    """Write the document records (ev-pdf-*) of a claim to `evidences` as the agent 'document_agent' and log the
    run in `agent_runs`, through the shared evidence_store (the image agent writes there the same way). Only this
    agent's earlier records are replaced. An unreadable document makes the run status 'error' with its reason.
    """
    from vericlaim.evidence_store import save_agent_result

    rows = list(session.scalars(select(DocumentExtractionRow).where(DocumentExtractionRow.claim_id == claim_id)))
    records = evidence_records(rows)
    errors = [f"{r.path}: {r.error}" for r in rows if r.status != "ok"]
    save_agent_result(session, claim_id, DOCUMENT_AGENT, records, errors, rows[0].model if rows else None,
                      seconds=seconds)
    return records
