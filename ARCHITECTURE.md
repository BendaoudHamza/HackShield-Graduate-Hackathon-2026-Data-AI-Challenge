# Architecture de VeriClaim

## Cinq couches

1. L’ingestion valide les champs, le type de pièce et son emplacement. La classification NLI zéro-shot compare la description aux catégories collision, panne mécanique et autre. Définir `VERICLAIM_NLI_MODEL=facebook/bart-large-mnli` après installation de `transformers` et `torch`. Sans modèle configuré, le mode de démonstration utilise le type déclaré. Si le NLI échoue ou contredit le type déclaré, le dossier passe en revue.
2. Le graphe Python exécute les pièces indépendantes dans un pool borné, les rassemble dans l’ordre de réception, puis applique la police et les contrôles dépendants.
3. Les sorties Pydantic valident les attributs de formulaire, devis, dommage et politique, puis réunissent les résultats de fraude et de cohérence dans l’EvidenceStore.
4. L’arbitre reçoit l’EvidenceStore sérialisé. Les conclusions rendues sont construites à partir des preuves validées. Le champ `evidence_ids` donne les identifiants exacts et `citations` conserve les références courtes du contrat.
5. Les routes d’analyse enregistrent les dossiers en attente dans la file SQLite locale. `GET /api/review-queue` expose ces dossiers. La soumission de la revue via `POST /api/human-review` retire le dossier traité. Ce stockage de démonstration est exclu de Git.

Les routes FastAPI, le CLI et le benchmark appellent le même point d'entrée, `process_claim`. L'interface React communique avec FastAPI via le proxy Vite. Le traitement local suit les étapes ci-dessous.

1. **Validation.** Pydantic vérifie l'identité du dossier et de la police, la description, les dates ISO, la période, les montants finis et positifs ou nuls, et la forme des pièces. Une entrée invalide produit `invalid_input`. FastAPI renvoie HTTP 422 si des champs obligatoires manquent dans le formulaire multipart.
2. **Extraction.** Les spécialistes lisent les champs du formulaire, les libellés des SVG synthétiques, les photos raster (contrôle de netteté + Gemini Vision), le texte des devis TXT/PDF et les déclarations audio client (WAV/MP3/M4A/OGG via Whisper local ou Gemini Audio, et transcriptions VTT/SRT). Chaque preuve possède un identifiant canonique, une source et des attributs structurés validés par Pydantic. Une photo absente sur une collision est enregistrée explicitement (`ev-missing-image`) sans jamais substituer d'image par défaut.
3. **Contrat.** Le moteur lit les clauses du contrat fourni. Il vérifie la période de validité, le type d'incident, les conditions circonstancielles optionnelles (`When:`) et la garantie. C-01 et C-05 servent à l'acceptation d'une collision. C-02 s'applique à une panne mécanique. Une police expirée ou un incident hors périmètre exige une vérification humaine.
4. **Risque.** Le score commence à 0,08. Un devis antérieur au sinistre ajoute 0,45 ; un écart d'au moins 30 % ajoute 0,35 ; un désaccord de pièce ou audio/formulaire ajoute 30 à 40 points ; un devis hors fourchette de sévérité ajoute 40 points. Une contradiction entre photos sans dommage visible et devis positif bascule en revue humaine sans accusation de fraude. Une pièce manquante seule entraîne une revue ordinaire avec un risque inconnu (`N/A`). Les entrées d'audit sont dédupliquées afin d'éviter toute redondance entre `ev-fraud-*` et `ev-check-*`.
5. **Arbitrage.** L'arbitre reçoit uniquement l'EvidenceStore. Pour une décision automatique, le contrôle final vérifie le sens de la décision, ses citations obligatoires et le montant calculé à partir du devis et de la franchise. En cas de désaccord, il transmet le dossier à un gestionnaire. La décision finale produit la lettre, l'explication et le montant ensemble. Les identifiants C-xx renvoient aux preuves contractuelles du store.
6. **Restitution.** L'API retourne la décision et le store. L'écran permet d'inspecter les pièces et de saisir une revue locale. Le benchmark compare les sorties finales aux étiquettes du kit et consigne le mode d'arbitrage effectivement utilisé dans chaque dossier.

## Périmètre et limites

Les règles traitent le contrat synthétique et les dépenses en EUR. La comparaison d'identifiants, le calcul de la franchise et les seuils sont déterministes pour permettre de reproduire une décision. La revue conserve le dossier quand les preuves ne suffisent pas.

Le mode local lit le texte des PDF. Les scans nécessitent un OCR. Les SVG du kit comportent des annotations. Les photos réelles passent par un contrôle de netteté heuristique puis, en mode connecté, par Gemini Vision. Les champs d'un devis obtenus uniquement par modèle nécessitent une vérification humaine. Le vocabulaire bilingue des pièces et les fourchettes de coûts servent à illustrer les contrôles. Une pièce hors vocabulaire, plusieurs photos du même dommage ou une réparation haut de gamme peuvent fausser le score.

La recherche classe les sections entières. La branche locale utilise BM25, le cosinus entre vecteurs de concepts et un reclassement par titre. La branche neuronale accepte un encodeur dense et un cross-encoder. Le moteur de règles examine toutes les sections, même hors du classement affiché. Les cinq clauses du kit sont associées à leur texte vérifié. Une modification de ce texte impose une revue. Pour représenter un avenant au contrat synthétique, ajouter une section `## Clause C-10 - ...` puis, sur trois lignes, `Kind: ENDORSEMENT`, `Applies-To: collision` et `Effect: allow` ou `deny`. Une exclusion (Kind EXCLUSION) porte l'effet deny. Dans le périmètre déclaré, l'avenant prime sur l'exclusion, puis sur la couverture de base. Un conflit à priorité égale impose une revue. Le prototype suppose que le contrat fourni est celui de la police. Un avenant d'extension hors du barème collision exige un règlement humain.

La chronologie ajoute 45 points et l'écart de montant 35. Un désaccord de pièce entre une photo et le formulaire ou le devis ajoute 30 points par modalité. Un devis hors fourchette de sévérité ajoute 40 points. Le total inclut 8 points de base et est plafonné à 100. Un risque impossible à évaluer sans signal est indiqué comme inconnu. Aucune de ces pondérations n'est calibrée sur des fraudes réelles.

La latence publiée couvre le pipeline local et la lecture des pièces. Le p95 sur quatre dossiers est le maximum observé. Le coût API hors ligne est nul. Le coût en ligne est une approximation de la proposition finale à partir du volume de texte. Il exclut les reprises, la vision, l'extraction et les coûts machine. L'interface locale conserve la file et les décisions humaines dans une transaction SQLite. Son déploiement multi-utilisateur nécessite authentification, autorisations, règles de conservation et validation sur des dossiers annotés.

## Structure du code

| Fichier | Rôle |
| --- | --- |
| `schemas.py`, `extractors.py` | Entrées, devis, images et preuves |
| `contract.py`, `fraud.py` | Clauses applicables, contradictions et score |
| `arbiter.py`, `orchestrator.py` | Proposition, contrôle final et lettre |
| `backend/main.py`, `frontend/src/App.jsx` | API et démonstration interactive |
| `tests/`, `evaluate.py` | Régressions, évaluation et résultats reproductibles |
