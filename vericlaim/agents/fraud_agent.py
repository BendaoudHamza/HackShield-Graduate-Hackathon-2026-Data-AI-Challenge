"""Agregateur de fraude (F5).

Score = combinaison ponderee de signaux explicables, chacun relie a des preuves :
devis date avant le sinistre, ecart montant declare / devis, description
incoherente avec l'image, piece manquante, police recente.
Un score n'est jamais une preuve de fraude (clause C-04).
"""
# A implementer : score_fraud(store: EvidenceStore) -> Fraud
