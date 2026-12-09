# STATUS - Team DAIA (maj : mer 9 dec, 17h)

## Fait
- [AI] Etape 1 : schemas Pydantic, extracteurs (form, SVG, devis), coherence, fraude v1, arbitre aveugle, validateur de citations, pipeline, CLI. pytest 13/13, 4 cas OK.
- [AI] Etape 2 : RAG clauses (BM25), validateur de citations 2 niveaux, matrice de contradictions. pytest 25/25.
- [AI] Etape 3 : etats d'erreur (low_quality, extraction_failed...), garde anti-injection de prompt, lettre de decision, UI Streamlit. pytest 37/37.

## En cours
- [Data] (a remplir par Bilal)

## Bloque
- (rien)

## Decisions prises
- Coeur 100 % deterministe, sans LLM (LLM optionnel plus tard pour lettre/explication)
- Seuils fraude : <0.30 low, 0.30-0.60 medium, >=0.60 high -> fraud_review
- Exclusion (C-02) court-circuite le scoring fraude (aucun paiement en jeu) -> CLM-SYN-004 = low
- IMAGE_NO_DAMAGE = signal souple (0.15) : une seule vue ne contredit pas un devis manquant
- RAG = chunks par clause + BM25 (sans modele externe) ; seules les clauses retrouvees sont citables
- Citation rejetee si inexistante OU si la clause ne soutient pas la conclusion (citation_invalid -> revue humaine)
- Lettre client : jamais le mot "fraude", note interne separee (projet a valider par un gestionnaire)
- Document avec instructions suspectes = ignore + revue humaine (le montant n'est jamais lu)

## Prochaine action
- [AI] Etape 4 : jeu de dossiers de test + integration fraude v2 de Bilal, puis rapport PDF
- [Data] Fraude v2 + generateur de dossiers + run_eval.py (voir README_DAIA.md)