from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
from typing import Annotated, Self

from pydantic import Field, model_validator
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from ..models import Identifier, Model, Text

Money = Annotated[Decimal, Field(ge=0, max_digits=16, decimal_places=2)]


class Schedule(Model):
    policy_id: Identifier
    product: Text
    effective_from: date
    effective_to: date
    coverage: list[Text]
    deductible_eur: Money
    limit_eur: Money | None = None

    @model_validator(mode="after")
    def ordered_dates(self) -> Self:
        if self.effective_from > self.effective_to:
            raise ValueError("invalid_policy_dates")
        return self


@dataclass(frozen=True)
class Clause:
    clause_id: str
    text: str
    source_ref: str


HEADER = re.compile(r"^[ \t]*(?:#{1,6}\s+)?(?:Clause\s+)?([A-Za-z]+-\d+[A-Za-z0-9.-]*)(?=\s|:|$)", re.I)


def parse_contract(filename: str, raw: bytes) -> tuple[list[Clause], str]:
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        try:
            reader = PdfReader(BytesIO(raw))
            pages = [page.extract_text() for page in reader.pages]
        except (PyPdfError, ValueError, OSError, KeyError) as exc:
            raise ValueError("invalid_pdf") from exc
        if not pages or any(not page.strip() for page in pages):
            raise ValueError("contract_page_requires_ocr")
    elif ext in {".md", ".txt"}:
        pages = [raw.decode("utf-8-sig")]
    else:
        raise ValueError("unsupported_contract_format")

    locations = []
    lines = []
    starts = []
    ids = set()
    for page, content in enumerate(pages, 1):
        for number, line in enumerate(content.splitlines(keepends=True), 1):
            match = HEADER.match(line)
            if match:
                cid = match[1]
                if cid.casefold() in ids:
                    raise ValueError("duplicate_clause_id")
                ids.add(cid.casefold())
                starts.append((len(lines), cid))
            locations.append((page, number))
            lines.append(line)
        if lines and not lines[-1].endswith(("\r", "\n")):
            lines[-1] += "\n"
    if not starts:
        raise ValueError("no_identified_clauses")
    clauses = []
    for i, (start, cid) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else len(lines)
        while end > start + 1 and not lines[end - 1].strip():
            end -= 1
        p1, l1 = locations[start]
        p2, l2 = locations[end - 1]
        locator = f"page={p1}&line={l1}&end_page={p2}&end_line={l2}" if ext == ".pdf" else f"L{l1}-L{l2}"
        clauses.append(Clause(cid, "".join(lines[start:end]).rstrip("\r\n"), f"{filename}#{locator}"))
    # Include preambles and all clauses so an extra endorsement invalidates automatic rules.
    canonical = " ".join(re.sub(r"(?m)^#{1,6}[ \t]+", "", "".join(lines)).split())
    return clauses, sha256(canonical.encode()).hexdigest()
