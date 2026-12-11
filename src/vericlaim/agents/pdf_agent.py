from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from vericlaim.intelligence.ocr import extract_document
from vericlaim.utils.amounts import parse_amount


class PDFAgent:
    """Extract document text and deterministic, source-grounded estimate fields."""

    _PATTERNS = {
        "document_reference": [r"(?im)^\s*(?:Reference|Référence)\s*:\s*(.+?)\s*$"],
        "vehicle_reference": [r"(?im)^\s*(?:Vehicule|Véhicule)\s*:\s*(.+?)\s*$"],
        "repair_zone": [r"(?im)^\s*(?:Zone|Zones?)\s*:\s*(.+?)\s*$"],
        "total_amount_eur": [r"(?im)^\s*(?:Montant total(?: TTC)?|Total(?: TTC)?)\s*:\s*([0-9][0-9 .,\u00a0\u202f]*[0-9])\s*(?:EUR|€)"],
        "estimate_date": [r"(?im)^\s*(?:Date du devis|Date de l'estimation)\s*:\s*(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})\s*$"],
    }

    @staticmethod
    def _amount(raw: str) -> int | float:
        return parse_amount(raw)

    def _extract_fields(self, pages: list[dict[str, Any]], document: str) -> dict[str, Any]:
        fields: dict[str, Any] = {}
        full_text = "\n".join(page.get("text", "") for page in pages)

        def find(patterns: list[str]):
            for page in pages:
                page_text = page.get("text", "")
                for pattern in patterns:
                    match = re.search(pattern, page_text)
                    if match:
                        return match, int(page.get("page", 1))
            return None, None

        for name, patterns in self._PATTERNS.items():
            match, page_number = find(patterns)
            if not match:
                fields[name] = {"value": None, "status": "missing", "source_ref": None}
                continue
            raw_value = match.group(1).strip()
            source_ref = f"{document}#page={page_number}:text={raw_value}"
            try:
                value: Any = self._amount(raw_value) if name == "total_amount_eur" else raw_value
                fields[name] = {"value": value, "status": "extracted", "source_ref": source_ref,
                                "page": page_number, "extraction_method": "deterministic_regex"}
            except (ValueError, TypeError):
                fields[name] = {"value": raw_value, "status": "invalid", "source_ref": source_ref,
                                "page": page_number}

        for name, pattern, label in (
            ("currency", r"(?i)\bEUR\b|€", "currency"),
            ("tax_status", r"(?i)\bTTC\b", "TTC"),
        ):
            found_page = next((int(p.get("page", 1)) for p in pages if re.search(pattern, p.get("text", ""))), None)
            value = ("EUR" if name == "currency" else "TTC") if found_page is not None else None
            fields[name] = {"value": value, "status": "extracted" if value else "missing",
                            "source_ref": f"{document}#page={found_page}:{label}" if found_page else None,
                            "page": found_page}
        return fields

    def run(self, path: str | Path, *, enable_ocr: bool = True) -> dict[str, Any]:
        result = extract_document(path, enable_ocr=enable_ocr)
        if result.get("status") not in {"success", "low_quality"}:
            return result
        result["extracted_fields"] = self._extract_fields(result.get("pages", []), result.get("document", Path(path).name))
        result["document_type"] = "repair_estimate" if result["extracted_fields"].get("total_amount_eur", {}).get("status") == "extracted" else "unknown"
        return result