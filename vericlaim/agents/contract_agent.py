"""Raisonneur de contrat (RAG avec citations, F4).

Decoupe le contrat par clause (C-01 ... C-05), recherche les clauses pertinentes
(BM25 + regles) a partir des preuves de l'EvidenceStore, et renvoie des preuves
`source_type="contract"` portant l'identifiant de clause.
"""
# A implementer : load_clauses(path) -> dict[str, str]
#                 retrieve(store: EvidenceStore, k: int) -> list[Evidence]
