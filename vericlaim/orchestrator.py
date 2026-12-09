"""Orchestrateur deterministe (regle N6 : le coordinateur est du code).

Ordre fixe : intake -> form / image / document (en parallele possible)
-> EvidenceStore -> contrat + fraude -> coherence -> arbitre -> validateur
de citations -> lettre. Chaque panne devient un ErrorState et le graphe
va toujours jusqu'au bout. Mesure la latence de chaque etape.
"""
# A implementer : process_claim(claim_raw: dict, policy_raw: dict) -> dict
