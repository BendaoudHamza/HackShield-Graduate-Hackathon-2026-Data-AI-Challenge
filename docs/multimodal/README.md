# Agents multimodaux : DeepVision / VeriClaim

Agents d'extraction (formulaire, document, vision) qui produisent des preuves conformes à
`contracts/evidence-store.schema.json`. Ils implémentent l'interface `SpecialistAgent` du contrat d'intégration 1.1.0 de Douaa
([douaa-contract-1.1.0/](douaa-contract-1.1.0/)) :

```python
from backend.multimodal.agents import FormAgent, DocumentAgent, VisionAgent
result = await VisionAgent().analyze(agent_input)   # AgentInput -> AgentResult
```

Les points encore ouverts sont listés dans [POINTS_A_VALIDER_DOUAA.md](POINTS_A_VALIDER_DOUAA.md). Les choix techniques sont justifiés dans [ANALYSE_INITIALE.md](ANALYSE_INITIALE.md).

## Installation (Windows, Python 3.12)

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r backend/multimodal/requirements.txt
```

OpenAI est optionnel. Pour l'activer, copier les variables de `backend/multimodal/.env.example` dans un fichier `.env` à la racine (ce fichier est ignoré par Git), puis renseigner la clé et les identifiants de modèles.

## Exécution

```powershell
.venv\Scripts\python -m backend.multimodal.pipeline data/synthetic-dataset/claims.json
.venv\Scripts\python -m pytest tests/multimodal -q
```

Les sorties sont écrites dans `results/multimodal/<claim_id>.multimodal.json`.

## Ce qui est implémenté (P0)

| Agent | Entrées | Moteurs | Repli et erreurs |
| --- | --- | --- | --- |
| Formulaire | les 2 formats officiels | normaliseur Pydantic et règles | champ absent ou invalide → `invalid_input`, sans valeur devinée |
| Document | TXT, PDF natif, PDF scanné, image | regex sur le texte, pypdfium2, RapidOCR (P1), OpenAI vision | abstention `extraction_failed`, `provider_unavailable` ou `timeout` |
| Vision | SVG (nettoyé), PNG, JPEG, WebP | qualité OpenCV, heuristique OpenCV sur les illustrations, OpenAI vision avec fusion par IoU | `low_quality`, hors domaine, `provider_unavailable` ou `timeout` → repli OpenCV |

## Vision sur les illustrations : option 1 (vision-agent 0.3.0)

Constat mesuré : en analyse libre, gpt-6.2-sol ne voyait le dommage symbolique de `damage-left-side.svg` qu'une fois sur six appels.

Nouveau fonctionnement pour une illustration où OpenCV trouve une zone marquée :

1. **OpenCV localise** la zone : boîte, masque, gravité par ratio de surface.
2. Le système entoure cette zone d'un **rectangle bleu**.
3. Le modèle répond seulement à des questions fermées, avec 3 votes : la zone est-elle un marquage de dommage ou une pièce normale ? quelle famille de pièce ? où pointe l'avant du véhicule ?
4. Le **côté** (gauche ou droite) et la position **avant/arrière** sont déduits géométriquement de cette orientation et de la position de la zone. Le modèle ne les devine pas d'un coup.
5. Si l'orientation n'est pas déterminable, la zone reste `unknown`, avec un libellé explicite, par exemple « portière (côté et avant/arrière non déterminable) ». On n'invente pas.

Les photos et les illustrations sans zone marquée gardent l'analyse libre votée, fusionnée avec OpenCV.

**Résultat réel** (gpt-6.2-sol, 3 votes, dossiers CLM-DEMO-001, SYN-001 et SYN-003) :

- le dommage est détecté **3 fois sur 3** dans chaque dossier, contre 1 fois sur 6 en analyse libre ;
- la pièce identifiée est une portière ;
- l'orientation du dessin a été jugée « non déterminable » à l'unanimité, donc le côté n'est pas affirmé ;
- aucune fausse alerte sur `front-bumper` ni sur `rear-view`.

Le cohérence-agent doit lire « portière, côté non déterminable » comme **compatible** avec une déclaration « portière avant gauche », et non comme une contradiction.

## Benchmark OCR (routeur document)

Commandes :

```
python -m backend.multimodal.ocr.benchmark generate            # corpus de réglage (graine 20261209)
python -m backend.multimodal.ocr.benchmark generate --heldout  # corpus de contrôle (graine 20261210)
python -m backend.multimodal.ocr.benchmark run [--heldout]
```

**Corpus.** Les données du hackathon ne contiennent qu'un seul devis, au format texte. Les devis réels contiendraient des données personnelles. Chaque corpus est donc généré, avec une graine fixe, à partir de valeurs **fictives** :

- 20 devis, chacun en 7 dégradations : propre, basse résolution, flou, bruit, inclinaison, JPEG, photo ;
- soit 140 pages ;
- moitié en PDF scanné, moitié en image.

Les fichiers attendus (`expected-*.json`) ne sont jamais lus. Les corpus ne sont pas versionnés : ils sont régénérés par commande.

**Moteur.** RapidOCR (PP-OCRv4 en ONNX, sur CPU, licence Apache-2.0). Deux correctifs ont été mesurés :

1. **Vitesse.** rapidocr 1.4 désactive l'arena mémoire d'onnxruntime, ce qui rendait chaque page 13 fois plus lente ici. Après réactivation : 13 s → 1,5 s par page.
2. **Confusions de lecture.** Le modèle « ch » colle les mots et confond `o`/`0` et `1`/`l`. La lecture des champs tolère donc les espaces absents. Les corrections `o`/`0` et `1`/`l` ne s'appliquent qu'au texte issu de l'OCR, et la ligne brute est conservée dans la provenance.

**Résultats** (OCR seul, aucun appel LLM, coût nul, CPU i7-13620H) :

| Corpus | Pages | 4 champs justes | CER sans espaces | CER | WER | Latence moy. / p95 |
|---|---|---|---|---|---|---|
| Réglage (a servi à concevoir les corrections) | 140 | 96,4 % | 5,4 % | 15,0 % | 83,8 % | 1,8 s / 2,2 s |
| **Contrôle** (généré après, jamais utilisé pour régler) | 140 | **100 %** | 5,7 % | 15,2 % | 82,8 % | 2,1 s / 2,7 s |

Lecture honnête de ces chiffres :

- Le WER est élevé parce que le modèle supprime les espaces et les accents. Les **champs métier**, eux, sont extraits correctement.
- Sur le corpus de réglage, les échecs restants concernent tous la dégradation « bruit ».
- Un corpus synthétique reste plus simple que de vrais devis (mises en page, tampons, écriture manuscrite). La prochaine étape est un modèle de reconnaissance latin (accents et espaces conservés), à comparer sur ces mêmes corpus.

Les résultats complets, page par page, sont dans `results/multimodal/ocr_benchmark*.json`.

## Sécurité

- **SVG** : `defusedxml` (pas de DTD ni d'entités). Suppression de `script`, `foreignObject`, `style`, des `href` externes, des `on*` et de `url(...)` externes. **Le texte (`text`, `title`, `desc`) est retiré** pour que l'analyse ne lise pas la réponse dans les métadonnées.
- **Fichiers** : le type est détecté par le contenu (magic bytes) et non par l'extension, avec une taille maximale. Les chemins des pièces jointes restent confinés sous `data/`.
- **Injection de prompts** : détection de motifs dans les documents, confiance réduite et attribut `injection_suspected`. Le texte des pièces est toujours présenté au LLM comme une donnée non fiable.
- Les fichiers `expected-*.json` ne sont lus que par les tests d'évaluation. Un test vérifie que le code des agents ne les référence jamais.

## Limites connues (à ce stade)

- **Sans clé OpenAI**, la vision repose sur une heuristique de couleur qui ne vaut que pour les illustrations à aplats de couleur. Elle donne une boîte, un masque et une gravité, mais **pas le nom de la pièce** (`zone = unknown`). Elle est désactivée sur les photos réelles.
- Les seuils de gravité (3 % et 15 % de la surface du véhicule) sont **provisoires**. Ils ont été fixés a priori et seront recalibrés sur un split de développement VehiDE.
- La mesure de netteté (variance du Laplacien) peut être trompée par des contours artificiels, par exemple les effets de bande d'une image très compressée.
- RapidOCR n'est pas encore installé (P1). Les PDF scannés aboutissent donc à `provider_unavailable` tant que ni l'OCR ni OpenAI ne sont configurés.
- Aucune métrique de vision sur VehiDE n'a encore été mesurée.

## Frontend (Next.js 16, TypeScript, Tailwind 4)

Lancer l'API, puis le frontend, chacun dans un terminal séparé :

```powershell
.venv\Scripts\python -m uvicorn backend.multimodal.devserver:app --port 8000
```

```powershell
npm --prefix frontend install
npm --prefix frontend run dev
```

Toutes les requêtes passent par `/api/v1/*`, que Next.js relaie vers `VERICLAIM_API_URL` (par défaut `http://127.0.0.1:8000`). Les types TypeScript sont générés depuis l'OpenAPI de Douaa :

```powershell
npx --prefix frontend openapi-typescript docs/multimodal/douaa-contract-1.1.0/openapi.json -o frontend/src/lib/api/schema.d.ts
```

| Page | Route | Données |
| --- | --- | --- |
| Vue d'ensemble | `/` | `GET /claims`, `GET /evaluation/metrics` |
| Tous les dossiers | `/claims` | `GET /claims` |
| Déclarer un sinistre | `/claims/new` | `POST /claims`, `POST /claims/{id}/attachments`, `POST /claims/{id}/process` |
| Suivi d'un dossier | `/claims/{id}` | `status`, `evidence`, `decision`, `events`, `letter` |
| Revue humaine | `/review` | `GET /reviews/pending`, `GET /reviews/history`, `POST /reviews/{id}/decision`, `POST /reviews/{id}/request-documents` |
| Analyse visuelle | `/lab/vision` | `POST /multimodal/analyze/vision` (route de ce dossier) |
| Analyse documentaire | `/lab/document` | `POST /multimodal/analyze/document` |

Aucune page n'affiche de donnée inventée. Si le serveur est injoignable, si une route renvoie 501 (contrat déclaré mais pas encore implémenté) ou 404, la page affiche un message qui explique la situation et ce qu'il faut faire.
