# Conformite aux fichiers du kit (v4)

Verification ligne par ligne du depot contre les fichiers du kit HackShield (README, BRIEF, ARCHITECTURE, DATASETS, EVALUATION, EVALUATOR_GUIDE, RESULTS_EXPECTATIONS, SUBMISSION, COLLABORATION, fiche du defi .docx). Statut : OK, PARTIEL, A FAIRE (action de l'equipe hors code).

Nouveau en v4 : rapport PDF de fin de dossier, modalite audio, routage zero-shot du domaine, regeneration apres citation invalide, RAG hybride (BM25 + TF-IDF, fusion RRF, dense optionnel), estimation du cout depuis les photos, resume + PDF d'evaluation dans l'onglet Demo.

## README.md (principes non negociables)

| Exigence | Statut | Ou |
|---|---|---|
| Donnees synthetiques uniquement, aucune donnee personnelle | OK | `data/`, `eval/fixtures`, `eval/holdout` : noms et montants fictifs |
| L'arbitre ne lit que l'EvidenceStore | OK | `vericlaim/arbiter.py` (aucune E/S), test `tests/test_arbiter_blind.py` (open bloque, pieces supprimees) |
| Toute decision cite un `evidence_id` existant | OK | `vericlaim/citations.py` ; 0 decision sans citation valide (dev + holdout) |
| Sortie invalide rejetee explicitement et observable | OK | `citation_invalid` / `invalid_output` + `rejected_output` conserve ; `contracts/decision.schema.json` |
| Secrets dans `.env` local, jamais commites | OK | `.gitignore`, `.env.example` vide |
| Au moins deux modalites | OK | formulaire + document (PDF/TXT/scan OCR) + image (photos / SVG) + **audio** (`vericlaim/audio.py`) |
| Gerer un fichier manquant, une contradiction, une sortie invalide | OK | les trois, plus 6 perturbations mesurees |
| Latence et cout documentes | OK | `docs/DECISIONS.md`, `results/eval/REPORT.md` |

## BRIEF.md (niveau vise : avance)

| Exigence | Statut | Ou |
|---|---|---|
| 1 valider, 2 analyser, 3 EvidenceStore, 4 clauses, 5 fraude explicable, 6 decision + lettre, 7 revue humaine | OK | `vericlaim/pipeline.py` |
| Chaine multimodale | OK | formulaire + constat + devis + contrat + carte grise + identite + photos (1 a 5) + police |
| Orchestration parallele | OK | `ThreadPoolExecutor` sur 5 specialistes (formulaire, police, documents, images, audio) |
| Routage zero-shot du type de dossier | OK | `vericlaim/routing.py` : NLI multilingue local (`--zeroshot`) sinon mots-cles ; preuve `ev-form-claim-domain` ; hors auto -> revue humaine (`out_of_domain`) |
| RAG contractuel hybride | OK | `vericlaim/contract_rag.py` : BM25 + TF-IDF caracteres, fusion RRF, jambe dense optionnelle (`--embeddings`) ; `VERICLAIM_RAG=bm25` pour comparer |
| Sortie rejetee puis regeneree | OK | `citations.regenerate` : 1 regeneration (citations invalides retirees) ; si un support est faux -> revue humaine ; visible dans l'UI, le PDF et `tamper_tests` |
| Estimation gravite + cout (fiche du defi) | OK | `vericlaim/cost_estimate.py` : grille synthetique piece x gravite -> fourchette EUR, comparee au devis (information seulement) |
| Photos reutilisees entre dossiers (fraude) | OK | `vericlaim/duplicates.py` : sha256 + dHash, contradiction `photo_reused` citee ; meme sinistre redepose = information |
| Base des dossiers + tableau de bord | OK | `vericlaim/storage.py` (SQLite : formulaire, pieces, resultat, PDF, revues), onglet « Dossiers enregistres » |
| Rapport final du dossier | OK | `vericlaim/report_pdf.py` : PDF genere a chaque dossier (bouton dans l'UI, `/api/claims/{id}/report.pdf`, `results/<id>.pdf` en CLI) |
| Arbitre aveugle aux pieces brutes | OK | voir ci-dessus |
| Portail de revue | OK | onglet « Revue humaine », `/api/review/*` (jeton) |
| Tableau de bord d'evaluation | OK | carte « Evaluation » dans l'onglet « Demo & tests perturbes » (l'onglet dedie a ete retire a la demande de l'equipe) + `results/eval/REPORT.pdf` (`/api/eval/report.pdf`) |
| Audio | OK | `vericlaim/audio.py` : transcription locale faster-whisper / Whisper (optionnelle) ou transcription jointe `.txt` ; dates, cotes, pieces, montants ; contradictions `audio_date_mismatch` / `audio_zone_mismatch` (test_kit dossier 2) |

## ARCHITECTURE.md

| Exigence | Statut | Ou |
|---|---|---|
| Validation -> Classification -> Orchestrateur deterministe | OK | `ingest.py` -> `doc_classifier.py` -> `pipeline.py` |
| Le coordinateur est du code, pas un LLM | OK | aucun LLM dans le projet |
| Test minimal : arbitre execute avec pieces brutes indisponibles | OK | `tests/test_arbiter_blind.py`, `eval/run_eval.py` |
| Etats `invalid_input`, `low_quality`, `extraction_failed`, `citation_invalid`, `needs_human_review` | OK | statuts / codes de constat ; `needs_human_review` booleen dans chaque decision |

## contracts/evidence-store.schema.json

| Exigence | Statut | Ou |
|---|---|---|
| Store conforme au schema (id `^ev-[a-z0-9-]+$`, source_type, confidence 0-1, fraud, consistency) | OK | validation `jsonschema` a chaque dossier, 0 erreur ; schema non modifie |
| Champ supplementaire `findings` | Note | autorise par le schema (pas d'`additionalProperties: false`) |
| Devis `.txt` marques `source_type: "pdf"` | Note | le schema n'a pas de type `document` ; le format reel est dans `attributes.extraction_method` |

## DATASETS.md

| Exigence | Statut | Ou |
|---|---|---|
| `data/sample-claim` fonctionne sans telecharger de donnees | OK | `python -m vericlaim.cli run-all` |
| Verifier et citer la licence de chaque dataset externe | PARTIEL | carparts-seg : AGPL-3.0 (Ultralytics). XLM-R CompanyDocs : voir la carte du modele. `moondream/car_part_damage` : **licence « unknown »** -> utilise seulement pour une mesure locale, jamais commite ; a remplacer par VehiDE (Apache 2.0) pour une mesure citable |
| Donnees d'entrainement de `best.pt` | A DOCUMENTER | `data.yaml` Kaggle ; l'equipe doit indiquer le dataset et sa licence dans la presentation |

## RESULTS_EXPECTATIONS.md

| Exigence | Statut | Valeur |
|---|---|---|
| `results/example-decision.json` | OK | champs du modele + `fraud_risk`, `status` (schema : `contracts/decision.schema.json`) |
| 4 cas officiels | OK | 4/4 |
| Exactitude des decisions, precision des routes, taux d'abstention | OK | dev 1.0 ; holdout 11/12 au 1er passage puis 12/12 ; revue 50 % |
| Decisions sans citation valide = 0 | OK | 0 |
| Fraude : P/R/F1, matrice, distribution, seuil, exemples FP/FN | OK | `REPORT.md` ; score seul au seuil 0.50 : rappel holdout 0.33 (rattrape par la regle de contradiction) |
| Exact match des champs extraits | OK | montant 11/11, date 11/11, zone 11/11 |
| Citations existantes / qui soutiennent | OK | 60/60 et 41/41 (holdout) |
| Erreurs de schema, sorties regenerees | OK | 0 erreur ; `regenerated_outputs` mesure par split + `tampered_outputs_regenerated` (2/4 : citations inventees retirees ; support faux et absence de citation -> revue humaine) |
| Latence moyenne et p95, echec par agent | OK | holdout : moy. 142 ms, p95 282 ms ; 0 echec sur 5 agents (audio inclus) ; generation du PDF ~0.2-0.5 s, mesuree dans `timings_ms.report_pdf` |
| Cout par dossier | OK | ~0 (CPU local) |
| Comportement si image / document / modele indisponible | OK | revue humaine, aucun plantage (mesure et teste) |
| Mesure sur des cas non utilises pour le reglage | PARTIEL | holdout separe, mais HO-03 corrige apres coup et labels ecrits par l'equipe |

## SUBMISSION.md

| Element | Statut |
|---|---|
| Depot lisible + installation, prototype executable, schema EvidenceStore, decision citee, fraude expliquee, revue humaine, evaluation chiffree, limites/cout/latence/risques, aucun secret | OK |
| Presentation de 5 a 8 minutes | A FAIRE par l'equipe (support : le PDF d'un dossier + le PDF d'evaluation) |
| Format de demo (dossier, specialistes, store, decision, cas degrade) | OK : onglet « Demo & tests perturbes » |

## EVALUATOR_GUIDE.md

| Point | Statut |
|---|---|
| Cle API / donnee client / secret dans le depot | aucun |
| Demarre avec les donnees synthetiques du projet | OK |
| Modeles et services externes | aucun service externe ; modeles locaux listes dans le README et `scripts/download_models.py` (jamais telecharges a l'execution) |
| Verification de tracabilite (ids existants, texte qui soutient, arbitre aveugle, clauses du contrat) | OK, automatisee |
| Signaux d'alerte : score = preuve de fraude ; decision sans preuve ; demo = test ; arbitre recoit les pieces | aucun ; demo (dev) et test (holdout) separes |

## COLLABORATION.md

| Exigence | Statut |
|---|---|
| Branche `team-XX` depuis `main` sur `BendaoudHamza/Hackathon_src`, pas de push sur `main` | A FAIRE par l'equipe (je n'ai pas acces au depot) |
| Lancement documente dans le README | OK |
| Ne pas pousser poids de modeles ni datasets | OK : `.gitignore` exclut `models/**` et `var/` |
