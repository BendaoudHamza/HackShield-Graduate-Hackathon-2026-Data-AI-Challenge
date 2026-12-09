"""Validateur de citations (regles N3, N4).

Rejette toute Decision qui cite un evidence_id absent de l'EvidenceStore
ou une clause absente du contrat -> etat `citation_invalid`, journalise,
puis regeneration.
"""
# A implementer : validate_citations(decision, store, clause_ids) -> list[str]
