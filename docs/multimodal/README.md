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

### Activer l'OCR local (RapidOCR) sans casser OpenCV

`rapidocr-onnxruntime` 1.4 déclare une dépendance à `opencv-python`, alors que le projet utilise `opencv-python-headless`. Les deux paquets fournissent le même module `cv2` : les installer ensemble casse la vision et la rasterisation SVG. Il faut donc installer RapidOCR **sans ses dépendances**, puis ses dépendances utiles une à une :

```powershell
.venv\Scripts\python -m pip install --no-deps "rapidocr-onnxruntime>=1.4,<2"
.venv\Scripts\python -m pip install "onnxruntime>=1.7.0" "pyclipper>=1.2.0" "Shapely>=1.7.1,!=2.0.4" PyYAML six tqdm
```

`pip check` signale ensuite `rapidocr-onnxruntime requires opencv-python` : c'est attendu, `cv2` est fourni par `opencv-python-headless`.

Validation faite le 11/12/2026 dans un environnement jetable, copie exacte de `.venv` (numpy 2.5.5, opencv-python-headless 5.0.0.93 inchangés) : suite complète à 183 tests réussis, 0 ignoré (le test OCR s'exécute). Un PDF scanné du devis donne montant, date, référence et zones (confiance 0,98, 6,3 s au premier appel). Limite : les espaces des textes libres peuvent disparaître (`modelefictifVC-01`).

Précautions :
- Le moteur est chargé au premier appel : installer RapidOCR dans le `.venv` d'un serveur **déjà lancé** active l'OCR à chaud, sans redémarrage. À faire en dehors d'une démonstration.
- L'agent document ne lit que les PDF et le texte. Une image seule (PNG, JPEG) déposée dans le lab document aboutit à `skipped`, avec ou sans OCR : convertir le scan en PDF.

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
6. **L'orientation n'est retenue que si les votes sont unanimes** (3/3, ou 2/2 si un appel a échoué). Sinon, le côté et la position avant/arrière ne sont pas affirmés, et la raison est indiquée dans `uncertainty`. La famille de pièce reste donnée à la majorité. Le nombre de votes d'accord est tracé dans `part_naming.orientation_votes`.

Les photos et les illustrations sans zone marquée gardent l'analyse libre votée, fusionnée avec OpenCV.

**Résultat réel** (gpt-6.2-sol, 3 votes, dossiers CLM-DEMO-001, SYN-001 et SYN-003) :

- le dommage est détecté **3 fois sur 3** dans chaque dossier, contre 1 fois sur 6 en analyse libre ;
- la pièce identifiée est une portière ;
- l'orientation du dessin a été jugée « non déterminable » à l'unanimité, donc le côté n'est pas affirmé ;
- aucune fausse alerte sur `front-bumper` ni sur `rear-view`.

**Pourquoi l'unanimité (point 6).** Lors d'une nouvelle exécution, sans cache, sur `damage-left-side.svg`, 2 votes sur 3 ont affirmé que l'avant du véhicule était à droite. L'ancienne règle, à la majorité, en déduisait « portière arrière droite », alors que le dessin montre la portière avant gauche. L'orientation d'un dessin de profil sans phare ni repère n'est donc pas stable d'une exécution à l'autre. Avec la règle d'unanimité, ce vote donne « portière (côté et avant/arrière non déterminable) », et les 3 dossiers officiels donnent tous ce résultat prudent.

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

## Évaluation vision sur VehiDE (photos réelles)

Commandes :

```
python -m backend.multimodal.vision.vehide split                           # splits figés (graine 20261209)
python -m backend.multimodal.vision.evaluate_vehide --split test --votes 3 --workers 4
```

**Protocole.** VehiDE contient des photos réelles de véhicules endommagés, annotées par polygones et classées en 7 types de dommage. Le jeu de données n'est pas versionné (licence et volume) : il est téléchargé localement dans `data/vehide/`. Deux splits sont figés avec une graine fixe :

- **dev** : 150 images tirées du *train* officiel. Il a servi uniquement au réglage, par exemple le seuil de netteté par tuiles (15).
- **test** : 300 images tirées de la *validation* officielle. Il sert uniquement à la mesure finale, et rien n'a été réglé dessus.

Les boîtes de référence sont les rectangles englobants des polygones VehiDE. L'appariement prédiction/référence ignore le type de dommage et retient le meilleur recouvrement (IoU). Le type de dommage est ensuite comparé sur les paires appariées avec un IoU ≥ 0,3. La correspondance entre les classes VehiDE et notre vocabulaire a été fixée avant le calcul des scores (`TOLERANT` dans `evaluate_vehide.py`).

**Résultats** (split test, 300 photos, 678 dommages annotés, gpt-6.2-sol, 3 votes par image) :

| Mesure | Résultat |
|---|---|
| Images où un dommage est détecté | **88,7 %** (266 sur 300) |
| Localisation, IoU ≥ 0,5 | précision 44,9 %, rappel 37,8 %, **F1 0,41** (IoU moyen des paires 0,76) |
| Localisation, IoU ≥ 0,3 | précision 59,0 %, rappel 49,6 %, **F1 0,54** |
| AP@0,5 | 0,24 |
| Type de dommage, strict (rayure, bosse, fissure) | **58,6 %** |
| Type de dommage, tolérant (types proches acceptés) | **83,0 %** |
| Latence moyenne / p95 par image | 98 s / 243 s (3 votes, 4 images en parallèle) |
| Appels et jetons | 1 162 appels, 1,75 M jetons en entrée, 0,32 M en sortie |

**Les 34 images sans détection** ne sont pas des dommages manqués par le modèle :

- 28 images n'ont reçu aucune réponse du modèle (15 service indisponible, 13 délais dépassés) ; l'agent s'est alors abstenu avec `extraction_failed` ;
- 6 images ont été refusées en amont pour qualité insuffisante (`low_quality`).

Sur les 266 images qui ont reçu une réponse, un dommage a été détecté à chaque fois.

Lecture honnête de ces chiffres :

- **Pas de mesure des fausses alertes au niveau de l'image** : toutes les images VehiDE sont endommagées. Il faudrait un jeu de véhicules intacts pour mesurer la spécificité.
- **La gravité n'est pas évaluée** : VehiDE n'a pas de vérité terrain de gravité. Les seuils de gravité restent donc fixés a priori.
- **La localisation reste le point faible** : le modèle trouve le dommage, mais ses boîtes recouvrent mal celles de VehiDE, en particulier pour les nombreux petits dommages d'une même image (rappel des boîtes 38 % à IoU 0,5).
- **Confusions de type les plus fréquentes** :
  - bosse annoncée comme « déformation » (30 cas) ;
  - vitre cassée annoncée comme « fissure » (28 cas) ;
  - fissure annoncée comme « déformation » (15 cas).

  Ce sont des types voisins, d'où l'écart entre le score strict et le score tolérant.
- **Coût en dollars non calculé** : aucun prix n'est configuré (`MM_PRICE_*`), donc il n'est pas inventé.
- **Latence** : elle reflète trois appels votés par image et la file d'attente du fournisseur. Ce n'est pas un temps d'inférence unitaire. Les 28 abstentions montrent qu'en production il faudrait un délai et une stratégie de reprise adaptés.
- **Piste d'amélioration** : un détecteur YOLO entraîné sur le split dev de VehiDE (export prêt : `python -m backend.multimodal.vision.vehide yolo`) pour localiser, le modèle de langage ne faisant que nommer le dommage, comme pour l'option 1.

Résultats complets, image par image : `results/multimodal/vehide_eval_test.json` (pilote de 10 images : `vehide_eval_dev_pilot.json`).

## Agent audio (transcription horodatée)

Le module est `backend/multimodal/audio/`. L'agent `AudioAgent` implémente `SpecialistAgent`, et sa page de démonstration est `/lab/audio`.

- **Transcription** : OpenAI, avec le modèle indiqué dans `OPENAI_MODEL_AUDIO` (alias rétrocompatible : `OPENAI_TRANSCRIPTION_MODEL` ; si les deux sont définis, `OPENAI_MODEL_AUDIO` l'emporte) (`whisper-1` fournit des **segments horodatés**). Si un modèle ne les fournit pas, l'agent produit une transcription simple et l'indique. Sans configuration, il s'abstient (`provider_unavailable`). Un cache par contenu (`.cache/multimodal-audio/`) rend les exécutions reproductibles et gratuites.
- **Preuves produites** :
  - `ev-audio-<clé>-transcript` : le texte, la langue, une confiance technique et le début et la fin, avec un locator `t=<début>,<fin>` en secondes ;
  - `ev-audio-<clé>-incident-date` et `ev-audio-<clé>-amount` : seulement si la date ou le montant sont **dits explicitement**. Ils sont cités au segment exact, par exemple `declaration.wav#t=7.00,12.40`. Si plusieurs valeurs différentes sont énoncées, l'agent n'en retient aucune (`needs_human_review`).
- **Jamais produit** : aucune émotion, aucun stress, aucun ton, aucune hésitation, aucune crédibilité ni « détection de mensonge ». Un test le vérifie. Le texte transcrit est traité comme non fiable et n'est jamais envoyé à un modèle de langage par cet agent.
- **Attributs** : ceux du contrat `AudioAttributes` du cœur (`transcript`, `language_code`, `incident_date`, `amount_eur`, `transcription_confidence`, `start_ms`, `end_ms`), plus `source_id` et `source_sha256`. Un test vérifie leur conformité au modèle officiel.
- **Test réel** sur un enregistrement synthétique de 22 s (voix Windows, contenu fictif, `tests/multimodal/fixtures/`) : français détecté, 4 segments, date 17/11/2026 citée à 7,0–12,4 s, montant 1 850 € cité à 17,0–21,0 s, en 11 à 15 s avec `whisper-1`. Ce test ne mesure pas la précision : il n'existe pas de corpus audio étiqueté.

## Sécurité

- **SVG** : `defusedxml` (pas de DTD ni d'entités). Suppression de `script`, `foreignObject`, `style`, des `href` externes, des `on*` et de `url(...)` externes. **Le texte (`text`, `title`, `desc`) est retiré** pour que l'analyse ne lise pas la réponse dans les métadonnées.
- **Fichiers** : le type est détecté par le contenu (magic bytes) et non par l'extension, avec une taille maximale. Les chemins des pièces jointes restent confinés sous `data/`.
- **Injection de prompts** : détection de motifs dans les documents, confiance réduite et attribut `injection_suspected`. Le texte des pièces est toujours présenté au LLM comme une donnée non fiable.
- Les fichiers `expected-*.json` ne sont lus que par les tests d'évaluation. Un test vérifie que le code des agents ne les référence jamais.

## Limites connues (à ce stade)

- **Sans clé OpenAI**, la vision repose sur une heuristique de couleur qui ne vaut que pour les illustrations à aplats de couleur. Elle donne une boîte, un masque et une gravité, mais **pas le nom de la pièce** (`zone = unknown`). Elle est désactivée sur les photos réelles.
- Les seuils de gravité (3 % et 15 % de la surface du véhicule) sont **provisoires**. Ils ont été fixés a priori, et VehiDE ne permet pas de les recalibrer, faute de vérité terrain de gravité.
- La mesure de netteté (variance du Laplacien, calculée par tuiles) peut être trompée par des contours artificiels, par exemple les effets de bande d'une image très compressée.
- Sans RapidOCR installé ni OpenAI configuré, les PDF scannés aboutissent à `provider_unavailable`.
- Sur photos réelles, la localisation des dommages reste approximative (F1 0,41 à IoU 0,5 sur VehiDE) : voir la section précédente.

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
