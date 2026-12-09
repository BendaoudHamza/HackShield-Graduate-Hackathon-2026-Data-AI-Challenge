"""Arbitre aveugle (F6, regle N2).

Ne recoit QUE l'EvidenceStore valide (et la police), jamais les pieces brutes.
Rend covered / not_covered / undetermined et la route
automatic / human_review / fraud_review, en citant des evidence_id existants.
"""
# A implementer : decide(store: EvidenceStore) -> Decision
