"""Backend d'extraction PDF numérique basé sur ``pypdf`` avec extraction page par page.

Important : ``pypdf`` est un moteur d'extraction de texte PDF natif, pas un moteur OCR.
Les PDF scannés sans texte extractible suffisant sont retournés avec le statut
``scanned_ocr_required`` sauf si un ``OCRBackend`` explicite est fourni et réussit.
"""

from __future__ import annotations

import io
import re
from datetime import date
from pathlib import Path
from typing import Any

import pypdf
from pypdf import PdfReader
from pypdf.errors import PdfReadError, PdfStreamError

from vericlaim.agents.pdf_analysis.document_backend import (
    _ISO_DATE_RE,
    _REQUIRED_ESTIMATE_FIELDS,
    _extract_native_pdf_text,
    _extract_pipe_tables,
    _normalize_key,
)
from vericlaim.agents.pdf_analysis.interfaces import OCRBackend
from vericlaim.agents.pdf_analysis.models import (
    PDFAnalysisConfig,
    PDFAnalysisOutput,
    PDFDocumentType,
    PDFExtractedField,
    PDFExtractionStatus,
    PDFPageReference,
    PDFTable,
)

# Accepte les montants simples ou avec séparateur de milliers (espace) et devise EUR/€.
_FLEXIBLE_AMOUNT_RE = re.compile(
    r"^\s*([0-9]{1,3}(?:[ \u00a0][0-9]{3})+|[0-9]+)(?:[.,]([0-9]{1,2}))?\s*(?:EUR|€)?\s*$",
    re.IGNORECASE,
)
_ALIGNED_COL_SPLIT_RE = re.compile(r"\t+|\s{2,}")

_FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "reference": (
        "reference",
        "ref",
        "estimate reference",
        "numero de devis",
        "n devis",
        "no devis",
    ),
    "vehicle_model": ("vehicule", "vehicle", "vehicle model"),
    "damaged_zone": ("zone", "damaged zone", "zone endommagee"),
    "amount_eur": (
        "montant total ttc",
        "montant ttc",
        "montant",
        "total amount ttc",
        "total amount",
        "total ttc",
        "estimated amount",
        "amount eur",
        "amount",
    ),
    "estimate_date": ("date du devis", "estimate date", "date de devis"),
    "policy_id": ("police", "policy id", "policy"),
    "repair_description": ("description", "repair description"),
}


def _parse_amount_value(raw_val: str) -> float | None:
    match = _FLEXIBLE_AMOUNT_RE.match(raw_val.strip())
    if not match:
        return None
    int_part = match.group(1).replace(" ", "").replace("\u00a0", "")
    dec_part = match.group(2)
    number_str = f"{int_part}.{dec_part}" if dec_part is not None else int_part
    return float(number_str)


def _extract_aligned_tables(text: str, *, page_number: int) -> list[PDFTable]:
    """Détecte les tableaux simples alignés par colonnes multiples (espaces/tabulations)."""
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    tables: list[PDFTable] = []
    block: list[list[str]] = []

    def _flush() -> None:
        if len(block) >= 2:
            col_count = len(block[0])
            if col_count >= 2 and all(len(r) == col_count for r in block):
                tables.append(
                    PDFTable(
                        page_number=page_number,
                        headers=block[0],
                        rows=block[1:],
                    )
                )
        block.clear()

    for line in lines:
        if ":" in line and not "\t" in line:
            _flush()
            continue
        cells = [cell.strip() for cell in _ALIGNED_COL_SPLIT_RE.split(line.strip()) if cell.strip()]
        if len(cells) >= 2:
            if block and len(cells) != len(block[0]):
                _flush()
            block.append(cells)
        else:
            _flush()
    _flush()
    return tables


def _extract_tables_for_page(text: str, *, page_number: int) -> list[PDFTable]:
    pipe_tables = _extract_pipe_tables(text, page_number=page_number)
    if pipe_tables:
        return pipe_tables
    return _extract_aligned_tables(text, page_number=page_number)


def _is_minimal_xrefless_stub(raw: bytes, error_message: str) -> bool:
    """Identifie les fixtures PDF synthétiques minimales sans table xref."""
    return (
        "startxref" in error_message.lower()
        and raw.startswith(b"%PDF-")
        and b"/Type" in raw
        and b"/Page" in raw
        and b"endobj" in raw
        and b"%%EOF" in raw
    )


class PyPDFDocumentBackend:
    """Backend d'extraction PDF numérique ``pypdf`` (page par page) + devis ``.txt``."""

    parser_name: str = "vericlaim-pypdf-document-parser"
    parser_version: str = f"1.0.0/pypdf-{pypdf.__version__}"

    def __init__(
        self,
        config: PDFAnalysisConfig | None = None,
        *,
        allow_minimal_xrefless_fallback: bool = True,
    ) -> None:
        self._config = config or PDFAnalysisConfig()
        self._allow_minimal_xrefless_fallback = allow_minimal_xrefless_fallback

    def supports_extension(self, extension: str) -> bool:
        return extension.lower() in {".pdf", ".txt"}

    def analyze(
        self,
        document_path: Path,
        *,
        source_ref: str,
        ocr_backend: OCRBackend | None = None,
    ) -> PDFAnalysisOutput:
        ext = document_path.suffix.lower()
        try:
            raw = document_path.read_bytes()
        except OSError as exc:
            return PDFAnalysisOutput(
                source_ref=source_ref,
                confidence=0.0,
                status="failed",
                errors=[f"Document illisible : {exc}"],
                parser_name=self.parser_name,
                parser_version=self.parser_version,
            )

        if not raw.strip():
            return PDFAnalysisOutput(
                source_ref=source_ref,
                confidence=0.0,
                status="empty",
                errors=["Document vide."],
                parser_name=self.parser_name,
                parser_version=self.parser_version,
                extraction_metadata={"document_format": "pdf" if ext == ".pdf" else "text"},
            )

        if ext == ".txt":
            return self._analyze_text_bytes(raw, source_ref=source_ref)

        if ext == ".pdf":
            return self._analyze_pdf_bytes(
                raw,
                document_path,
                source_ref=source_ref,
                ocr_backend=ocr_backend,
            )

        return PDFAnalysisOutput(
            source_ref=source_ref,
            confidence=0.0,
            status="unsupported",
            errors=[f"Extension documentaire non supportée : {ext or 'aucune'}"],
            parser_name=self.parser_name,
            parser_version=self.parser_version,
            extraction_metadata={"extension": ext},
        )

    def _analyze_text_bytes(self, raw: bytes, *, source_ref: str) -> PDFAnalysisOutput:
        if b"\x00" in raw:
            return PDFAnalysisOutput(
                source_ref=source_ref,
                confidence=0.0,
                status="failed",
                errors=["Le document texte contient des octets binaires nuls."],
                parser_name=self.parser_name,
                parser_version=self.parser_version,
                extraction_metadata={"document_format": "text"},
            )
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            return PDFAnalysisOutput(
                source_ref=source_ref,
                confidence=0.0,
                status="failed",
                errors=[f"Encodage UTF-8 invalide : {exc}"],
                parser_name=self.parser_name,
                parser_version=self.parser_version,
                extraction_metadata={"document_format": "text"},
            )

        return self._parse_page_texts(
            page_texts=[(1, text)],
            source_ref=source_ref,
            doc_format="text",
            page_references=[
                PDFPageReference(
                    page_number=1,
                    section="full_text",
                    source_ref=f"{source_ref}#page=1",
                )
            ],
            base_confidence=0.99,
            is_scanned=False,
            ocr_applied=False,
            include_page_in_field_ref=False,
            extra_metadata={"extraction_engine": "utf8_text", "page_count": 1},
        )

    def _analyze_pdf_bytes(
        self,
        raw: bytes,
        pdf_path: Path,
        *,
        source_ref: str,
        ocr_backend: OCRBackend | None,
    ) -> PDFAnalysisOutput:
        if not raw.startswith(b"%PDF-"):
            return PDFAnalysisOutput(
                source_ref=source_ref,
                confidence=0.0,
                status="failed",
                errors=["PDF invalide : en-tête %PDF- absent."],
                parser_name=self.parser_name,
                parser_version=self.parser_version,
                extraction_metadata={"document_format": "pdf"},
            )

        extraction_engine = "pypdf"
        page_texts: list[tuple[int, str]] = []
        page_refs: list[PDFPageReference] = []

        try:
            reader = PdfReader(io.BytesIO(raw), strict=False)
            if reader.is_encrypted:
                return PDFAnalysisOutput(
                    source_ref=source_ref,
                    document_type="unknown",
                    extracted_fields=[],
                    confidence=0.0,
                    status="failed",
                    errors=[
                        "PDF chiffré ou protégé par mot de passe : extraction impossible sans déchiffrement."
                    ],
                    parser_name=self.parser_name,
                    parser_version=self.parser_version,
                    extraction_metadata={
                        "document_format": "pdf",
                        "is_encrypted": True,
                        "extraction_engine": "pypdf",
                    },
                )

            if len(reader.pages) == 0:
                return PDFAnalysisOutput(
                    source_ref=source_ref,
                    document_type="unknown",
                    extracted_fields=[],
                    confidence=0.0,
                    status="empty",
                    errors=["Le document PDF ne contient aucune page."],
                    parser_name=self.parser_name,
                    parser_version=self.parser_version,
                    extraction_metadata={
                        "document_format": "pdf",
                        "page_count": 0,
                        "extraction_engine": "pypdf",
                    },
                )

            for idx, page in enumerate(reader.pages, start=1):
                extracted_page_text = page.extract_text() or ""
                page_texts.append((idx, extracted_page_text))
                page_refs.append(
                    PDFPageReference(
                        page_number=idx,
                        section=f"page_{idx}",
                        source_ref=f"{source_ref}#page={idx}",
                    )
                )
        except (PdfReadError, PdfStreamError, ValueError, KeyError, IndexError, OSError) as exc:
            err_msg = str(exc)
            if self._allow_minimal_xrefless_fallback and _is_minimal_xrefless_stub(raw, err_msg):
                extraction_engine = "minimal_pdf_fallback"
                fallback_text, fallback_pages = _extract_native_pdf_text(raw)
                page_texts = [(1, fallback_text)]
                page_refs = [
                    PDFPageReference(
                        page_number=p,
                        section=f"page_{p}",
                        source_ref=f"{source_ref}#page={p}",
                    )
                    for p in range(1, fallback_pages + 1)
                ]
            else:
                return PDFAnalysisOutput(
                    source_ref=source_ref,
                    document_type="unknown",
                    extracted_fields=[],
                    confidence=0.0,
                    status="failed",
                    errors=[f"PDF corrompu ou illisible par pypdf : {err_msg}"],
                    parser_name=self.parser_name,
                    parser_version=self.parser_version,
                    extraction_metadata={
                        "document_format": "pdf",
                        "extraction_engine": "pypdf",
                    },
                )

        page_count = len(page_refs)
        combined_text = "\n".join(text for _, text in page_texts)
        alnum_chars = sum(1 for ch in combined_text if ch.isalnum())
        pages_with_text = [p for p, text in page_texts if any(ch.isalnum() for ch in text)]

        if alnum_chars < self._config.min_text_chars_for_native_pdf:
            if ocr_backend is not None and self._config.enable_ocr_fallback:
                try:
                    ocr_text, ocr_pages, ocr_conf = ocr_backend.extract_text(pdf_path)
                except Exception as exc:  # noqa: BLE001 — ne jamais marquer ocr_applied=True en cas d'échec
                    return PDFAnalysisOutput(
                        source_ref=source_ref,
                        document_type="unknown",
                        extracted_fields=[],
                        page_references=page_refs,
                        is_scanned=True,
                        ocr_applied=False,
                        confidence=0.0,
                        status="scanned_ocr_required",
                        warnings=[
                            "Document PDF sans texte natif suffisant ; l'exécution OCR a échoué."
                        ],
                        errors=[f"Échec OCR ({ocr_backend.ocr_name}) : {exc}"],
                        parser_name=self.parser_name,
                        parser_version=self.parser_version,
                        extraction_metadata={
                            "document_format": "pdf",
                            "page_count": page_count,
                            "native_alnum_chars": alnum_chars,
                            "extraction_engine": extraction_engine,
                            "ocr_attempted": True,
                            "ocr_backend": ocr_backend.ocr_name,
                        },
                    )

                if not ocr_text.strip():
                    return PDFAnalysisOutput(
                        source_ref=source_ref,
                        is_scanned=True,
                        ocr_applied=True,
                        confidence=0.0,
                        status="empty",
                        page_references=ocr_pages or page_refs,
                        warnings=["Aucun texte détecté même après OCR."],
                        parser_name=f"{self.parser_name}+{ocr_backend.ocr_name}",
                        parser_version=ocr_backend.ocr_version,
                        extraction_metadata={
                            "document_format": "pdf",
                            "page_count": page_count,
                            "native_alnum_chars": alnum_chars,
                            "extraction_engine": f"{extraction_engine}+{ocr_backend.ocr_name}",
                        },
                    )

                raw_ocr_refs = ocr_pages or [
                    PDFPageReference(
                        page_number=1,
                        section="ocr",
                        source_ref=f"{source_ref}#page=1",
                    )
                ]
                ocr_page_refs = [
                    PDFPageReference(
                        page_number=ref.page_number,
                        section=ref.section or "ocr",
                        source_ref=f"{source_ref}#page={ref.page_number}",
                    )
                    for ref in raw_ocr_refs
                ]
                return self._parse_page_texts(
                    page_texts=[(ocr_page_refs[0].page_number, ocr_text)],
                    source_ref=source_ref,
                    doc_format="pdf",
                    page_references=ocr_page_refs,
                    base_confidence=ocr_conf,
                    is_scanned=True,
                    ocr_applied=True,
                    include_page_in_field_ref=True,
                    parser_override=(
                        f"{self.parser_name}+{ocr_backend.ocr_name}",
                        ocr_backend.ocr_version,
                    ),
                    extra_metadata={
                        "page_count": page_count,
                        "native_alnum_chars": alnum_chars,
                        "extraction_engine": f"{extraction_engine}+{ocr_backend.ocr_name}",
                        "ocr_text_chars": len(ocr_text.strip()),
                        "ocr_text_preview": ocr_text.strip()[:500],
                    },
                )

            return PDFAnalysisOutput(
                source_ref=source_ref,
                document_type="unknown",
                page_references=page_refs,
                is_scanned=True,
                ocr_applied=False,
                confidence=0.0,
                status="scanned_ocr_required",
                warnings=[
                    "Document PDF scanné ou sans texte natif suffisant : OCR requis pour extraire les champs."
                ],
                parser_name=self.parser_name,
                parser_version=self.parser_version,
                extraction_metadata={
                    "document_format": "pdf",
                    "page_count": page_count,
                    "native_alnum_chars": alnum_chars,
                    "pages_with_text": pages_with_text,
                    "extraction_engine": extraction_engine,
                },
            )

        return self._parse_page_texts(
            page_texts=page_texts,
            source_ref=source_ref,
            doc_format="pdf",
            page_references=page_refs,
            base_confidence=0.95,
            is_scanned=False,
            ocr_applied=False,
            include_page_in_field_ref=True,
            extra_metadata={
                "page_count": page_count,
                "native_alnum_chars": alnum_chars,
                "pages_with_text": pages_with_text,
                "extraction_engine": extraction_engine,
            },
        )

    def _parse_page_texts(
        self,
        *,
        page_texts: list[tuple[int, str]],
        source_ref: str,
        doc_format: str,
        page_references: list[PDFPageReference],
        base_confidence: float,
        is_scanned: bool,
        ocr_applied: bool,
        include_page_in_field_ref: bool,
        parser_override: tuple[str, str] | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> PDFAnalysisOutput:
        # Stocke la première occurrence (raw_key, val, page_number) pour chaque clé normalisée
        raw_pairs: dict[str, tuple[str, str, int]] = {}
        tables: list[PDFTable] = []

        for page_num, page_text in page_texts:
            for line in page_text.splitlines():
                if ":" not in line:
                    continue
                raw_key, _, val = line.partition(":")
                norm_k = _normalize_key(raw_key)
                if norm_k and val.strip():
                    raw_pairs.setdefault(norm_k, (raw_key.strip(), val.strip(), page_num))
            tables.extend(_extract_tables_for_page(page_text, page_number=page_num))

        def _field_source_ref(raw_k: str, page_num: int) -> str:
            if include_page_in_field_ref:
                return f"{source_ref}#page={page_num}/{raw_k}"
            return f"{source_ref}#{raw_k}"

        def _lookup(field_name: str) -> tuple[str, str, int] | None:
            for alias in _FIELD_ALIASES[field_name]:
                if alias in raw_pairs:
                    return raw_pairs[alias]
            return None

        extracted: list[PDFExtractedField] = []
        warnings: list[str] = []
        errors: list[str] = []
        missing_fields: list[str] = []

        ref_entry = _lookup("reference")
        if ref_entry is not None:
            raw_k, val, page_num = ref_entry
            extracted.append(
                PDFExtractedField(
                    field_name="reference",
                    value=val,
                    confidence=base_confidence,
                    page_number=page_num,
                    source_ref=_field_source_ref(raw_k, page_num),
                    raw_text=val,
                )
            )
        else:
            missing_fields.append("reference")

        veh_entry = _lookup("vehicle_model")
        if veh_entry is not None:
            raw_k, val, page_num = veh_entry
            extracted.append(
                PDFExtractedField(
                    field_name="vehicle_model",
                    value=val,
                    confidence=base_confidence,
                    page_number=page_num,
                    source_ref=_field_source_ref(raw_k, page_num),
                    raw_text=val,
                )
            )

        zone_entry = _lookup("damaged_zone")
        if zone_entry is not None:
            raw_k, val, page_num = zone_entry
            extracted.append(
                PDFExtractedField(
                    field_name="damaged_zone",
                    value=val,
                    confidence=base_confidence,
                    page_number=page_num,
                    source_ref=_field_source_ref(raw_k, page_num),
                    raw_text=val,
                )
            )
        else:
            missing_fields.append("damaged_zone")

        amount_entry = _lookup("amount_eur")
        if amount_entry is not None:
            raw_k, val, page_num = amount_entry
            amount = _parse_amount_value(val)
            if amount is None:
                errors.append(f"Montant malformé ({val!r}).")
            elif amount <= 0:
                errors.append("Le montant du devis doit être strictement positif.")
            else:
                extracted.append(
                    PDFExtractedField(
                        field_name="amount_eur",
                        value=amount,
                        confidence=base_confidence,
                        page_number=page_num,
                        source_ref=_field_source_ref(raw_k, page_num),
                        raw_text=val,
                    )
                )
        else:
            missing_fields.append("amount_eur")

        date_entry = _lookup("estimate_date")
        if date_entry is not None:
            raw_k, val, page_num = date_entry
            if not _ISO_DATE_RE.match(val):
                errors.append(f"Date de devis non ISO YYYY-MM-DD ({val!r}).")
            else:
                try:
                    est_d = date.fromisoformat(val)
                    extracted.append(
                        PDFExtractedField(
                            field_name="estimate_date",
                            value=est_d.isoformat(),
                            confidence=base_confidence,
                            page_number=page_num,
                            source_ref=_field_source_ref(raw_k, page_num),
                            raw_text=val,
                        )
                    )
                except ValueError:
                    errors.append(f"Date calendaire invalide ({val!r}).")
        else:
            missing_fields.append("estimate_date")

        for extra_field in ("policy_id", "repair_description"):
            extra_entry = _lookup(extra_field)
            if extra_entry is not None:
                raw_k, val, page_num = extra_entry
                extracted.append(
                    PDFExtractedField(
                        field_name=extra_field,
                        value=val,
                        confidence=base_confidence,
                        page_number=page_num,
                        source_ref=_field_source_ref(raw_k, page_num),
                        raw_text=val,
                    )
                )

        doc_type: PDFDocumentType = (
            "repair_estimate"
            if any(f.field_name in _REQUIRED_ESTIMATE_FIELDS for f in extracted)
            else "unknown"
        )
        parser_name, parser_version = parser_override or (self.parser_name, self.parser_version)
        metadata: dict[str, Any] = {
            "document_format": doc_format,
            **(extra_metadata or {}),
        }

        if errors and not extracted:
            return PDFAnalysisOutput(
                source_ref=source_ref,
                document_type=doc_type,
                extracted_fields=[],
                missing_fields=missing_fields,
                tables=tables,
                page_references=page_references,
                is_scanned=is_scanned,
                ocr_applied=ocr_applied,
                confidence=0.0,
                status="failed",
                warnings=warnings,
                errors=errors,
                parser_name=parser_name,
                parser_version=parser_version,
                extraction_metadata=metadata,
            )

        if not extracted:
            return PDFAnalysisOutput(
                source_ref=source_ref,
                document_type="unknown",
                extracted_fields=[],
                missing_fields=missing_fields,
                tables=tables,
                page_references=page_references,
                is_scanned=is_scanned,
                ocr_applied=ocr_applied,
                confidence=0.0,
                status="failed",
                warnings=warnings,
                errors=["Aucun champ structuré exploitable n'a pu être extrait du document."],
                parser_name=parser_name,
                parser_version=parser_version,
                extraction_metadata=metadata,
            )

        status: PDFExtractionStatus
        if missing_fields or errors:
            status = "partial"
            warnings.append(
                f"Champs manquants ou non valides : {', '.join(missing_fields or errors)}."
            )
        elif ocr_applied:
            status = "ocr_extracted"
        else:
            status = "extracted"

        return PDFAnalysisOutput(
            source_ref=source_ref,
            document_type=doc_type,
            extracted_fields=extracted,
            missing_fields=missing_fields,
            tables=tables,
            page_references=page_references,
            is_scanned=is_scanned,
            ocr_applied=ocr_applied,
            confidence=base_confidence,
            status=status,
            warnings=warnings,
            errors=errors,
            parser_name=parser_name,
            parser_version=parser_version,
            extraction_metadata=metadata,
        )
