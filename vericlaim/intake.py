"""Extract verifiable facts from the synthetic claim pack."""

from datetime import date
from pathlib import Path
import re

from pypdf import PdfReader
from pypdf.errors import PyPdfError
from .ocr import recognize_pages


ESTIMATE_AMOUNT = re.compile(
    r"^\s*(?:Montant\s+)?Total\s+TTC\s*:?\s*(\d+(?:[ \u00a0\u202f]\d{3})*(?:,\d{2})?)\s*(?:EUR|€)\s*$",
    re.IGNORECASE | re.MULTILINE,
)
ESTIMATE_DATE = re.compile(
    r"^\s*Date du devis\s*:?\s*(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})\s*$",
    re.IGNORECASE | re.MULTILINE,
)
ESTIMATE_ZONE = re.compile(r"^\s*Zone\s*:\s*(.+?)\s*$", re.IGNORECASE | re.MULTILINE)
MAX_ESTIMATE_BYTES = 20 * 1024 * 1024
MAX_PDF_PAGES = 30


def evidence(evidence_id, source_type, source_ref, claim, attributes):
    return {
        "evidence_id": evidence_id,
        "source_type": source_type,
        "source_ref": source_ref,
        "claim": claim,
        "confidence": 1.0,
        "attributes": attributes,
    }


def extract_form(claim):
    incident = claim["incident"]
    incident_date = date.fromisoformat(incident["date"]).isoformat()
    incident_type = incident["type"]
    amount = claim["estimated_amount_eur"]
    if not isinstance(incident_type, str) or not incident_type.strip():
        raise ValueError("The form must include the incident type.")
    if type(amount) is not int or amount < 0:
        raise ValueError("The declared amount must be a nonnegative integer in EUR.")

    form = f"claims.json#/{claim['claim_id']}"
    incident_attributes = {"incident_type": incident_type, "incident_date": incident_date}
    description = incident.get("description")
    if isinstance(description, str) and description.strip():
        incident_attributes["description"] = description.strip()
    return [
        evidence(
            "ev-form-incident",
            "form",
            f"{form}/incident",
            f"Déclaration de type {incident_type} datée du {incident_date}.",
            incident_attributes,
        ),
        evidence(
            "ev-form-estimated-amount",
            "form",
            f"{form}/estimated_amount_eur",
            f"La déclaration indique un montant de {amount} EUR.",
            {"amount_eur": amount},
        ),
    ]


def extract_estimate(attachments, dataset_dir):
    """Return document facts or a traceable indication of an unusable estimate."""
    if not isinstance(attachments, list) or any(
        not isinstance(path, str) for path in attachments
    ):
        raise ValueError("Attachments must be a list of paths.")

    documents = [path for path in attachments if Path(path).suffix.lower() in {".txt", ".pdf"}]
    if not documents:
        return document_status("missing", "La déclaration ne référence aucun devis PDF ou texte.")
    if len(documents) != 1:
        return document_status("ambiguous", "Plusieurs devis sont référencés.")

    reference = documents[0]
    data_root = dataset_dir.resolve().parent
    path = (dataset_dir / reference).resolve()
    if not path.is_relative_to(data_root):
        return document_status("invalid", "La référence du devis sort du dossier de données.")

    is_pdf = path.suffix.lower() == ".pdf"
    ocr_pages = []
    try:
        if path.stat().st_size > MAX_ESTIMATE_BYTES:
            return document_status("invalid", "Le devis dépasse la taille prise en charge.", reference)
        if is_pdf:
            with path.open("rb") as stream:
                reader = PdfReader(stream)
                if reader.is_encrypted:
                    return document_status("unreadable", "Le devis PDF est chiffré.", reference)
                if len(reader.pages) > MAX_PDF_PAGES:
                    return document_status("invalid", "Le devis PDF dépasse la limite de 30 pages.", reference)
                pages = [page.extract_text() for page in reader.pages]
            native = "\n".join(pages)
            missing_fields = not (ESTIMATE_DATE.search(native) and ESTIMATE_AMOUNT.search(native))
            if missing_fields or any(not page.strip() for page in pages):
                ocr_pages = recognize_pages(path, pages, check_mixed=missing_fields)
        else:
            pages = [path.read_text(encoding="utf-8-sig")]
    except FileNotFoundError:
        return document_status("missing", "Le devis référencé est absent.", reference)
    except (OSError, UnicodeError, PyPdfError, ValueError, RuntimeError):
        return document_status("unreadable", "Le devis référencé est illisible.", reference)

    if is_pdf and not any(page.strip() for page in pages):
        return document_status("no_text", "Le devis PDF ne contient pas de texte extractible.", reference)

    try:
        amounts = collect_fields(pages, ESTIMATE_AMOUNT, parse_amount)
        dates = collect_fields(pages, ESTIMATE_DATE, parse_date)
    except ValueError:
        return document_status("invalid", "Le montant ou la date du devis est invalide.", reference)
    if len(amounts) != 1 or len(dates) != 1:
        return document_status("invalid", "Le devis ne fournit pas un montant et une date uniques.", reference)

    amount, amount_pages = next(iter(amounts.items()))
    estimate_date, date_pages = next(iter(dates.items()))
    attributes = {"estimate_date": estimate_date, "amount_eur": amount, "format": "pdf" if is_pdf else "text"}
    zones = [zone for page in pages for zone in ESTIMATE_ZONE.findall(page)]
    if zones:
        attributes["damage_zone"] = zones[0]
    if is_pdf:
        attributes.update(amount_pages=amount_pages, estimate_date_pages=date_pages)
        attributes["ocr_pages"] = ocr_pages
        page_numbers = sorted(set(amount_pages + date_pages))
        reference += "#page=" + ",".join(map(str, page_numbers))
    return evidence(
        "ev-doc-repair-estimate",
        "pdf",
        reference,
        f"Le devis daté du {estimate_date} indique un total TTC de {amount} EUR.",
        attributes,
    )


def collect_fields(pages, pattern, parse):
    values = {}
    for number, content in enumerate(pages, start=1):
        for value in {parse(match) for match in pattern.findall(content)}:
            values.setdefault(value, []).append(number)
    return values


def parse_amount(value):
    whole, _, cents = "".join(value.split()).partition(",")
    return int(whole) + (int(cents) / 100 if cents else 0)


def parse_date(value):
    if "/" in value:
        day, month, year = value.split("/")
        value = f"{year}-{month}-{day}"
    return date.fromisoformat(value).isoformat()


def document_status(status, description, reference=None):
    source_type = "pdf" if reference else "form"
    return evidence(
        "ev-estimate-status",
        source_type,
        reference or "claims.json#/attachments",
        description,
        {"document": "repair_estimate", "status": status},
    )
