# STATUS - Team DAIA (maj : mer 9 dec, 17h)

## Fait
- [AI] Etape 1 : schemas Pydantic, extracteurs (form, SVG, devis), coherence, fraude v1, arbitre aveugle, validateur de citations, pipeline, CLI. pytest 13/13, 4 cas OK.
- [AI] Etape 2 : RAG clauses (BM25), validateur de citations 2 niveaux, matrice de contradictions. pytest 25/25.
- [AI] Etape 3 : etats d'erreur (low_quality, extraction_failed...), garde anti-injection de prompt, lettre de decision, UI Streamlit. pytest 37/37.
- [AI] Etape 4 : generateur de dossiers etiquetes (17 scenarios, splits dev 51 / test 85), run_eval.py (metriques, confusion, cout). pytest 41/41. Bug arbitre corrige.
- [AI] Rapport FR + EN avec resultats du jeu de test (v1 : 88,2 % decision+routage, 100 % citations valides).
- [IA] Étape 7 : module vision VehiDE (parser VIA, features, modèle, CLI d'entraînement), fraude v2 (AMOUNT_VS_SEVERITY, PHOTO_REUSE, DATE_YEAR_TYPO), dépôt de photo dans l'UI, évaluation par étape. 48 tests verts, dev 100 %.

## En cours
- [Data] (a remplir par Bilal)
- [Data] Bilal : télécharger VehiDE dans data/vehide/, entraîner, lancer l'évaluation vehide.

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
- On regle sur dev, on ne lance --split test qu'UNE fois pour les chiffres finaux
- Labels = ce qu'un gestionnaire humain conclurait (pas ce que fait notre code) : scenarios "hard" = cibles de la fraude v2
- Jeu de test lance une fois sur la v1. Toute v2 sera declaree comme telle dans le rapport.
- Plafonds de montant par gravité = hypothèse réglée sur dev. Test relancé après la v2, à déclarer dans le rapport.

## Prochaine action
- [Data] Bilal : telecharger VehiDE dans data/vehide/ (image/, 0Train_via_annos.json, 0Val_via_annos.json), puis `python -m vericlaim.vision.train --inspect`
- [AI] Entrainer `--n-train 3000 --n-val 1000`, lancer `eval/vehide_claims.py --n-each 20` puis `run_eval.py --split vehide --compare`
- [AI] Mettre a jour le rapport (VehiDE reel, metriques de vision, v1 contre v2, declaration du second passage sur test) et preparer la soutenance de 5 a 8 min