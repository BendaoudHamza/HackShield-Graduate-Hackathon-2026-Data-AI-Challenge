# STATUS - Team DAIA (maj : mer 9 dec, 17h)

## Fait
- [AI] Etape 1 : schemas Pydantic, extracteurs (form, SVG, devis), coherence, fraude v1, arbitre aveugle, validateur de citations, pipeline, CLI. pytest 13/13, 4 cas OK.

## En cours
- [Data] (a remplir par Bilal)

## Bloque
- (rien)

## Decisions prises
- Coeur 100 % deterministe, sans LLM (LLM optionnel plus tard pour lettre/explication)
- Seuils fraude : <0.30 low, 0.30-0.60 medium, >=0.60 high -> fraud_review
- Exclusion (C-02) court-circuite le scoring fraude (aucun paiement en jeu) -> CLM-SYN-004 = low
- IMAGE_NO_DAMAGE = signal souple (0.15) : une seule vue ne contredit pas un devis manquant

## Prochaine action
- [AI] Etape 2 : RAG clauses, innovation matrice de contradictions
- [Data] Fraude v2 + generateur de dossiers + run_eval.py (voir README_DAIA.md)
