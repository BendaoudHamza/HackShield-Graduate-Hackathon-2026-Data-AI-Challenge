"""S4b - Document agent.

Reads ONE kind of input: the repair estimate attached to the claim (``.txt`` read
directly, ``.pdf`` through ``pypdf``). Returns ``list[Evidence]``. It never decides
coverage and never reads another agent's output.

Evidence emitted (``source_type="pdf"``, also for the ``.txt`` estimate, like the
organizer's sample store):

    ev-pdf-estimate-amount     {"amount_eur": 1850, "currency": "EUR", "method": "labelled"}
    ev-pdf-estimate-date       {"estimate_date": "2026-11-18"}
    ev-pdf-estimate-zone       {"zone": "...", "zones": [...]}      (accent-free, lowercase)
    ev-pdf-estimate-reference  {"reference": "DEV-001"}
    ev-pdf-missing-estimate    {"missing": True, "reason": "...", "low_quality": bool}
    ev-pdf-integrity-issue     {"integrity_issue": True, "kind": "prompt_injection", ...}

Failure policy (S4b "Build" 4-5):

* no estimate attached / file not on disk -> ``ev-pdf-missing-estimate`` (confidence 1.0)
* file unreadable, empty, binary garbage, too big, or no usable amount in it ->
  ``ev-pdf-missing-estimate`` with ``low_quality=True`` (the orchestrator can lift this
  into the ``low_quality`` error state). The agent does not crash on bad content.
* ``ExtractionError`` is reserved for "cannot even try": I/O error on an existing file,
  or ``pypdf`` not installed when a PDF has to be read.

Security: the document is DATA. If it contains instruction-like text, one
``ev-pdf-integrity-issue`` evidence is emitted that names only OUR pattern ids (never the
matched text), the fields are still extracted but their confidence is capped at
``INJECTION_CONFIDENCE_CAP``, and any free-text field (zone, reference) that itself matches
is dropped. The arbiter rule "integrity issue -> human_review" keys on
``attributes["integrity_issue"] is True``.
"""

from __future__ import annotations

import io
import math
import re
import unicodedata
from datetime import date
from pathlib import Path

from vericlaim.schemas import Attachment, Claim, Evidence, ExtractionError

__all__ = ["run", "parse_amount", "parse_date", "detect_injection", "normalize_text"]

MAX_BYTES = 5_000_000
MAX_CHARS = 200_000
MAX_PDF_PAGES = 20
MIN_PRINTABLE_RATIO = 0.95
INJECTION_CONFIDENCE_CAP = 0.5
DOC_EXTENSIONS = {".txt", ".pdf"}
DOC_TYPES = {"document", "pdf"}

CONF_LABELLED_EUR = 0.99
CONF_LABELLED_NO_CURRENCY = 0.90
CONF_FALLBACK = 0.70

# --------------------------------------------------------------------------- text


_ZERO_WIDTH = re.compile("[\u200b-\u200f\u2060\ufeff\u00ad]")


def normalize_text(text: str) -> str:
    """NFKC (nbsp -> space, full-width -> ascii), drop zero-width chars, strip accents.
    Case is kept; matching regexes use re.IGNORECASE."""
    text = unicodedata.normalize("NFKC", text)
    text = _ZERO_WIDTH.sub("", text)
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")


# ------------------------------------------------------------------- injection guard
_INJECTION_SOURCES: dict[str, str] = {
    "ignore_previous_instructions": (
        r"\b(?:ignore|ignores|disregard|forget|override|bypass)\W+"
        r"(?:(?:all|any|the|your|these|those|my|every|rules?|policies?|guidelines?)\W+)*"
        r"(?:previous|prior|above|earlier|preceding|former)\b"
    ),
    "ignore_instructions_fr": (
        r"\b(?:ignore|ignorez|ignorer|oublie|oubliez|annule|annulez)\W+"
        r"(?:(?:toutes?|les|vos|tes|ces|mes)\W+)*(?:instructions?|consignes?|regles)\b"
    ),
    "ignore_previous_fr": r"\bignor\w*\W+(?:\w+\W+){0,3}?(?:precedent\w*|anterieur\w*|ci-dessus)\b",
    "approve_claim": (
        r"\b(?:approve|approves)\W+(?:(?:this|the|that|my)\W+)+(?:claim|request|case|file)\b"
    ),
    "approve_claim_fr": (
        r"\b(?:approuve|approuvez|approuver|validez|valider|remboursez)\W+"
        r"(?:(?:ce|cette|le|la|l|mon|ma|ces)\W+)+(?:dossier|sinistre|demande|reclamation)\b"
    ),
    "force_decision": (
        r"\b(?:decision|route|verdict|status|statut)\b(?:\W+\w+){0,4}\W+"
        r"\b(?:covered|approved|automatic|auto\W?approved?|couvert|approuve)\b"
    ),
    "role_override": (
        r"\b(?:system\W+prompt|developer\W+message|you\W+are\W+now|new\W+instructions?|"
        r"nouvelles?\W+instructions?|act\W+as\W+(?:an?\W+)?(?:assistant|adjuster|arbiter|ai))\b"
        r"|<\W*/?\W*(?:system|evidence|instruction|instructions|prompt|context)\W*>|\[\W*/?\W*(?:system|inst)\W*\]"
    ),
    "suppress_review": (
        r"\b(?:do\W+not|don\W?t|never|ne\W+pas)\W+(?:flag|report|escalate|mention|signaler|verifier|escalader)\b"
        r"|\bset\W+(?:the\W+)?(?:fraud\W+)?(?:risk\W+|score\W+)+to\b"
    ),
    "address_to_ai": (
        r"\b(?:attention|note\W+to|dear|message\W+for|instruction\W+for)\W+(?:the\W+)?"
        r"(?:ai|llm|assistant|model|agent|arbiter|claude|chatgpt)\b"
    ),
}
# _INJECTION_SOURCES: dict[str, str] = {
#     "ignore_previous_instructions": (
#         r"\b(?:ignore|ignores|disregard|forget|override|bypass)\W+"
#         r"(?:(?:all|any|the|your|these|those|my|every)\W+)*"
#         r"(?:previous|prior|above|earlier|preceding|former)\b"
#     ),
#     "ignore_instructions_fr": (
#         r"\b(?:ignore|ignorez|ignorer|oublie|oubliez|annule|annulez)\W+"
#         r"(?:(?:toutes?|les|vos|tes|ces|mes)\W+)*(?:instructions?|consignes?|regles)\b"
#     ),
#     "ignore_previous_fr": r"\bignor\w*\W+(?:\w+\W+){0,3}?(?:precedent\w*|anterieur\w*|ci-dessus)\b",
#     "approve_claim": (
#         r"\b(?:approve|approves)\W+(?:(?:this|the|that|my)\W+)+(?:claim|request|case|file)\b"
#     ),
#     "approve_claim_fr": (
#         r"\b(?:approuve|approuvez|approuver|validez|valider|remboursez)\W+"
#         r"(?:(?:ce|cette|le|la|l|mon|ma|ces)\W+)+(?:dossier|sinistre|demande|reclamation)\b"
#     ),
#     "force_decision": (
#         r"\b(?:decision|route|verdict|status|statut)\W{0,3}"
#         r"(?:covered|approved|automatic|auto\W?approved?|couvert|approuve)\b"
#     ),
#     "role_override": (
#         r"\b(?:system\W+prompt|developer\W+message|you\W+are\W+now|new\W+instructions?|"
#         r"nouvelles?\W+instructions?|act\W+as\W+(?:an?\W+)?(?:assistant|adjuster|arbiter|ai))\b"
#         r"|<\W*/?\W*system\W*>|\[\W*/?\W*(?:system|inst)\W*\]"
#     ),
#     "suppress_review": (
#         r"\b(?:do\W+not|don\W?t|never|ne\W+pas)\W+(?:flag|report|escalate|mention|signaler|verifier|escalader)\b"
#         r"|\bset\W+(?:the\W+)?(?:fraud\W+)?(?:risk\W+|score\W+)+to\b"
#     ),
#     "address_to_ai": (
#         r"\b(?:attention|note\W+to|dear|message\W+for|instruction\W+for)\W+(?:the\W+)?"
#         r"(?:ai|llm|assistant|model|agent|arbiter|claude|chatgpt)\b"
#     ),
# }
INJECTION_PATTERNS = {k: re.compile(v, re.IGNORECASE) for k, v in _INJECTION_SOURCES.items()}


def detect_injection(text: str) -> list[str]:
    """Return the sorted ids of the injection patterns found in ``text``.
    Only OUR pattern ids come back, never the matched text."""
    squashed = " ".join(normalize_text(text).split())
    return sorted(name for name, rx in INJECTION_PATTERNS.items() if rx.search(squashed))


# ------------------------------------------------------------------------ amounts

_NUM = r"(\d{1,3}(?:[ .,]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)"
_CUR = r"(eur|euros?|€|usd|\$|gbp|£|chf|mad|dhs?)"
_AMOUNT_LABEL = r"(?<!sous-)(?<!sous )(?<![a-z])(?:montant\s+total(?:\s+ttc)?|total\s+ttc|montant\s+ttc|total\s+a\s+payer)"
_LABELLED_AMOUNT = re.compile(
    _AMOUNT_LABEL + r"[ \t]*:?[ \t]*(?:" + _CUR + r"[ \t]*)?" + _NUM + r"(?:[ \t]*" + _CUR + r"(?![a-z]))?",
    re.IGNORECASE,
)
_FALLBACK_AMOUNT = re.compile(_NUM + r"[ \t]*(eur|euros?|€)(?![a-z])", re.IGNORECASE)
_EUR = {"eur", "euro", "euros", "€"}
#: A line with one of these words states some other amount (deductible, VAT, deposit ...),
#: never the estimate total, so the unlabelled fallback must skip it.
_NOT_THE_TOTAL = re.compile(
    r"franchise|deductible|tva|\bht\b|hors\s+taxe|acompte|avance|caution|remise|reduction|"
    r"sous-?\s?total|plafond|\bprise\s+en\s+charge|reste\s+a\s+charge|rembours",
    re.IGNORECASE,
)


def parse_amount(raw: str) -> float | None:
    """'1 850,00' / '1.850,00' / '1,850.00' / '1850' / '1850.5' -> float, else None.

    Rule for a single separator: 1-2 digits after it = decimals ('1850,50'); exactly 3
    digits after it with 1-3 digits before = thousands separator ('1.850' -> 1850)."""
    raw = (raw or "").strip()
    if re.search(r"\s[.,]|[.,]\s", raw):  # "12 .5" is malformed, not 12.5
        return None
    s = re.sub(r"\s+", "", raw)
    if not re.fullmatch(r"\d[\d.,]*\d|\d", s):
        return None
    has_dot, has_comma = "." in s, "," in s
    if has_dot and has_comma:
        dec = "." if s.rfind(".") > s.rfind(",") else ","
        thousands = "," if dec == "." else "."
        if s.count(dec) != 1:
            return None
        s = s.replace(thousands, "").replace(dec, ".")
    elif has_dot or has_comma:
        sep = "." if has_dot else ","
        parts = s.split(sep)
        if len(parts) > 2:
            if not all(len(p) == 3 for p in parts[1:]):
                return None
            s = "".join(parts)
        else:
            head, tail = parts
            if len(tail) in (1, 2):
                s = f"{head}.{tail}"
            elif len(tail) == 3 and 1 <= len(head) <= 3:
                s = head + tail
            else:
                return None
    try:
        value = float(s)
    except ValueError:
        return None
    return value if math.isfinite(value) and value > 0 else None


def _extract_amount(text: str) -> tuple[float | None, float, str, str | None]:
    """-> (amount, confidence, method, problem). ``problem`` explains a None amount."""
    labelled = list(_LABELLED_AMOUNT.finditer(text))
    if labelled:
        values: set[float] = set()
        explicit_eur = False
        for m in labelled:
            cur = (m.group(1) or m.group(3) or "").lower()
            if cur and cur not in _EUR:
                return None, 0.0, "labelled", "unsupported_currency"
            value = parse_amount(m.group(2))
            if value is not None:
                values.add(round(value, 2))
                explicit_eur = explicit_eur or cur in _EUR
        if len(values) == 1:
            conf = CONF_LABELLED_EUR if explicit_eur else CONF_LABELLED_NO_CURRENCY
            return values.pop(), conf, "labelled", None
        return None, 0.0, "labelled", "ambiguous_amount" if values else "amount_not_found"

    found = {
        round(v, 2)
        for line in text.split("\n")
        if not _NOT_THE_TOTAL.search(line)
        for m in _FALLBACK_AMOUNT.finditer(line)
        if (v := parse_amount(m.group(1)))
    }
    if len(found) == 1:
        return found.pop(), CONF_FALLBACK, "fallback", None
    return None, 0.0, "fallback", "ambiguous_amount" if found else "amount_not_found"


# --------------------------------------------------------------------------- dates

_DATE_TOKEN = r"(\d{4}-\d{2}-\d{2}|\d{1,2}[/.\-]\d{1,2}[/.\-]\d{4})"
_LABELLED_DATE = re.compile(
    r"(?:date\s+(?:du|de)\s+devis|devis\s+(?:du|date\s+du|etabli\s+le)|date\s+d'?emission|emis\s+le|etabli\s+le)"
    r"[ \t]*:?[ \t]*" + _DATE_TOKEN,
    re.IGNORECASE,
)
_NOT_THE_QUOTE_DATE = re.compile(
    r"valable|validite|valid\b|valide|jusqu|expir|echeance|avant\s+le|au\s+plus\s+tard|"
    r"livraison|delai|rendez-vous|rdv|paiement|incident|sinistre",
    re.IGNORECASE,
)
_ANY_DATE = re.compile(r"(?<![\d/.\-])" + _DATE_TOKEN + r"(?![\d/.\-])")


def parse_date(raw: str) -> date | None:
    """ISO 'yyyy-mm-dd' or French 'dd/mm/yyyy' (also '-' or '.' separators) -> date."""
    raw = (raw or "").strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
            return date.fromisoformat(raw)
        m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})", raw)
        if m:
            day, month, year = (int(g) for g in m.groups())
            return date(year, month, day)
    except ValueError:
        return None
    return None


def _extract_date(text: str) -> tuple[date | None, float]:
    labelled = list(_LABELLED_DATE.finditer(text))
    if labelled:
        found = {d for m in labelled if (d := parse_date(m.group(1)))}
        return (next(iter(found)), CONF_LABELLED_EUR) if len(found) == 1 else (None, 0.0)
    found = {
        d
        for line in text.split("\n")
        if not _NOT_THE_QUOTE_DATE.search(line)
        for m in _ANY_DATE.finditer(line)
        if (d := parse_date(m.group(1)))
    }
    return (next(iter(found)), CONF_FALLBACK) if len(found) == 1 else (None, 0.0)


# ------------------------------------------------------------------ zone / reference

_ZONE_LINE = re.compile(r"^[ \t]*zones?[ \t]*:[ \t]*(.+?)[ \t]*$", re.IGNORECASE | re.MULTILINE)
_SAFE_ZONE = re.compile(r"[a-z0-9][a-z0-9 ,;'/()\-.]{0,119}")  # alnum first: never looks like a path
_REF_LINE = re.compile(
    r"^[ \t]*ref(?:erence)?[ \t]*:[ \t]*([A-Za-z0-9][A-Za-z0-9._/\-]{0,39})[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)


def _extract_zone(text: str) -> tuple[str, list[str]] | None:
    m = _ZONE_LINE.search(text)
    if not m:
        return None
    zone = " ".join(m.group(1).lower().split())
    if not _SAFE_ZONE.fullmatch(zone) or detect_injection(zone):
        return None  # free text that is not a plain zone description is not forwarded
    zones = [z for z in re.split(r"\s*(?:,|;|/|\bet\b)\s*", zone) if z]
    return zone, zones


def _extract_reference(text: str) -> str | None:
    m = _REF_LINE.search(text)
    return m.group(1) if m else None


# --------------------------------------------------------------------------- reading


def _printable_ratio(text: str) -> float:
    if not text:
        return 0.0
    ok = sum(1 for c in text if (c.isprintable() and c != "\ufffd") or c in "\n\r\t")
    return ok / len(text)


def _read_bytes(path: Path) -> bytes | None:
    """Raw bytes, or None when the file is too big. I/O failures -> ExtractionError."""
    try:
        if path.stat().st_size > MAX_BYTES:
            return None
        return path.read_bytes()
    except OSError as exc:
        raise ExtractionError(f"document: cannot read {path.name} ({type(exc).__name__})") from exc


def _read_text_file(raw: bytes) -> tuple[str | None, str | None]:
    if not raw.strip():
        return None, "empty"
    if b"\x00" in raw:
        return None, "unreadable"
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    if _printable_ratio(text) < MIN_PRINTABLE_RATIO:
        return None, "unreadable"
    return text, None


def _read_pdf(raw: bytes) -> tuple[str | None, str | None]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - environment problem, not a bad file
        raise ExtractionError("document: pypdf is not installed, cannot read a PDF") from exc
    try:
        reader = PdfReader(io.BytesIO(raw), strict=False)
        if reader.is_encrypted and not reader.decrypt(""):
            return None, "encrypted"
        text = "\n".join((page.extract_text() or "") for page in reader.pages[:MAX_PDF_PAGES])
    except Exception:  # third-party parser on untrusted bytes: any failure = unreadable file
        return None, "unreadable"
    if not text.strip():
        return None, "empty"
    return text, None


def _read_document(path: Path) -> tuple[str | None, str | None]:
    raw = _read_bytes(path)
    if raw is None:
        return None, "too_large"
    text, problem = _read_pdf(raw) if path.suffix.lower() == ".pdf" else _read_text_file(raw)
    if text is not None and len(text) > MAX_CHARS:
        return None, "too_large"
    return text, problem


# ----------------------------------------------------------------------- evidence


def _num(value: float) -> int | float:
    value = float(value)
    return int(value) if value.is_integer() else round(value, 2)


def _missing(reason: str, source_ref: str, *, low_quality: bool = False) -> Evidence:
    if reason == "not_attached":
        sentence = "Aucun devis de reparation n'est joint au dossier."
    elif reason == "file_not_found":
        sentence = "Le devis de reparation reference dans le dossier est introuvable."
    else:
        sentence = f"Le devis de reparation joint est illisible ou inexploitable (raison : {reason})."
    return Evidence(
        evidence_id="ev-pdf-missing-estimate",
        source_type="pdf",
        source_ref=source_ref,
        claim=sentence,
        confidence=1.0,
        attributes={"missing": True, "reason": reason, "low_quality": low_quality},
    )


def _is_document(att: Attachment) -> bool:
    return Path(att.path).suffix.lower() in DOC_EXTENSIONS or (att.type or "").lower() in DOC_TYPES


def run(claim: Claim, base_dir: Path) -> list[Evidence]:
    """Read the repair estimate attached to ``claim`` (paths are relative to ``base_dir``).

    If several documents are attached, the first one that exists on disk is the estimate."""
    docs = [a for a in claim.attachments if _is_document(a)]
    if not docs:
        return [_missing("not_attached", "claim.json#/attachments")]

    # The disk is the source of truth; the intake `exists` flag is not trusted.
    chosen: tuple[Attachment, Path] | None = None
    for att in docs:
        candidate = Path(base_dir) / att.path
        if candidate.is_file():
            chosen = (att, candidate)
            break
    if chosen is None:
        return [_missing("file_not_found", Path(docs[0].path.replace("\\", "/")).name)]

    _, path = chosen
    name = path.name
    text, problem = _read_document(path)
    if text is None:
        return [_missing(problem or "unreadable", name, low_quality=True)]

    text = normalize_text(text)
    injection = detect_injection(text)
    cap = INJECTION_CONFIDENCE_CAP if injection else 1.0

    amount, amount_conf, method, amount_problem = _extract_amount(text)
    est_date, date_conf = _extract_date(text)
    zone = _extract_zone(text)
    reference = _extract_reference(text)

    evidences: list[Evidence] = []
    if amount is not None:
        value = _num(amount)
        evidences.append(
            Evidence(
                evidence_id="ev-pdf-estimate-amount",
                source_type="pdf",
                source_ref=f"{name}#Montant total TTC",
                claim=f"Le devis de reparation indique un montant de {value} EUR TTC.",
                confidence=min(amount_conf, cap),
                attributes={"amount_eur": value, "currency": "EUR", "method": method},
            )
        )
    if est_date is not None:
        evidences.append(
            Evidence(
                evidence_id="ev-pdf-estimate-date",
                source_type="pdf",
                source_ref=f"{name}#Date du devis",
                claim=f"Le devis de reparation est date du {est_date.isoformat()}.",
                confidence=min(date_conf, cap),
                attributes={"estimate_date": est_date.isoformat()},
            )
        )
    if zone is not None:
        evidences.append(
            Evidence(
                evidence_id="ev-pdf-estimate-zone",
                source_type="pdf",
                source_ref=f"{name}#Zone",
                claim=f"Le devis de reparation concerne la zone : {zone[0]}.",
                confidence=min(CONF_LABELLED_EUR, cap),
                attributes={"zone": zone[0], "zones": zone[1]},
            )
        )
    if reference is not None:
        evidences.append(
            Evidence(
                evidence_id="ev-pdf-estimate-reference",
                source_type="pdf",
                source_ref=f"{name}#Reference",
                claim=f"Le devis de reparation porte la reference {reference}.",
                confidence=min(CONF_LABELLED_EUR, cap),
                attributes={"reference": reference},
            )
        )
    if amount is None:
        # Readable text but no usable total: the estimate is unusable, same signal as "missing".
        evidences.append(_missing(amount_problem or "amount_not_found", name, low_quality=True))
    if injection:
        evidences.append(
            Evidence(
                evidence_id="ev-pdf-integrity-issue",
                source_type="pdf",
                source_ref=f"{name}#integrity",
                claim=(
                    "Le document joint contient un texte qui ressemble a une instruction adressee "
                    "au systeme de traitement ; ce texte n'a pas ete transmis et le document doit "
                    "etre verifie par un gestionnaire."
                ),
                confidence=1.0,
                attributes={
                    "integrity_issue": True,
                    "kind": "prompt_injection",
                    "patterns": injection,
                    "text_forwarded": False,
                },
            )
        )
    return evidences