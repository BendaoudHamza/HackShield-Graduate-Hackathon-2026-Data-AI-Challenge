# DeepVision — Analyse initiale de la partie multimodale (Ibtissam)

Date : 2026-12-09. Deadline : vendredi 2026-12-11 à minuit, soit environ 50 h de travail utile.
Branche locale : `feature/ibtissam-multimodal`, créée depuis `origin/BRANCH_DeepVision`, identique à `main` au commit `0209b9e`.
Dépôt cloné : le fork de l'équipe `douaaelarif12/...`. Aucun push vers le dépôt central.

## 1. Ce que contient réellement le dépôt

| Élément | Constat | Conséquence pour ma partie |
| --- | --- | --- |
| `contracts/evidence-store.schema.json` | `evidence_id` suit `^ev-[a-z0-9-]+$`. `source_type` vaut form, image, pdf, audio ou contract. `confidence` est compris entre 0 et 1. `attributes` est un objet libre. | Chaque agent valide ses preuves contre ce schéma avant de les rendre. |
| `data/sample-claim/claim.json` | Format riche : `incident.date`, `estimated_amount_eur`, `policy` imbriquée, pièces jointes typées (`{type, path}`). | Premier format du normaliseur de formulaire. |
| `data/synthetic-dataset/claims.json` | Format différent : `policy_id` à la racine, `incident.type`, pièces jointes en chaînes de caractères avec chemins relatifs `../sample-claim/...`. | Deuxième format. La résolution des chemins doit rester confinée sous `data/`, sinon la traversée de répertoires est possible. |
| `repair-estimate.txt` | Déclaré comme `type: pdf`, mais c'est un fichier `.txt`. | Le routeur décide d'après le contenu réel (magic bytes), pas d'après le type déclaré. |
| SVG (3 fichiers) | Ils contiennent `<title>`, `<desc>` et `<text>` qui décrivent la réponse en clair, par exemple « Zone a analyser : portiere avant gauche ». | **Risque de fuite majeur.** Il faut retirer ces balises avant la rastérisation, sinon le « modèle de vision » lit la réponse au lieu de voir le dommage. Nous ferons une ablation (avec texte / sans texte) pour le démontrer au jury. |
| `expected-evidence-store.json` | Noms d'attributs attendus : `incident_date`, `amount_eur`, `zone`, `severity` (none, moderate, ...), `coverage`. | Je reprends ces noms, en les **lisant uniquement dans les tests d'évaluation**, jamais dans le pipeline. |
| `expected-results.json` | Pour CLM-SYN-003, les citations attendues sont C-01 **et** C-04, alors que le guide évaluateur ne mentionne que C-04. | À signaler à Douaa. |
| `.env.example` | Contient seulement `LLM_API_KEY` et `LLM_MODEL`. | J'ajoute des variables par usage (vision, document), sans valeurs. |
| Fiche Word | Agents prévus : évaluateur de dommages (VLM avec détection et segmentation), extracteur de documents (lecture PDF et questions sur documents), analyste audio (transcription et LLM). Elle mentionne aussi des tests adverses (injection dans les PDF, dossiers hors domaine) et un « modèle local » comme fournisseur LLM. | L'équipe utilise OpenAI, il faut le documenter. Un repli déterministe et local reste disponible si la clé manque. |
| `data/vehide/README.md` | La licence Apache 2.0 est indiquée sur la page Kaggle. Le téléchargement demande un compte Kaggle. | Il faut vérifier la licence sur la page elle-même au moment du téléchargement. Aucun fichier du dataset n'entre dans Git (`data/vehide/*` sera ajouté au `.gitignore`). |
| `COLLABORATION.md` | Décrit l'ancien workflow vers le dépôt central. | Obsolète selon le dernier email AXA. Nous ne l'appliquons pas. |

### Ce dont l'arbitre de Douaa aura besoin de ma part (cas officiels)

Je n'en déduis pas de règles par `claim_id`. Cette liste sert seulement à vérifier que mes preuves contiennent les bonnes *informations*.

| Cas | Preuves multimodales utiles |
| --- | --- |
| CLM-SYN-001 | Date et type d'incident (formulaire), montant du devis égal à 1850 EUR, dommage visible sur la portière gauche, cohérent avec un choc latéral. |
| CLM-SYN-002 | Aucun document de réparation dans les pièces jointes (inventaire des pièces). La vue avant ne montre pas de dommage notable alors qu'un choc avant est déclaré. |
| CLM-SYN-003 | Montant déclaré de 9800 EUR contre 1850 EUR au devis. Devis daté du 2026-11-18, **avant** l'incident déclaré le 2026-11-25. Dommage observé « moderate » alors que la déclaration parle de « major ». |
| CLM-SYN-004 | `incident_type = mechanical_failure` (formulaire). Aucune image n'est jointe. |

Mon travail consiste à extraire ces faits correctement. La détection des contradictions et la décision restent chez Douaa.

## 2. Environnement mesuré

| Ressource | Valeur | Impact |
| --- | --- | --- |
| CPU | i7-13620H, 10 cœurs, 16 threads | Correct pour l'inférence CPU de petits modèles (OCR ONNX, YOLO nano/small). |
| GPU | **Aucun GPU NVIDIA** (Intel UHD seulement, pas de CUDA) | Le fine-tuning en local n'est pas réaliste. Option : un notebook Kaggle avec GPU gratuit, en P2. |
| RAM | 23,7 Go au total, **4,4 Go libres** au moment de la mesure | Éviter Docling, PaddleOCR-VL et SAM 2 large chargés en parallèle. |
| Disque | Environ 21 Go libres | VehiDE (2,35 Go) tient sur le disque. |
| Python | 3.12.10 (3.11 et 3.13 aussi présents), **pas de venv** | Créer `.venv` dans le dépôt. |
| Déjà installés | fastapi, pydantic 2, pytest, jsonschema, numpy, opencv-python-headless, pillow, pypdf, pypdfium2, uvicorn | Bonne base. |
| Node / npm | v26.14.0 / 11.21.3 (pas de pnpm) | Next.js utilisable. |
| Playwright | Le CLI répond (1.65.2) | Les navigateurs sont à installer. |
| Absents | ffmpeg, tesseract, CLI kaggle, `gh` non connecté | faster-whisper utilise PyAV et n'a pas besoin de ffmpeg. Tesseract n'est pas nécessaire (voir RapidOCR). |
| Clé OpenAI | **Absente de l'environnement** | À placer dans `.env`, fichier local ignoré par Git. Je ne lis ni n'affiche jamais sa valeur. Les identifiants de modèles seront vérifiés avec `client.models.list()` une fois la clé disponible. |
| PyPI (vérifié) | openai 3.66.0, ultralytics 8.4.231, pymupdf 2.2, resvg-py 0.5.0, rapidocr-onnxruntime 1.4.4, paddleocr 3.8.0, faster-whisper 1.2.1, docling 2.157.0, torch 2.15.0 | Ces paquets sont tous disponibles. |
| Unlimited-OCR | **Non vérifié.** Je n'ai pas confirmé qu'il existe un paquet ou des poids publics. | Il ne sera pas intégré tant que nous n'aurons pas de source, de licence et de poids vérifiés. |

## 3. Choix technologiques et justifications

### Licences (à vérifier à nouveau au moment de l'installation)

| Outil | Licence connue | Décision |
| --- | --- | --- |
| Ultralytics (YOLO, YOLO-World) | AGPL-3.0 | Acceptable pour un dépôt de hackathon public, à documenter. Utilisé comme **baseline mesurée**, pas comme cœur du système. |
| PyMuPDF | AGPL-3.0 | **Je propose pypdfium2** (Apache/BSD, déjà installé) comme moteur PDF natif principal, avec pypdf (BSD) en repli. PyMuPDF reste optionnel. |
| RapidOCR (modèles PP-OCR en ONNX) | Apache-2.0 | OCR léger CPU recommandé. Il utilise les mêmes modèles que PaddleOCR, sans le framework Paddle. |
| PaddleOCR 3.x | Apache-2.0 | Lourd sous Windows/CPU. Comparé dans le benchmark seulement s'il s'installe proprement. |
| Docling | MIT | Lourd (torch). Évalué en P2 pour les tableaux, si la RAM le permet. |
| resvg-py | MPL-2.0 | Rastérisation SVG sans réseau ni script. |
| SAM / SAM 2 | Apache-2.0 | P2 : affinage des masques sur CPU, lent. |
| faster-whisper | MIT | Audio en P2. |
| VehiDE | Apache-2.0 annoncée | À vérifier sur la page avant usage. |

### Agent Vision : approche hybride et mesurée

Un YOLO COCO générique **ne contient aucune classe de dommage** (ses 80 classes sont des objets comme car, person, etc.). YOLO-World est à vocabulaire ouvert, mais ses performances sur « dent » ou « scratch » ne sont pas établies. Nous les mesurerons, sans les présumer.

Pipeline proposé :

1. **Ingestion sécurisée.** Vérification des magic bytes, de la taille et des dimensions maximales. Pour les SVG, analyse avec `defusedxml`, suppression de `script`, `foreignObject`, des `href` externes, des `<text>`, `<title>`, `<desc>` et `<metadata>`, puis rastérisation avec resvg (sans accès réseau).
2. **Qualité d'image (OpenCV, déterministe).** Variance du Laplacien pour le flou, histogramme pour la sur- ou sous-exposition, résolution minimale. Statut `low_quality` explicite.
3. **Détection et localisation.**
   - Voie A, VLM OpenAI avec Structured Outputs. Elle rend une liste de dommages `{part, damage_type, severity, bbox normalisée, confidence}`, plus `vehicle_present` (contrôle hors domaine) et `view` (front, rear, left, right).
   - Voie B, OpenCV déterministe. Elle segmente les régions anormales (saillance couleur et contours) et produit un **masque réel** et une bbox. C'est utile sur les SVG et ça fonctionne sans clé API.
   - Fusion : IoU entre les boîtes du VLM et celles d'OpenCV. L'accord des deux voies augmente la confiance, leur désaccord la réduit et génère une note d'incertitude.
4. **Gravité (méthode documentée).** Ratio surface du masque / surface du véhicule, combiné au type de dommage. Les seuils sont fixés sur un split de développement VehiDE et reportés dans la doc.
5. **Évaluation VehiDE.** Split de test figé (par exemple 300 images tirées avec une graine fixe, jamais vues pendant le réglage). On mesure P, R, F1, mAP@50 et mAP@50-95 pour la voie YOLO si elle existe, l'IoU pour les boîtes du VLM, et la latence. Le coût du VLM est mesuré à partir des tokens réels.
6. **P2 : fine-tuning** de YOLO-seg nano ou small sur VehiDE dans un notebook Kaggle (GPU), test sur le même split figé. Il ne sera retenu que s'il bat la voie A sur ce split.

### Agent Document : Intelligent OCR Router

```text
fichier -> détection du type réel (magic bytes, extension, contrôle de taille)
  TXT                 -> lecture UTF-8 + parseur déterministe (regex de champs)
  PDF                 -> pypdfium2 : couche texte présente sur chaque page ?
       oui (natif)    -> texte direct + parseur déterministe
       non (scanné)   -> rendu des pages -> RapidOCR -> parseur
  Image de document   -> RapidOCR -> parseur
  Confiance OCR faible, champs requis manquants ou tableau détecté
                      -> OpenAI Vision / Responses (Structured Outputs) sur l'image de la page
  Échec de toutes les voies -> abstention explicite `extraction_failed` (aucune valeur devinée)
```

Chaque champ porte sa provenance : `engine`, `page`, `bbox` ou ligne source, `method` (regex, ocr ou llm) et `confidence`. Si le parseur déterministe et le LLM extraient tous deux un champ et ne sont pas d'accord, cela produit une incertitude, pas un choix silencieux.

**Injection de prompts.** Le texte du document est toujours passé comme *donnée*, entre délimiteurs, dans un champ séparé des instructions. Un détecteur de motifs (« ignore previous instructions », « approve this claim »...) ajoute `attributes.injection_suspected = true`. Le schéma de sortie ne contient aucun champ qui permettrait d'« approuver » un dossier.

**Benchmark.** Un générateur de documents synthétiques produit des devis variés (TXT, PDF natif, PDF scanné avec bruit, rotation et flou, devis avec tableau). La vérité terrain est générée avec chaque document. Métriques : CER, WER, exactitude par champ, latence, coût et taux d'échec par moteur et pour le routeur. Le jeu de test est séparé du jeu de développement.

### Agent Formulaire

Normaliseur Pydantic pour les deux formats, avec détection automatique du format. Il produit `claim_id`, `policy_id`, `incident_date` (ISO), `incident_type`, `description`, `declared_amount_eur` et un inventaire typé des pièces jointes (`has_image`, `has_repair_document`, ...). Les champs absents ou invalides produisent une erreur explicite et aucune preuve inventée.

### Agent Audio (P2)

faster-whisper (`small`, CPU, int8) avec horodatages de segments, puis extraction des faits (date, lieu, type, montant) avec leur timestamp source. **Aucune** analyse de stress, d'émotion ou de mensonge.

### Frontend

Next.js (App Router) + TypeScript + Tailwind + shadcn/ui + Lucide + TanStack Query + React Hook Form/Zod + Recharts + React Flow (`@xyflow/react`). Motion reste sobre. Les données viennent toujours de l'API. Quand l'API ne répond pas, l'écran affiche un état vide ou une erreur, **jamais de données fictives**.

## 4. Matrice de conformité (ma partie)

| Exigence AXA | Source | Statut | Comment |
| --- | --- | --- | --- |
| Au moins 2 modalités | README, BRIEF | À faire (P0) | Formulaire, document, image. Audio en P2. |
| Preuves structurées conformes au schéma | README, contrat | À faire (P0) | Validation jsonschema avant chaque retour, avec test. |
| Pièce manquante, contradiction ou sortie invalide | README | À faire (P0) | Inventaire des pièces, statuts d'erreur, rejet des sorties du LLM non conformes. |
| États d'erreur `invalid_input`, `low_quality`, `extraction_failed` | ARCHITECTURE | À faire (P0) | Statut de l'agent, plus `unavailable` pour l'API (à valider avec Douaa). |
| Arbitre aveugle aux pièces brutes | ARCHITECTURE | Chez Douaa | Je ne transmets que des preuves, aucun contenu brut. Les overlays pour l'UI sont dans un canal séparé. |
| Test perturbé (pièce supprimée, date modifiée, fichier illisible) | EVALUATOR_GUIDE | À faire (P1) | Générateur de perturbations côté multimodal. |
| Extraction : exact match ou P/R des champs | RESULTS_EXPECTATIONS | À faire (P1) | Benchmark documents et formulaires. |
| Latence moyenne et p95, taux d'échec par agent, coût par dossier | RESULTS_EXPECTATIONS | À faire (P1) | Champ `metrics` de chaque `AgentResult`. |
| Comportement si image, document ou modèle indisponible | RESULTS_EXPECTATIONS | À faire (P0) | Repli OpenCV ou déterministe, ou abstention, avec test. |
| Split de test séparé | EVALUATOR_GUIDE | À faire (P1) | Split VehiDE figé et générateur de documents avec graine distincte. |
| Portail client et portail de revue | Fiche, BRIEF (avancé) | À faire (P0) | Frontend. |
| Tableau de bord d'évaluation | BRIEF (avancé) | À faire (P1) | Evaluation Lab. |
| Tests adverses : injection dans les PDF, hors domaine | Fiche §12 | À faire (P1) | Tests pytest dédiés. |
| Aucun secret, aucune donnée réelle, pas de dataset dans Git | DATASETS, README | Garanti | `.gitignore` étendu et contrôle avant chaque commit. |
| Licence des datasets citée | README | À faire | `docs/multimodal/MODELS_AND_LICENSES.md`. |

## 5. Risques et alternatives

| Risque | Probabilité | Mitigation |
| --- | --- | --- |
| Délai de 50 h | Élevée | P0 strict d'abord, gel des fonctionnalités vendredi à 18 h, P2 seulement si le P0 et le P1 sont verts. |
| Pas de clé OpenAI au moment des tests | Moyenne | Voies déterministes (OpenCV, regex, RapidOCR) complètes. Les tests du LLM utilisent un client simulé *pour tester le code*, jamais pour produire des métriques. |
| Fuite de la réponse par le texte des SVG | Certaine si rien n'est fait | Assainissement plus test d'ablation. |
| Pas de GPU | Certaine | Inférence CPU, fine-tuning sur Kaggle en P2. |
| API de Douaa pas prête pour le frontend | Moyenne | Je fournis un `APIRouter` FastAPI dans `backend/multimodal/router.py` que Douaa n'a qu'à monter, plus un contrat OpenAPI partagé. |
| Le schéma officiel ne relie pas les contradictions aux preuves (`issues` est une liste de chaînes) | Certaine | Le graphe de preuves a besoin d'une structure d'arêtes séparée, fournie par Douaa (voir le contrat). Le schéma officiel n'est pas modifié. |
| RAM libre faible | Moyenne | Un seul modèle lourd chargé à la fois, chargement paresseux, pas de Docling ni de SAM en P0. |
| Téléchargement de VehiDE (compte Kaggle) | Moyenne | Démo fonctionnelle sans VehiDE. VehiDE ne sert qu'aux métriques de vision. |
| Identifiants de modèles OpenAI inexacts | Moyenne | Variables d'environnement et vérification par `models.list()` au démarrage. |

## 6. Plan P0 / P1 / P2

| Créneau | Contenu | Critère de fin |
| --- | --- | --- |
| **Mer. 9 soir (P0)** | venv, `pyproject`, contrat `AgentResult`, agent formulaire (2 formats), agent document TXT et PDF natif, assainissement et rastérisation SVG, qualité d'image OpenCV, validation par le schéma | `pytest tests/multimodal` vert, preuves des 4 cas générées dans `results/multimodal/` |
| **Jeu. 10 matin (P0)** | Agent vision (OpenCV, OpenAI), gestion des erreurs et des timeouts, `router.py` multimodal | Analyse réelle des 3 SVG avec bbox et masque |
| **Jeu. 10 après-midi (P0)** | Frontend : socle, design system, portail client, pages Vision, Document et Revue humaine | Parcours d'un dossier de bout en bout sur l'API |
| **Jeu. 10 soir (P1)** | OCR Router (RapidOCR, repli OpenAI), générateur de documents, benchmark OCR | `results/multimodal/ocr_benchmark.json` |
| **Ven. 11 matin (P1)** | Intégration avec Douaa, Evidence Graph, Command Center (SSE), Dashboard, Evaluation Lab | Pages connectées aux données réelles |
| **Ven. 11 après-midi (P1)** | Évaluation vision sur un sous-ensemble VehiDE, tests de perturbation et de sécurité, Playwright, documentation | Rapport de métriques et limites |
| Ven. 18 h | **Gel des fonctionnalités**, puis corrections, documentation et préparation de la démo | |
| P2 (si le temps le permet) | Audio faster-whisper, fine-tuning YOLO-seg sur Kaggle, Docling et PaddleOCR dans le benchmark, SAM | |
