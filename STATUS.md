# STATUS - Team DAIA (maj : jeu 10 dec, 23h)

## Fait
- [AI] Etape 1 : schemas Pydantic, extracteurs (form, SVG, devis), coherence, fraude v1, arbitre aveugle, validateur de citations, pipeline, CLI. pytest 13/13, 4 cas OK.
- [AI] Etape 2 : RAG clauses (BM25), validateur de citations 2 niveaux, matrice de contradictions. pytest 25/25.
- [AI] Etape 3 : etats d'erreur (low_quality, extraction_failed...), garde anti-injection de prompt, lettre de decision, UI Streamlit. pytest 37/37.
- [AI] Etape 4 : generateur de dossiers etiquetes (17 scenarios, splits dev 51 / test 85), run_eval.py (metriques, confusion, cout). pytest 41/41. Bug arbitre corrige.
- [AI] Rapport FR + EN avec resultats du jeu de test (v1 : 88,2 % decision+routage, 100 % citations valides).
- [IA] Étape 7 : module vision VehiDE (parser VIA, features, modèle, CLI d'entraînement), fraude v2 (AMOUNT_VS_SEVERITY, PHOTO_REUSE, DATE_YEAR_TYPO), dépôt de photo dans l'UI, évaluation par étape. 48 tests verts, dev 100 %.
- [IA] Étape 8 : VehiDE téléchargé et vérifié (13 945 photos, 7 classes), parser VIA corrigé au format réel. Baseline couleur-texture (3000/1000) : gravité 44,9 %, types F1 0,43.
- [IA] ResNet-18 gelé (11 621 / 2 324) : gravité 58,8 %, types F1 0,60.
- [IA] ResNet-18 fine-tuné (vision/finetune.py, 3 epochs, 160 px, CPU 43 min) : gravité 65,6 %, macro-F1 0,656, types F1 0,669, corrélation fraction 0,73, MAE 9,6 pts. Classe la plus faible : thung (F1 0,47). Précision à confiance >= 0,8 : 81,7 % sur 45 % des photos.
- [IA] ResNet-18 fine-tuné v2 (reprise du checkpoint v1, 5 epochs, 224 px, CPU 136 min) : gravité 67,8 %, macro-F1 0,680, types F1 0,689, corrélation fraction 0,755, MAE 9,4 pts, thung F1 0,50. Plus confiant (confiance moyenne 0,87) : précision à confiance >= 0,8 = 75,0 % sur 72,7 % des photos (v1 : 81,7 % sur 45,1 %).
- [IA] Évaluation vehide (120 dossiers) : décision+routage 74,2 % (baseline) -> 80,8 % (gelé) -> 84,2 % (fine-tuné, seuil 0,45, 8 décisions auto fausses). Seuil de confiance photo 0,65 : 78,3 %, 0 décision auto fausse, revue humaine 80,8 %, fraude F1 0,879. v2 au même seuil 0,65 : 82,5 %, 0 décision auto fausse, revue humaine 80,8 %, fraude F1 0,896 (0 décision auto fausse aussi à 0,75 : 80,0 % ; 0,85 : 75,8 % ; 0,95 : 67,5 %).
- [IA] Interface web séparée : API FastAPI (api/server.py) + frontend HTML/CSS/JS (web/), logo AXA, carte qui se retourne sur l'analyse. Lancement : `python api/server.py`.
- [IA] pytest 49 verts (pytest < 9). official 4/4, dev 51 : 100 %, test 85 : 100 %.
- [IA] Rapport PDF FR et EN finalisé (vision VehiDE, erreurs par étape, v1 contre v2, transparence sur le test relancé).

## En cours
- [Data] Rapport PDF et README.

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
- Modèle officiel = ResNet-18 fine-tuné v2 (models/vision.json + models/resnet18_finetuned.pt, torch + torchvision requis) : meilleur que v1 sur la validation et sur vehide. v1 gardé (resnet18_finetuned_v1.pt, vision_resnet18_ft_seed42.json) avec les autres modèles pour comparaison.
- Gravité photo = 3 classes par quantiles du jeu d'entraînement (minor < 0,042, moderate < 0,177). La validation ne sert pas à choisir l'epoch (dernier epoch conservé).
- Seuil de confiance photo = 0,65 (plus petit seuil à 0 décision auto fausse sur les 120 dossiers vehide). Choisi avec v1, non re-réglé pour v2 (v2 évalué tel quel). Chiffre optimiste : même jeu pour choisir et mesurer, à revalider sur un autre lot.
- 99 % non revendiqué : gravité 67,8 %. On rapporte la précision à confiance élevée et la part de dossiers envoyés à l'humain. Audio non géré, à déclarer comme limite.

## Prochaine action
- [IA] Corriger README_DAIA.md : installation (torch, torchvision, fastapi, uvicorn, python-multipart), lancement de l'API web, modèles requis.
- [IA] Afficher les « limites connues » dans l'interface web.
- [Data] Rapport PDF (résultats vision, v1 contre v2, limites), vérifier le fork et la branche BRANCH_<nom d'équipe>, clone propre, push avant le 11 dec minuit.
