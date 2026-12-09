"""Agent documents (modalite 3 : devis de reparation .txt / .pdf).

Extraction deterministe (regex, pypdf) du montant, de la date et de la zone.
Sortie : preuves `source_type="pdf"` ou etat `extraction_failed`.
"""
# A implementer : analyze_document(path: Path) -> list[Evidence]
