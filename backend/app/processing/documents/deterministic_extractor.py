"""Conservative, source-grounded extraction rules for repair estimates and invoices."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
import re
import unicodedata

from app.processing.documents.text_extractor import DocumentText, PageText
from app.schemas.document import DocumentFields, FieldSource, RepairOperation

_CURRENCY_PATTERN = r"EUR|USD|GBP|CHF|\u20ac|\$|\u00a3"
_NUMBER_PATTERN = r"(?:\d{1,3}(?:[\s\u00a0\u202f.,']\d{3})+|\d+)(?:[,.]\d{1,2})?"
_MONEY_RE = re.compile(
    rf"(?<![\w])(?:(?P<prefix>{_CURRENCY_PATTERN})\s*)?(?P<number>{_NUMBER_PATTERN})\s*(?P<suffix>{_CURRENCY_PATTERN})?(?![\w])",
    re.IGNORECASE,
)
_DATE_NUMERIC_RE = re.compile(r"(?<!\d)(\d{1,4})[./-](\d{1,2})[./-](\d{1,4})(?!\d)")
_DATE_NAMED_RE = re.compile(r"(?<!\d)(\d{1,2})\s+([a-z]+)\s+(\d{4})(?!\d)", re.IGNORECASE)
_DATE_NAMED_EN_RE = re.compile(r"\b([a-z]+)\s+(\d{1,2}),?\s+(\d{4})\b", re.IGNORECASE)
_YEAR_MONTH_DAY_RE = re.compile(r"(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)")
_ISSUE_DATE_LABELS = (
    "date du devis",
    "date de devis",
    "date de la facture",
    "date de facture",
    "date facture",
    "date d emission",
    "date du document",
    "estimate date",
    "invoice date",
    "document date",
    "issued on",
    "issue date",
)
_REFERENCE_LABEL_RE = re.compile(
    r"^(?:reference|numero de devis|devis(?: numero| no)?|estimate(?: number| no)?|"
    r"invoice(?: number| no)?|numero de facture|facture(?: numero| no)?)"
    r"\s*(?:n\s*(?:o|\u00b0|\u00ba)?\s*)?[:#\-]\s*(.+)$",
    re.IGNORECASE,
)
_REFERENCE_NUMBER_RE = re.compile(
    r"^(?:devis|estimate|invoice|facture)\s+(?:n\s*(?:umero|umber|o|\u00b0|\u00ba)|no)\s*[:#\-]?\s*(.+)$",
    re.IGNORECASE,
)
_SUPPLIER_RE = re.compile(r"^(?:supplier|vendor|fournisseur)\s*[:#\-]\s*(.+)$", re.IGNORECASE)
_VEHICLE_RE = re.compile(r"^(?:vehicle|vehicule)\s*[:#\-]\s*(.+)$", re.IGNORECASE)
_OPERATION_RE = re.compile(
    r"^\s*(?:[-*\u2022]\s*)?(?:operation|op\u00e9ration|labor|main d['\u2019]?oeuvre|pi\u00e8ce|piece|parts?|repair work)\s*[:\-]\s*(.+)$",
    re.IGNORECASE,
)
_TOTAL_LABEL_RE = re.compile(
    r"montant total|total\s+(?:including tax|excluding tax|tax inclusive|tax exclusive|incl tax|excl tax|"
    r"payable|amount|ttc|ht)|grand total|total a payer|amount due|total payable|total:",
    re.IGNORECASE,
)
_OTHER_AMOUNT_LABEL_RE = re.compile(
    r"\b(?:tva|tax amount|acompte|deposit|already paid|reste a payer|balance due|paid|discount)\b",
    re.IGNORECASE,
)
_TRAILING_FIELD_LABEL_RE = re.compile(
    r"\b(?:date du devis|date de facture|invoice date|estimate date|document date|date d emission|"
    r"montant total|grand total|total(?:\s+(?:ttc|ht|amount|including tax|excluding tax))?|"
    r"supplier|fournisseur|vehicle|vehicule)\s*[:#-]",
    re.IGNORECASE,
)
_MONTHS = {
    "january": 1,
    "janvier": 1,
    "february": 2,
    "fevrier": 2,
    "march": 3,
    "mars": 3,
    "april": 4,
    "avril": 4,
    "may": 5,
    "mai": 5,
    "june": 6,
    "juin": 6,
    "july": 7,
    "juillet": 7,
    "august": 8,
    "aout": 8,
    "september": 9,
    "septembre": 9,
    "october": 10,
    "octobre": 10,
    "november": 11,
    "novembre": 11,
    "december": 12,
    "decembre": 12,
}


@dataclass(frozen=True)
class _Line:
    text: str
    page: int | None


@dataclass(frozen=True)
class _AmountCandidate:
    amount: Decimal
    currency: str | None
    semantics: str
    rank: int
    excerpt: str
    page: int | None
    ambiguous: bool = False


def extract_deterministic_fields(document: DocumentText) -> DocumentFields:
    """Parse explicit document labels, retaining exact line excerpts and pages."""
    lines = [
        _Line(line.strip(), page.page)
        for page in document.pages
        for line in page.text.splitlines()
        if line.strip()
    ]
    ambiguities: list[str] = []
    sources: list[FieldSource] = []

    references: list[tuple[str, _Line]] = []
    dates: list[tuple[date | None, _Line]] = []
    suppliers: list[tuple[str, _Line]] = []
    vehicles: list[tuple[str, _Line]] = []
    amount_candidates: list[_AmountCandidate] = []
    operations: list[RepairOperation] = []

    for line in lines:
        folded = _fold(line.text)
        reference_match = _REFERENCE_LABEL_RE.match(folded) or _REFERENCE_NUMBER_RE.match(folded)
        if reference_match:
            raw_value = line.text[reference_match.start(1) : reference_match.end(1)].strip()
            raw_value = _truncate_trailing_field(raw_value)
            references.append((raw_value, line))

        if any(label in folded for label in _ISSUE_DATE_LABELS):
            parsed_date, ambiguous = _parse_document_date(line.text, folded)
            dates.append((parsed_date if not ambiguous else None, line))
            if ambiguous:
                ambiguities.append("document_date")

        supplier_match = _SUPPLIER_RE.match(folded)
        if supplier_match:
            raw_value = line.text[supplier_match.start(1) : supplier_match.end(1)].strip()
            raw_value = _truncate_trailing_field(raw_value)
            suppliers.append((raw_value, line))
        vehicle_match = _VEHICLE_RE.match(folded)
        if vehicle_match:
            raw_value = line.text[vehicle_match.start(1) : vehicle_match.end(1)].strip()
            raw_value = _truncate_trailing_field(raw_value)
            vehicles.append((raw_value, line))

        amount_candidate = _parse_total_line(line, folded)
        if amount_candidate is not None:
            amount_candidates.extend(amount_candidate)

        operation_match = _OPERATION_RE.match(line.text)
        if operation_match:
            description = operation_match.group(1).strip()
            operation_amounts = _monetary_values(line.text)
            amount = currency = None
            if len(operation_amounts) == 1 and not operation_amounts[0][2]:
                amount, currency, _ = operation_amounts[0]
            operations.append(
                RepairOperation(
                    description=description,
                    amount=amount,
                    currency=currency,
                    source_excerpt=line.text,
                    page=line.page,
                )
            )

    document_reference, reference_line = _select_unique(references)
    if len({value for value, _ in references}) > 1:
        ambiguities.append("document_reference")
        document_reference, reference_line = None, None
    elif document_reference is not None and reference_line is not None:
        sources.append(_source("document_reference", reference_line))

    document_date, date_line = _select_unique(dates)
    if len({value for value, _ in dates}) > 1:
        ambiguities.append("document_date")
        document_date, date_line = None, None
    elif document_date is not None and date_line is not None:
        sources.append(_source("document_date", date_line))

    total_amount = currency = semantics = None
    selected_amount: _AmountCandidate | None = None
    if amount_candidates:
        highest_rank = max(candidate.rank for candidate in amount_candidates)
        strongest = [candidate for candidate in amount_candidates if candidate.rank == highest_rank]
        distinct = {(item.amount, item.currency, item.semantics) for item in strongest}
        if len(distinct) == 1 and not any(item.ambiguous for item in strongest):
            selected_amount = strongest[0]
            total_amount = selected_amount.amount
            currency = selected_amount.currency
            semantics = None if selected_amount.semantics == "unspecified" else selected_amount.semantics
            sources.append(FieldSource(field="total_amount", excerpt=selected_amount.excerpt, page=selected_amount.page))
            if semantics is not None:
                sources.append(
                    FieldSource(field="amount_semantics", excerpt=selected_amount.excerpt, page=selected_amount.page)
                )
            if currency is not None:
                sources.append(FieldSource(field="currency", excerpt=selected_amount.excerpt, page=selected_amount.page))
            if semantics is None:
                ambiguities.append("amount_semantics")
            if currency is None:
                ambiguities.append("currency")
        else:
            ambiguities.append("total_amount")
            currencies = {item.currency for item in strongest if item.currency is not None}
            if len(currencies) == 1:
                currency = currencies.pop()
                sources.append(
                    FieldSource(field="currency", excerpt=strongest[0].excerpt, page=strongest[0].page)
                )
            semantics_values = {item.semantics for item in strongest}
            if len(semantics_values) == 1:
                if strongest[0].semantics == "unspecified":
                    semantics = None
                    ambiguities.append("amount_semantics")
                else:
                    semantics = strongest[0].semantics
                    sources.append(
                        FieldSource(field="amount_semantics", excerpt=strongest[0].excerpt, page=strongest[0].page)
                    )
    if any(item.ambiguous for item in amount_candidates):
        ambiguities.append("total_amount")

    supplier, supplier_line = _select_unique(suppliers)
    if len({value for value, _ in suppliers}) > 1:
        ambiguities.append("supplier")
        supplier, supplier_line = None, None
    elif supplier is not None and supplier_line is not None:
        sources.append(_source("supplier", supplier_line))

    vehicle_information, vehicle_line = _select_unique(vehicles)
    if len({value for value, _ in vehicles}) > 1:
        ambiguities.append("vehicle_information")
        vehicle_information, vehicle_line = None, None
    elif vehicle_information is not None and vehicle_line is not None:
        sources.append(_source("vehicle_information", vehicle_line))

    return DocumentFields(
        document_reference=document_reference,
        document_date=document_date,
        total_amount=total_amount,
        currency=currency,
        amount_semantics=semantics,
        supplier=supplier,
        vehicle_information=vehicle_information,
        operations=operations,
        field_sources=sources,
        ambiguities=sorted(set(ambiguities)),
    )


def _source(name: str, line: _Line) -> FieldSource:
    return FieldSource(field=name, excerpt=line.text, page=line.page)


def _truncate_trailing_field(value: str) -> str:
    match = _TRAILING_FIELD_LABEL_RE.search(_fold(value))
    if match:
        return value[: match.start()].strip(" \t:;,-")
    return value


def _fold(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    return (
        "".join(character for character in decomposed if not unicodedata.combining(character))
        .replace("\u00a0", " ")
        .replace("\u202f", " ")
        .replace("\u2019", " ")
        .replace("'", " ")
        .lower()
    )


def _select_unique(values: list[tuple[object, _Line]]) -> tuple[object | None, _Line | None]:
    if not values:
        return None, None
    first_value, first_line = values[0]
    if all(value == first_value for value, _ in values):
        return first_value, first_line
    return None, None


def _parse_document_date(line: str, folded: str) -> tuple[date | None, bool]:
    payload = line
    for label in _ISSUE_DATE_LABELS:
        position = folded.find(label)
        if position >= 0:
            payload = line[position + len(label) :]
            break
    candidates: list[date] = []
    ambiguous = False
    for match in _YEAR_MONTH_DAY_RE.finditer(payload):
        try:
            candidates.append(date(int(match.group(1)), int(match.group(2)), int(match.group(3))))
        except ValueError:
            ambiguous = True
    for match in _DATE_NUMERIC_RE.finditer(payload):
        first, second, third = (int(value) for value in match.groups())
        if first >= 1000:
            continue
        if len(match.group(3)) != 4:
            ambiguous = True
            continue
        if first <= 12 and second <= 12:
            ambiguous = True
            continue
        day, month, year = (first, second, third) if first > 12 else (second, first, third)
        try:
            candidates.append(date(year, month, day))
        except ValueError:
            ambiguous = True
    for match in _DATE_NAMED_RE.finditer(_fold(payload)):
        month = _MONTHS.get(match.group(2))
        if month is None:
            continue
        try:
            candidates.append(date(int(match.group(3)), month, int(match.group(1))))
        except ValueError:
            ambiguous = True
    for match in _DATE_NAMED_EN_RE.finditer(_fold(payload)):
        month = _MONTHS.get(match.group(1))
        if month is None:
            continue
        try:
            candidates.append(date(int(match.group(3)), month, int(match.group(2))))
        except ValueError:
            ambiguous = True
    if len(set(candidates)) > 1:
        return None, True
    if not candidates:
        return None, True
    return candidates[0], ambiguous


def _parse_total_line(line: _Line, folded: str) -> list[_AmountCandidate] | None:
    labels = list(_TOTAL_LABEL_RE.finditer(folded))
    if not labels:
        return None
    candidates: list[_AmountCandidate] = []
    for index, label in enumerate(labels):
        end = labels[index + 1].start() if index + 1 < len(labels) else len(line.text)
        segment = line.text[label.end() : end]
        segment_folded = _fold(segment)
        other_label = _OTHER_AMOUNT_LABEL_RE.search(segment_folded)
        if other_label:
            segment = segment[: other_label.start()]
            segment_folded = segment_folded[: other_label.start()]
        label_context = f"{label.group()} {segment_folded}"
        inclusive = any(word in label_context for word in ("ttc", "including tax", "tax inclusive", "incl tax"))
        exclusive = any(word in label_context for word in ("total ht", "hors taxe", "excluding tax", "tax exclusive", "excl tax"))
        semantics = "including_tax" if inclusive else "excluding_tax" if exclusive else "unspecified"
        rank = 3 if inclusive else 2 if semantics == "unspecified" else 1
        parsed = _monetary_values(segment)
        currencies_present = [item for item in parsed if item[1] is not None]
        if currencies_present:
            parsed = currencies_present
        candidates.extend(
            _AmountCandidate(amount, currency, semantics, rank, line.text, line.page, ambiguous)
            for amount, currency, ambiguous in parsed
        )
    return candidates or None


def _monetary_values(line: str) -> list[tuple[Decimal, str | None, bool]]:
    values: list[tuple[Decimal, str | None, bool]] = []
    for match in _MONEY_RE.finditer(line):
        currency_token = match.group("prefix") or match.group("suffix")
        currency = None if currency_token is None else _normalize_currency(currency_token)
        amount, ambiguous = _parse_decimal(match.group("number"))
        if amount is not None:
            values.append((amount, currency, ambiguous))
    return values


def monetary_values_in_excerpt(excerpt: str) -> list[tuple[Decimal, str | None, bool]]:
    """Return explicitly stated monetary values for source-grounding checks."""
    return _monetary_values(excerpt)


def _normalize_currency(token: str) -> str:
    return {"€": "EUR", "$": "USD", "£": "GBP"}.get(token, token.upper())


def _parse_decimal(raw: str) -> tuple[Decimal | None, bool]:
    value = raw.replace("\u00a0", " ").replace("\u202f", " ").replace("'", "")
    value = re.sub(r"\s+", "", value)
    comma_count, dot_count = value.count(","), value.count(".")
    ambiguous = False
    if comma_count and dot_count:
        decimal_separator = "," if value.rfind(",") > value.rfind(".") else "."
        grouping_separator = "." if decimal_separator == "," else ","
        value = value.replace(grouping_separator, "").replace(decimal_separator, ".")
    elif comma_count or dot_count:
        separator = "," if comma_count else "."
        if value.count(separator) > 1:
            parts = value.split(separator)
            if all(len(part) == 3 for part in parts[1:]):
                value = "".join(parts)
            else:
                return None, True
        else:
            left, right = value.split(separator)
            if len(right) == 3:
                ambiguous = True
                value = f"{left}{right}"
            elif len(right) in {1, 2}:
                value = f"{left}.{right}"
            else:
                return None, True
    try:
        return Decimal(value), ambiguous
    except InvalidOperation:
        return None, True
